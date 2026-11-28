"""Workflow graphs: validation and conversion to persisted, dependency-based tasks.

Definition format (stored in Workflow.definition):
  {"nodes": [{"id": "n1", "type": "input" | "agent" | "approval", "agent": "<agent code>",
              "position": {"x": 0, "y": 0}}, ...],
   "edges": [{"source": "n1", "target": "n2"}, ...]}

Execution rules:
  * one task per agent node; a task depends on the tasks of all its upstream agent nodes
    (edges through the input node add no dependency)
  * parallel branches are allowed in the graph, but the ResourceManager still runs only one
    local LLM / GPU / render job at a time
  * an approval node makes the finished project wait in the Approval Center
"""
from __future__ import annotations

from collections import defaultdict, deque

from sqlalchemy import select

from ..agents.definitions import PIPELINE
from ..database.models import Agent, SessionLocal

MAX_NODES = 30

# Hard data dependencies of the built-in production handlers: step -> steps that must be upstream.
REQUIRES = {
    "qc": ["video_editor"],
    "prompt_engineer": ["storyboard"],
}
# Soft dependencies: missing ones produce a warning (the handler falls back or uses existing data).
RECOMMENDS = {
    "storyboard": ["script_writer"],
    "script_writer": ["creative"],
    "video_editor": ["storyboard"],
    "image_artist": ["storyboard"],
    "voice_artist": ["storyboard"],
    "social_media": ["creative"],
}


def default_definition() -> dict:
    nodes = [{"id": "input", "type": "input", "position": {"x": 0, "y": 0}}]
    edges = []
    prev = "input"
    for i, code in enumerate(PIPELINE):
        nid = f"n_{code}"
        nodes.append({"id": nid, "type": "agent", "agent": code, "position": {"x": (i % 2) * 280, "y": 100 + i * 90}})
        edges.append({"source": prev, "target": nid})
        prev = nid
    nodes.append({"id": "approval", "type": "approval", "position": {"x": 140, "y": 100 + len(PIPELINE) * 90}})
    edges.append({"source": prev, "target": "approval"})
    return {"nodes": nodes, "edges": edges}


def script_only_definition() -> dict:
    steps = ["director", "creative", "script_writer", "storyboard"]
    nodes = [{"id": "input", "type": "input", "position": {"x": 0, "y": 0}}]
    edges, prev = [], "input"
    for i, code in enumerate(steps):
        nodes.append({"id": f"n_{code}", "type": "agent", "agent": code, "position": {"x": 0, "y": 100 + i * 90}})
        edges.append({"source": prev, "target": f"n_{code}"})
        prev = f"n_{code}"
    return {"nodes": nodes, "edges": edges}


