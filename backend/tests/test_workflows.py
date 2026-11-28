"""Workflow builder: validation rules, versioning and DAG -> task dependencies."""
from __future__ import annotations

from test_core import client  # noqa: F401  (shares the isolated test DB/app)

from app.database.models import Project, SessionLocal, Task
from app.orchestration import engine as eng
from app.orchestration import workflows as wfl


def node(i, t, agent=None):
    n = {"id": i, "type": t, "position": {"x": 0, "y": 0}}
    if agent:
        n["agent"] = agent
    return n


def edges(*pairs):
    return [{"source": a, "target": b} for a, b in pairs]


def test_templates_seeded_and_valid():
    ws = client.get("/api/workflows").json()
    names = {w["name"]: w for w in ws}
    assert names["Default video production"]["is_template"] and names["Default video production"]["valid"]
    assert names["Script & storyboard only"]["valid"]


def test_default_definition_matches_pipeline():
    v = wfl.validate(wfl.default_definition())
    assert v["ok"] and v["approval"]
    assert v["steps"][0] == "director" and v["steps"][-1] == "social_media"
    assert v["deps"]["research"] == ["director"]


def test_cycle_rejected():
    d = {"nodes": [node("in", "input"), node("a", "agent", "director"), node("b", "agent", "research")],
         "edges": edges(("in", "a"), ("a", "b"), ("b", "a"))}
    v = wfl.validate(d)
    assert not v["ok"] and any("cycle" in e for e in v["errors"])


def test_structural_errors():
    d = {"nodes": [node("a", "agent", "director"), node("b", "agent", "director"), node("x", "agent", "nope"),
                   node("ap", "approval"), node("c", "agent", "research")],
         "edges": edges(("a", "ap"), ("ap", "c"))}
    errs = " | ".join(wfl.validate(d)["errors"])
    assert "exactly one Input" in errs and "appears twice" in errs and "does not exist" in errs
    assert "Approval node must be last" in errs


def test_unreachable_and_required_upstream():
    d = {"nodes": [node("in", "input"), node("a", "agent", "director"), node("q", "agent", "qc")],
         "edges": edges(("in", "a"))}
    errs = " | ".join(wfl.validate(d)["errors"])
    assert "not connected to the Input" in errs
    d["edges"] = edges(("in", "a"), ("a", "q"))
    errs = " | ".join(wfl.validate(d)["errors"])
    assert "needs video_editor upstream" in errs


def test_paused_agent_rejected():
    client.post("/api/agents/research/lifecycle/pause")
    try:
        d = {"nodes": [node("in", "input"), node("r", "agent", "research")], "edges": edges(("in", "r"))}
        assert any("paused" in e for e in wfl.validate(d)["errors"])
    finally:
        client.post("/api/agents/research/lifecycle/activate")


def test_branching_graph_creates_task_dependencies_and_versions():
    hired = client.post("/api/agents", json={"name": "Nila", "title": "Caption Writer",
                                             "system_prompt": "Write captions. Return JSON only."}).json()
    d = {"nodes": [node("in", "input"), node("d", "agent", "director"), node("c", "agent", "creative"),
                   node("s", "agent", "script_writer"), node("h", "agent", hired["code"]), node("ap", "approval")],
         "edges": edges(("in", "d"), ("d", "c"), ("c", "s"), ("c", "h"), ("s", "ap"), ("h", "ap"))}
    v = client.post("/api/workflows/validate", json={"definition": d}).json()
    assert v["ok"], v
    assert v["deps"]["script_writer"] == ["creative"] and v["deps"][hired["code"]] == ["creative"]
    assert any("Parallel" in w for w in v["warnings"])
    w1 = client.post("/api/workflows", json={"name": "Branchy", "definition": d}).json()
    w2 = client.post("/api/workflows", json={"name": "Branchy", "definition": d}).json()
    assert (w1["version"], w2["version"]) == (1, 2)
    assert len(client.get(f"/api/workflows/{w2['id']}").json()["versions"]) == 2
    assert client.post("/api/workflows", json={"name": "Default video production", "definition": d}).status_code == 400

    with SessionLocal() as db:
        p = Project(name="wf-test")
        db.add(p)
        db.commit()
        pid = p.id
    r = client.post(f"/api/projects/{pid}/run-workflow/{w2['id']}")
    assert r.status_code == 200, r.text
    with SessionLocal() as db:
        tasks = {t.step: t for t in db.query(Task).filter(Task.project_id == pid)}
    assert set(tasks) == {"director", "creative", "script_writer", hired["code"]}
    assert tasks["script_writer"].depends_on == [tasks["creative"].id]
    assert tasks[hired["code"]].depends_on == [tasks["creative"].id]
    assert tasks["director"].depends_on == []
    # a second run while queued is refused (no duplicate execution)
    assert client.post(f"/api/projects/{pid}/run-workflow/{w2['id']}").status_code == 409
    with SessionLocal() as db:
        for t in db.query(Task).filter(Task.project_id == pid):
            t.status = "cancelled"
        db.commit()
    assert eng  # engine import used


def test_invalid_workflow_not_saved():
    d = {"nodes": [node("in", "input")], "edges": []}
    r = client.post("/api/workflows", json={"name": "Empty", "definition": d})
    assert r.status_code == 400 and "at least one agent" in r.json()["detail"]