def validate(defn: dict) -> dict:
    """Return {ok, errors, warnings, steps (topological agent codes), deps {code: [codes]}, approval}."""
    errors: list[str] = []
    warnings: list[str] = []
    nodes = defn.get("nodes") or []
    edges = defn.get("edges") or []
    if not isinstance(nodes, list) or not isinstance(edges, list):
        return {"ok": False, "errors": ["Definition must contain node and edge lists"], "warnings": [],
                "steps": [], "deps": {}, "approval": False}
    if len(nodes) > MAX_NODES:
        errors.append(f"Too many nodes ({len(nodes)} > {MAX_NODES})")
    by_id: dict[str, dict] = {}
    for n in nodes:
        nid = str(n.get("id", ""))
        if not nid or nid in by_id:
            errors.append(f"Duplicate or empty node id '{nid}'")
            continue
        if n.get("type") not in ("input", "agent", "approval"):
            errors.append(f"Node {nid}: unknown type '{n.get('type')}'")
        by_id[nid] = n
    inputs = [n for n in by_id.values() if n.get("type") == "input"]
    if len(inputs) != 1:
        errors.append(f"Workflow needs exactly one Input node (found {len(inputs)})")
    agents_in = [n for n in by_id.values() if n.get("type") == "agent"]
    if not agents_in:
        errors.append("Workflow needs at least one agent node")

    with SessionLocal() as db:
        known = {a.code: a for a in db.scalars(select(Agent))}
    seen_codes: dict[str, str] = {}
    for n in agents_in:
        code = n.get("agent")
        a = known.get(code)
        if not a:
            errors.append(f"Node {n['id']}: agent '{code}' does not exist")
        elif a.lifecycle != "active":
            errors.append(f"{a.name} ({a.title}) is {a.lifecycle}; activate them or remove the node")
        if code in seen_codes:
            errors.append(f"Agent '{code}' appears twice; each employee may appear once per workflow")
        seen_codes[code] = n["id"]

    out: dict[str, list[str]] = defaultdict(list)
    inc: dict[str, list[str]] = defaultdict(list)
    for e in edges:
        s, t = str(e.get("source")), str(e.get("target"))
        if s not in by_id or t not in by_id:
            errors.append(f"Edge {s}->{t} references a missing node")
            continue
        if s == t:
            errors.append(f"Node {s} connects to itself")
            continue
        if by_id[t].get("type") == "input":
            errors.append("Nothing may connect into the Input node")
        if by_id[s].get("type") == "approval":
            errors.append("The Approval node must be last (no outgoing connections)")
        out[s].append(t)
        inc[t].append(s)

    # cycle detection (Kahn) over all nodes
    indeg = {nid: len(set(inc[nid])) for nid in by_id}
    q = deque(nid for nid, d in indeg.items() if d == 0)
    topo: list[str] = []
    while q:
        nid = q.popleft()
        topo.append(nid)
        for t in set(out[nid]):
            indeg[t] -= 1
            if indeg[t] == 0:
                q.append(t)
    if len(topo) != len(by_id):
        errors.append("Workflow contains a cycle; loops are not allowed (use retries instead)")

    # reachability from input
    if len(inputs) == 1:
        reach, stack = set(), [inputs[0]["id"]]
        while stack:
            nid = stack.pop()
            if nid in reach:
                continue
            reach.add(nid)
            stack.extend(out[nid])
        for n in by_id.values():
            if n["id"] not in reach:
                label = n.get("agent") or n.get("type")
                errors.append(f"Node '{label}' is not connected to the Input node")

    # agent-level dependencies (skip through input/approval nodes)
    def upstream_agents(nid: str) -> set[str]:
        res, stack, seen = set(), list(inc[nid]), set()
        while stack:
            s = stack.pop()
            if s in seen:
                continue
            seen.add(s)
            if by_id.get(s, {}).get("type") == "agent":
                res.add(by_id[s]["agent"])
            stack.extend(inc[s])
        return res

    def direct_agent_parents(nid: str) -> list[str]:
        res, stack, seen = [], list(inc[nid]), set()
        while stack:
            s = stack.pop()
            if s in seen:
                continue
            seen.add(s)
            if by_id.get(s, {}).get("type") == "agent":
                res.append(by_id[s]["agent"])
            else:
                stack.extend(inc[s])
        return sorted(set(res))

    steps, deps = [], {}
    if not errors:
        for nid in topo:
            n = by_id[nid]
            if n.get("type") != "agent":
                continue
            code = n["agent"]
            steps.append(code)
            deps[code] = direct_agent_parents(nid)
            ups = upstream_agents(nid)
            for req in REQUIRES.get(code, []):
                if req not in ups:
                    errors.append(f"{known[code].name} ({code}) needs {req} upstream")
            for rec in RECOMMENDS.get(code, []):
                if rec not in ups:
                    warnings.append(f"{known[code].name} ({code}) usually runs after {rec}; it will use existing "
                                    "project data or defaults")
        parallel = [c for c in steps if len([d for d in steps if c in deps.get(d, [])]) > 1]
        if parallel:
            warnings.append("Parallel branches detected: they are scheduled together, but local AI and rendering "
                            "still run one job at a time (Resource Manager).")
    approval = any(n.get("type") == "approval" for n in by_id.values())
    return {"ok": not errors, "errors": errors, "warnings": warnings, "steps": steps if not errors else [],
            "deps": deps if not errors else {}, "approval": approval}
