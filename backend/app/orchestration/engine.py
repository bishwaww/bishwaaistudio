"""Persistent, lease-based multi-agent workflow engine (SQLite + asyncio).

* Tasks are rows; a background worker leases ready tasks (all dependencies completed).
* Leases expire, so after a crash/restart interrupted tasks are re-queued exactly once.
* Heavy work is serialised by the ResourceManager, so several projects may be "in flight"
  but only one Qwen inference / one GPU job / one render runs at a time.
"""
from __future__ import annotations

import asyncio
import json
import traceback
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import select

from ..agents.definitions import PIPELINE, WORK_STATUS
from ..config import settings, storage
from ..database.models import (Agent, Approval, Brand, MediaAsset, Project, RenderJob, Scene, SessionLocal, Task,
                               WorkflowExecution, utcnow)
from ..providers import tts
from ..providers.llm import LLMError, chat_json, ollama_unload
from ..resource_manager.manager import gpu_info, resources
from ..services import knowledge
from ..services.events import audit, bus
from ..services.ffmpeg_tools import FFmpegError
from ..services.renderer import CAMERAS, TRANSITIONS, RenderSpec, SceneSpec, dims, render

WORKER_ID = f"worker-{uuid.uuid4().hex[:8]}"
LEASE_SECONDS = 900
MAX_PARALLEL_TASKS = 3  # light tasks may overlap; heavy ones still queue on the resource locks
DEFAULT_PALETTE = ["#0B1120", "#3B82F6", "#8B5CF6"]


class TaskFailed(Exception):
    def __init__(self, code: str, message: str, retryable: bool = True):
        super().__init__(message)
        self.code, self.retryable = code, retryable


# ------------------------------------------------------------------ status ---
def set_agent(code: str, status: str, task: str | None = None, progress: float | None = None,
              project_id: int | None = None, inc: str | None = None) -> None:
    with SessionLocal() as db:
        a = db.scalar(select(Agent).where(Agent.code == code))
        if not a:
            return
        a.status = status
        if task is not None:
            a.current_task = task
        if progress is not None:
            a.progress = progress
        if inc == "ok":
            a.completed_jobs += 1
        elif inc == "fail":
            a.failed_jobs += 1
        db.commit()
        bus.publish("agent", {"code": code, "status": status, "current_task": a.current_task,
                              "progress": a.progress, "project_id": project_id,
                              "completed_jobs": a.completed_jobs, "failed_jobs": a.failed_jobs})


def project_event(p: Project) -> None:
    bus.publish("project", {"id": p.id, "status": p.status, "name": p.name, "error": p.error})


# ------------------------------------------------------------------ create ---
def start_pipeline(project_id: int, steps: list[str] | None = None) -> int:
    """Linear pipeline (default production flow, or a subset such as re-render)."""
    steps = steps or PIPELINE
    deps = {s: ([steps[i - 1]] if i else []) for i, s in enumerate(steps)}
    return start_graph(project_id, steps, deps)


def start_graph(project_id: int, steps: list[str], deps: dict[str, list[str]],
                workflow_id: int | None = None) -> int:
    """Create one task per step; `steps` must be topologically ordered, deps map step -> upstream steps."""
    with SessionLocal() as db:
        p = db.get(Project, project_id)
        if db.scalar(select(Task).where(Task.project_id == project_id, Task.status.in_(["queued", "running"]))):
            raise TaskFailed("WORKFLOW_RUNNING", "A workflow is already running for this project", False)
        ex = WorkflowExecution(project_id=project_id, workflow_id=workflow_id)
        db.add(ex)
        db.flush()
        ids: dict[str, int] = {}
        for step in steps:
            agent = db.scalar(select(Agent).where(Agent.code == step))
            ups = deps.get(step, [])
            t = Task(project_id=project_id, execution_id=ex.id, step=step,
                     sender_agent=ups[0] if ups else "user", receiver_agent=step,
                     instructions=(agent.description or agent.title) if agent and not agent.builtin
                     else f"{step} for project {p.name}",
                     depends_on=[ids[u] for u in ups], parent_task_id=ids[ups[0]] if ups else None, priority=5,
                     max_retries=agent.max_retries if agent else settings.llm_max_retries)
            db.add(t)
            db.flush()
            ids[step] = t.id
        p.status = "in_production"
        p.error = ""
        db.commit()
        if p.hardware_profile in ("eco", "balanced", "performance") and p.hardware_profile != resources.profile:
            # One shared model => the profile is machine-wide; the latest started project sets it.
            audit("resource", f"Hardware profile switched {resources.profile} -> {p.hardware_profile} by project "
                              f"'{p.name}'", project_id=project_id)
            resources.profile = p.hardware_profile
        project_event(p)
        for step in steps:
            set_agent(step, "queued", task=f"{p.name}: {step.replace('_', ' ')}", project_id=project_id)
        audit("workflow", f"Workflow started ({len(steps)} steps"
                          f"{f', workflow #{workflow_id}' if workflow_id else ''})", project_id=project_id)
        return ex.id


def _needs_approval(db, ex: WorkflowExecution | None) -> bool:
    if ex is None or ex.workflow_id is None:
        return True  # built-in pipeline always ends at the human approval gate
    from ..database.models import Workflow
    wf = db.get(Workflow, ex.workflow_id)
    return bool(wf) and any(n.get("type") == "approval" for n in (wf.definition or {}).get("nodes", []))


# ------------------------------------------------------------------ worker ---
class Worker:
    def __init__(self) -> None:
        self._running: set[int] = set()
        self._stop = asyncio.Event()

    def recover(self) -> None:
        """On startup: re-queue tasks whose lease expired or belonged to a dead worker."""
        with SessionLocal() as db:
            n = 0
            for t in db.scalars(select(Task).where(Task.status == "running")):
                t.status, t.lease_owner, t.lease_expires = "queued", "", None
                n += 1
            for a in db.scalars(select(Agent)):
                if a.status not in ("idle", "offline"):
                    a.status, a.progress = "idle", 0
            db.commit()
        if n:
            audit("recovery", f"Recovered {n} interrupted task(s) after restart")

    async def run(self) -> None:
        self.recover()
        while not self._stop.is_set():
            try:
                await self._tick()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
            await asyncio.sleep(1.0)

    def stop(self) -> None:
        self._stop.set()

    async def _tick(self) -> None:
        if len(self._running) >= MAX_PARALLEL_TASKS:
            return
        with SessionLocal() as db:
            queued = list(db.scalars(select(Task).where(Task.status == "queued")
                                     .order_by(Task.priority, Task.id).limit(50)))
            done = {t.id for t in db.scalars(select(Task).where(
                Task.id.in_([d for q in queued for d in q.depends_on] or [-1]), Task.status == "completed"))}
            for t in queued:
                if len(self._running) >= MAX_PARALLEL_TASKS:
                    break
                if t.id in self._running or any(d not in done for d in t.depends_on):
                    continue
                p = db.get(Project, t.project_id)
                if p is None or p.status in ("paused", "cancelled"):
                    continue
                # lease
                t.status, t.lease_owner = "running", WORKER_ID
                t.lease_expires = utcnow() + timedelta(seconds=LEASE_SECONDS)
                t.started_at = utcnow()
                db.commit()
                self._running.add(t.id)
                asyncio.create_task(self._execute(t.id))

    async def _execute(self, task_id: int) -> None:
        with SessionLocal() as db:
            t = db.get(Task, task_id)
            step, project_id, sender, exec_id = t.step, t.project_id, t.sender_agent, t.execution_id
        if sender not in ("user", step):
            bus.publish("handover", {"from": sender, "to": step, "project_id": project_id})
        set_agent(step, WORK_STATUS.get(step, "generating"), progress=0.05, project_id=project_id)
        try:
            handler = HANDLERS.get(step, run_custom_agent)
            output = await handler(project_id, task_id, step)
            with SessionLocal() as db:
                t = db.get(Task, task_id)
                t.status, t.output_data, t.progress = "completed", output or {}, 1.0
                t.completed_at, t.lease_owner, t.error = utcnow(), "", ""
                db.commit()
            set_agent(step, "completed", progress=1.0, project_id=project_id, inc="ok")
            audit("task", f"{step} completed", agent=step, project_id=project_id)
            await asyncio.sleep(0)
            self._after_task(project_id, exec_id)
        except Exception as e:  # noqa: BLE001
            code = getattr(e, "code", type(e).__name__)
            retryable = getattr(e, "retryable", True)
            msg = str(e)[:1500]
            with SessionLocal() as db:
                t = db.get(Task, task_id)
                t.error, t.error_code, t.lease_owner = msg, code, ""
                if retryable and t.retry_count < t.max_retries:
                    t.retry_count += 1
                    t.status = "queued"
                    final = False
                else:
                    t.status = "failed"
                    t.completed_at = utcnow()
                    final = True
                    p = db.get(Project, project_id)
                    p.status, p.error = "failed", f"{step}: {msg[:400]}"
                    ex = db.get(WorkflowExecution, exec_id) if exec_id else None
                    if ex:
                        ex.status = "failed"
                    project_event(p)
                db.commit()
            set_agent(step, "failed" if final else "queued", project_id=project_id, inc="fail" if final else None)
            audit("error", f"{step} {'failed' if final else 'will retry'} [{code}]: {msg[:300]}",
                  agent=step, project_id=project_id)
        finally:
            self._running.discard(task_id)
            asyncio.get_running_loop().call_later(8, _idle_if_done, step)

    def _after_task(self, project_id: int, execution_id: int | None = None) -> None:
        with SessionLocal() as db:
            q = select(Task).where(Task.project_id == project_id)
            if execution_id:
                q = q.where(Task.execution_id == execution_id)  # earlier runs don't block this one
            tasks = list(db.scalars(q))
            if tasks and all(t.status == "completed" for t in tasks):
                ex = db.get(WorkflowExecution, execution_id) if execution_id else None
                if ex and ex.status == "running":
                    ex.status, ex.finished_at = "completed", utcnow()
                p = db.get(Project, project_id)
                if p.status == "in_production":
                    if p.output_path and _needs_approval(db, ex):
                        p.status = "awaiting_approval"
                        if not db.scalar(select(Approval).where(Approval.project_id == project_id,
                                                               Approval.status == "pending")):
                            db.add(Approval(project_id=project_id, kind="final_video"))
                    else:
                        p.status = "ready"
                    db.commit()
                    project_event(p)
                    audit("workflow", f"Project '{p.name}' finished – {p.status}", project_id=project_id)
                db.commit()


def _idle_if_done(code: str) -> None:
    with SessionLocal() as db:
        busy = db.scalar(select(Task).where(Task.receiver_agent == code, Task.status.in_(["running", "queued"])))
        a = db.scalar(select(Agent).where(Agent.code == code))
        if a and not busy and a.status in ("completed", "failed"):
            a.status, a.progress, a.current_task = "idle", 0, ""
            db.commit()
            bus.publish("agent", {"code": code, "status": "idle", "current_task": "", "progress": 0})


worker = Worker()


# ------------------------------------------------------------------ helpers --
def _project(project_id: int) -> Project:
    with SessionLocal() as db:
        return db.get(Project, project_id)


def _brand(p: Project) -> Brand | None:
    if not p.brand_id:
        return None
    with SessionLocal() as db:
        return db.get(Brand, p.brand_id)


def _agent(code: str) -> Agent:
    with SessionLocal() as db:
        return db.scalar(select(Agent).where(Agent.code == code))


def _task_out(project_id: int, step: str) -> dict:
    with SessionLocal() as db:
        t = db.scalar(select(Task).where(Task.project_id == project_id, Task.step == step,
                                         Task.status == "completed").order_by(Task.id.desc()))
        return t.output_data if t else {}


def _lang_rule(p: Project) -> str:
    if p.language == "si":
        return ("Write ALL audience-facing text (headline, voiceover, cta, lines) in natural Sinhala using Sinhala "
                "Unicode script (සිංහල). Keep technical descriptions and prompts in English.")
    return "Write all text in clear, natural English."


def _brief(p: Project, brand: Brand | None, extra: bool = True) -> str:
    parts = [f"Project: {p.name}", f"Objective: {p.objective or 'brand awareness'}",
             f"Product/service: {p.product or 'n/a'}", f"Instructions: {p.instructions or 'n/a'}",
             f"Audience: {p.target_audience or 'general'}", f"Duration: {p.duration}s, aspect {p.aspect_ratio}",
             f"Visual style: {p.visual_style or 'modern, premium'}", f"Call to action: {p.call_to_action or 'n/a'}"]
    if brand:
        parts.append(f"Brand: {brand.name}. Voice: {brand.brand_voice or 'n/a'}. "
                     f"Guidelines: {brand.guidelines or 'n/a'}. Prohibited: {brand.prohibited_content or 'n/a'}. "
                     f"Approved claims: {brand.approved_claims or 'n/a'}")
    return "\n".join(parts)


def _progress(step: str, project_id: int):
    def cb(state: str) -> None:
        set_agent(step, state, project_id=project_id)
    return cb


async def _llm(step: str, p: Project, user: str, schema: dict | None = None, prefer_cloud: bool = False,
               num_predict: int | None = None) -> dict:
    a = _agent(step)
    try:
        res = await chat_json(step, a.system_prompt, user, schema=schema, temperature=a.temperature,
                              project_id=p.id, prefer_cloud=prefer_cloud, num_predict=num_predict,
                              on_wait=_progress(step, p.id))
    except LLMError as e:
        raise TaskFailed(e.code, str(e), retryable=e.code not in ("MODEL_MISSING",)) from e
    set_agent(step, WORK_STATUS.get(step, "generating"), progress=0.9, project_id=p.id)
    return res


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or list(props)}


S = {"type": "string"}


# ------------------------------------------------------------------ handlers -
async def h_director(pid: int, tid: int, step: str) -> dict:
    p = _project(pid)
    out = await _llm(step, p, f"Brief:\n{_brief(p, _brand(p))}\n\nReturn JSON: summary (1-2 sentences), "
                              "key_message, tone, risks (list of short strings), plan (list of 4-6 short steps).",
                     schema=_obj({"summary": S, "key_message": S, "tone": S,
                                  "risks": {"type": "array", "items": S}, "plan": {"type": "array", "items": S}}))
    return out


async def h_research(pid: int, tid: int, step: str) -> dict:
    p = _project(pid)
    b = _brand(p)
    docs = knowledge.search(b.id, f"{p.product} {p.objective} {p.instructions}", limit=3) if b else []
    notes = "\n".join(f"- {d['title']}: {d['snippet']}" for d in docs) or "No stored brand documents."
    plan = _task_out(pid, "director")
    out = await _llm(step, p, f"Brief:\n{_brief(p, b)}\nDirector summary: {plan.get('summary', '')}\n"
                              f"Brand notes:\n{notes}\n\nReturn JSON: audience_insights (list of 3), "
                              "selling_points (list of 3, only from the information given), "
                              "summary (2 sentences).",
                     schema=_obj({"audience_insights": {"type": "array", "items": S},
                                  "selling_points": {"type": "array", "items": S}, "summary": S}))
    out["sources"] = [d["title"] for d in docs]
    out["live_web_research"] = False
    with SessionLocal() as db:
        db.get(Project, pid).research = out
        db.commit()
    return out


async def h_creative(pid: int, tid: int, step: str) -> dict:
    p = _project(pid)
    r = _task_out(pid, "research")
    out = await _llm(step, p, f"Brief:\n{_brief(p, _brand(p))}\nResearch: {r.get('summary', '')}\n"
                              f"Selling points: {r.get('selling_points', [])}\n\nReturn JSON: title, big_idea "
                              "(1 sentence), tone, visual_style, palette (3 hex colours like #0B1120, dark first).",
                     schema=_obj({"title": S, "big_idea": S, "tone": S, "visual_style": S,
                                  "palette": {"type": "array", "items": S}}), prefer_cloud=True)
    pal = [c for c in out.get("palette", []) if isinstance(c, str) and len(c.lstrip("#")) == 6]
    try:
        [int(c.lstrip("#"), 16) for c in pal]
    except ValueError:
        pal = []
    out["palette"] = ["#" + c.lstrip("#") for c in pal[:3]] if len(pal) >= 2 else DEFAULT_PALETTE
    with SessionLocal() as db:
        db.get(Project, pid).concept = out
        db.commit()
    return out


def scene_count(duration: int) -> int:
    return max(2, min(8, round(duration / 3.5)))


async def h_script(pid: int, tid: int, step: str) -> dict:
    p = _project(pid)
    c = _task_out(pid, "creative")
    n = scene_count(p.duration)
    out = await _llm(step, p, f"Brief:\n{_brief(p, _brand(p))}\nConcept: {c.get('big_idea', '')} "
                              f"(tone: {c.get('tone', '')})\n{_lang_rule(p)}\n\nWrite a {p.duration}-second ad. "
                              f"Return JSON: hook (short), lines (exactly {n} short voice-over lines, max 12 words "
                              "each), cta (max 6 words).",
                     schema=_obj({"hook": S, "lines": {"type": "array", "items": S}, "cta": S}))
    out["lines"] = [str(x) for x in out.get("lines", []) if str(x).strip()][:n] or [p.name]
    with SessionLocal() as db:
        pp = db.get(Project, pid)
        pp.script = out
        if not pp.call_to_action and out.get("cta"):
            pp.call_to_action = out["cta"][:120]
        db.commit()
    return out


async def h_storyboard(pid: int, tid: int, step: str) -> dict:
    p = _project(pid)
    sc = _task_out(pid, "script_writer")
    lines = sc.get("lines", [])
    n = len(lines) or scene_count(p.duration)
    scene_schema = _obj({"description": S, "headline": S, "voiceover": S,
                         "camera": {"type": "string", "enum": CAMERAS},
                         "transition": {"type": "string", "enum": list(TRANSITIONS)},
                         "duration": {"type": "number"}})
    out = await _llm(step, p, f"Ad duration: {p.duration}s, {p.aspect_ratio}. Visual style: "
                              f"{p.visual_style or 'modern premium'}.\n{_lang_rule(p)}\nScript lines:\n" +
                     "\n".join(f"{i + 1}. {l}" for i, l in enumerate(lines)) +
                     f"\n\nCreate exactly {n} scenes, one per line. For each: description (English, what is "
                     "shown), headline (on-screen title, max 5 words), voiceover (the line), camera, transition, "
                     f"duration (seconds; all durations sum to {p.duration}). Return JSON: scenes.",
                     schema=_obj({"scenes": {"type": "array", "items": scene_schema}}), num_predict=1536)
    scenes = [s for s in out.get("scenes", []) if isinstance(s, dict)][:8]
    if not scenes:
        raise TaskFailed("INVALID_STORYBOARD", "Storyboard contained no scenes")
    durs = [max(1.0, float(s.get("duration") or 0) or p.duration / len(scenes)) for s in scenes]
    k = p.duration / sum(durs)
    durs = [round(d * k, 2) for d in durs]
    durs[-1] = round(p.duration - sum(durs[:-1]), 2)
    with SessionLocal() as db:
        pp = db.get(Project, pid)
        keep = [s for s in pp.scenes if s.locked]
        for s in list(pp.scenes):
            if not s.locked:
                db.delete(s)
        db.flush()
        if not keep:
            for i, (s, d) in enumerate(zip(scenes, durs)):
                db.add(Scene(project_id=pid, order=i, duration=d, description=str(s.get("description", ""))[:1000],
                             headline=str(s.get("headline", ""))[:200],
                             voiceover=str(s.get("voiceover", lines[i] if i < len(lines) else ""))[:600],
                             camera=s.get("camera") if s.get("camera") in CAMERAS else CAMERAS[i % 4],
                             transition=s.get("transition") if s.get("transition") in TRANSITIONS else "fade",
                             status="planned"))
        db.commit()
    return {"scenes": scenes, "durations": durs}


async def h_prompts(pid: int, tid: int, step: str) -> dict:
    p = _project(pid)
    with SessionLocal() as db:
        scenes = list(db.get(Project, pid).scenes)
    c = _task_out(pid, "creative")
    listing = "\n".join(f"{i + 1}. {s.description}" for i, s in enumerate(scenes))
    out = await _llm(step, p, f"Visual style: {c.get('visual_style', p.visual_style)}. Product: {p.product}.\n"
                              f"Scenes:\n{listing}\n\nFor each scene return image_prompt, video_prompt and "
                              "negative_prompt (English, max 40 words each). Return JSON: prompts (same order).",
                     schema=_obj({"prompts": {"type": "array", "items": _obj(
                         {"image_prompt": S, "video_prompt": S, "negative_prompt": S})}}), num_predict=1536)
    prompts = out.get("prompts", [])
    with SessionLocal() as db:
        for s, pr in zip(db.get(Project, pid).scenes, prompts):
            if isinstance(pr, dict) and not s.locked:
                s.image_prompt = str(pr.get("image_prompt", ""))[:1000]
                s.video_prompt = str(pr.get("video_prompt", ""))[:1000]
        db.commit()
    return {"count": len(prompts)}


async def h_images(pid: int, tid: int, step: str) -> dict:
    """Assign uploaded product/reference images to scenes; other scenes get original generated backgrounds."""
    with SessionLocal() as db:
        p = db.get(Project, pid)
        imgs = list(db.scalars(select(MediaAsset).where(MediaAsset.project_id == pid,
                                                        MediaAsset.kind.in_(["image", "product"]))
                               .order_by(MediaAsset.id)))
        if not imgs and p.brand_id:
            imgs = list(db.scalars(select(MediaAsset).where(MediaAsset.brand_id == p.brand_id,
                                                            MediaAsset.kind.in_(["image", "product"]))))
        used = 0
        for i, s in enumerate(p.scenes):
            if s.locked:
                continue
            if imgs and (i % 2 == 0 or len(imgs) > 1):
                s.asset_id = imgs[used % len(imgs)].id
                used += 1
            else:
                s.asset_id = None
            s.provider = "local"
            s.status = "asset_ready"
        db.commit()
    return {"uploaded_images_used": used, "generated_backgrounds": "original vector backgrounds for the rest",
            "local_image_generation": "disabled (ComfyUI not configured)"}


async def h_video_producer(pid: int, tid: int, step: str) -> dict:
    p = _project(pid)
    if p.provider != "local":
        raise TaskFailed("PROVIDER_NOT_CONFIGURED",
                         f"Video provider '{p.provider}' is Not Configured. Use the local FFmpeg engine.", False)
    with SessionLocal() as db:
        for s in db.get(Project, pid).scenes:
            if s.camera not in CAMERAS:
                s.camera = "zoom_in"
            s.status = "motion_planned"
        db.commit()
    return {"engine": "local-ffmpeg-motion", "note": "Locally rendered motion graphics, not generative AI video"}


async def h_voice(pid: int, tid: int, step: str) -> dict:
    p = _project(pid)
    with SessionLocal() as db:
        upload = db.scalar(select(MediaAsset).where(MediaAsset.project_id == pid, MediaAsset.kind == "voiceover"))
        scenes = list(db.get(Project, pid).scenes)
    if upload:
        return {"mode": "uploaded", "asset_id": upload.id}
    if not p.voice_type.startswith("windows"):
        return {"mode": "none", "note": "No voice-over requested"}
    if not tts.supports(p.language):
        return {"mode": "silent", "note": f"No installed TTS voice supports '{p.language}'. Upload a voice-over "
                                           "to add narration; the video is rendered with music only."}
    gender = "male" if p.voice_type.endswith("male") and not p.voice_type.endswith("female") else "female"
    files = []
    vdir = storage("projects", str(pid), "voice")
    for s in scenes:
        if s.voiceover.strip():
            out = vdir / f"scene_{s.order:02d}.wav"
            await asyncio.to_thread(tts.synthesize, s.voiceover, out, p.language, gender, 0)
            files.append(str(out))
        else:
            files.append("")
    return {"mode": "windows-tts", "files": files, "voice": tts.pick_voice(p.language, gender)}


async def h_sound(pid: int, tid: int, step: str) -> dict:
    p = _project(pid)
    with SessionLocal() as db:
        up = db.scalar(select(MediaAsset).where(MediaAsset.project_id == pid, MediaAsset.kind == "music"))
    if up:
        return {"music": "uploaded", "asset_id": up.id}
    return {"music": p.music if p.music in ("none", "ambient") else "ambient",
            "note": "ambient = original synthesized pad generated by FFmpeg (no third-party audio)"}


def build_render_spec(pid: int, preview: bool = False) -> tuple[RenderSpec, Path, Path]:
    with SessionLocal() as db:
        p = db.get(Project, pid)
        scenes = list(p.scenes)
        if not scenes:
            raise TaskFailed("NO_SCENES", "Project has no scenes to render", False)
        brand = db.get(Brand, p.brand_id) if p.brand_id else None
        logo = None
        if p.logo:
            logo = db.scalar(select(MediaAsset).where(MediaAsset.project_id == pid, MediaAsset.kind == "logo")) or \
                (db.scalar(select(MediaAsset).where(MediaAsset.brand_id == p.brand_id, MediaAsset.kind == "logo"))
                 if p.brand_id else None)
        vo = db.scalar(select(MediaAsset).where(MediaAsset.project_id == pid, MediaAsset.kind == "voiceover"))
        mu = db.scalar(select(MediaAsset).where(MediaAsset.project_id == pid, MediaAsset.kind == "music"))
        assets = {a.id: a for a in db.scalars(select(MediaAsset).where(
            MediaAsset.id.in_([s.asset_id for s in scenes if s.asset_id] or [-1])))}
        palette = (p.concept or {}).get("palette") or (brand.colors if brand and brand.colors else DEFAULT_PALETTE)
        voice = _task_out(pid, "voice_artist")
        vfiles = voice.get("files", []) if voice.get("mode") == "windows-tts" else []
        sound = _task_out(pid, "sound_designer")
        music_mode = "upload" if mu else (sound.get("music") or p.music)
        res = resources.profile_settings["preview_height"] if preview else p.resolution
        w, h = dims(p.aspect_ratio, res)
        fps = p.fps
        specs = [SceneSpec(index=s.order, duration=float(s.duration), headline=s.headline,
                           caption=s.voiceover if p.captions else "", camera=s.camera, transition=s.transition,
                           image_path=Path(assets[s.asset_id].path) if s.asset_id in assets else None,
                           palette=palette, style_seed=pid * 100 + s.order) for s in scenes]
        spec = RenderSpec(width=w, height=h, fps=fps, language=p.language, scenes=specs,
                          logo_path=Path(logo.path) if logo else None,
                          voice_paths=[Path(f) if f else None for f in vfiles] + [None] * (len(specs) - len(vfiles)),
                          voiceover_full=Path(vo.path) if vo else None, music_path=Path(mu.path) if mu else None,
                          music_mode=music_mode if music_mode in ("none", "ambient", "upload") else "ambient",
                          cta=p.call_to_action, brand_name=brand.name if brand else "")
        tag = "preview" if preview else "final"
        work = storage("projects", str(pid), "work_" + tag)
        slug = "".join(ch if ch.isalnum() else "-" for ch in p.name.lower()).strip("-")[:50] or f"project-{pid}"
        out = storage("projects", str(pid), "preview.mp4") if preview else storage("exports", f"{slug}-{pid}.mp4")
        return spec, work, out


async def render_project(pid: int, step: str = "video_editor", preview: bool = False) -> dict:
    spec, work, out = build_render_spec(pid, preview)
    on_wait = _progress(step, pid)
    async with resources.render_slot(f"render:{pid}", on_wait=lambda k: on_wait("queued")):
        await resources.wait_for_resources(on_wait=lambda r: on_wait("waiting_ram"))
        async with resources.gpu_slot(f"render:{pid}", on_wait=lambda k: on_wait("waiting_gpu")):
            # Free Qwen VRAM before the GPU encode, as the resource policy requires.
            before = gpu_info().used_mb
            await ollama_unload()
            await asyncio.sleep(1.0)
            after = gpu_info().used_mb
            set_agent(step, "rendering", progress=0.1, project_id=pid)

            def prog(frac: float, msg: str) -> None:
                set_agent(step, "rendering", task=msg, progress=round(frac, 2), project_id=pid)

            loop = asyncio.get_running_loop()
            try:
                summary = await asyncio.to_thread(
                    render, spec, work, out,
                    lambda f, m: loop.call_soon_threadsafe(prog, f, m))
            except FFmpegError as e:
                raise TaskFailed("RENDER_FAILED", str(e)) from e
    summary["vram_before_unload_mb"], summary["vram_after_unload_mb"] = before, after
    with SessionLocal() as db:
        db.add(RenderJob(project_id=pid, encoder=summary["encoder"], width=summary["width"] or 0,
                         height=summary["height"] or 0, fps=int(summary["fps"] or 0),
                         seconds_taken=summary["render_seconds"], output_path=str(out), status="completed",
                         probe=summary))
        p = db.get(Project, pid)
        if not preview:
            p.output_path = str(out)
        for s in p.scenes:
            s.status = "rendered"
        db.commit()
    audit("render", f"Rendered {'preview' if preview else 'final'} {summary['width']}x{summary['height']} "
                    f"{summary['duration']:.1f}s with {summary['encoder']} in {summary['render_seconds']}s",
          agent=step, project_id=pid)
    return summary


async def h_editor(pid: int, tid: int, step: str) -> dict:
    return await render_project(pid, step)


async def h_qc(pid: int, tid: int, step: str) -> dict:
    p = _project(pid)
    r = _task_out(pid, "video_editor")
    issues: list[str] = []
    out_path = Path(p.output_path) if p.output_path else None
    if not out_path or not out_path.exists():
        raise TaskFailed("QC_NO_FILE", "Rendered file is missing")
    from ..services.ffmpeg_tools import probe, summarize_probe
    info = summarize_probe(probe(out_path))
    w, h = dims(p.aspect_ratio, p.resolution)
    if abs(info["duration"] - p.duration) > 0.6:
        issues.append(f"Duration {info['duration']:.2f}s differs from target {p.duration}s")
    if (info["width"], info["height"]) != (w, h):
        issues.append(f"Resolution {info['width']}x{info['height']} != {w}x{h}")
    if info["fps"] and abs(info["fps"] - p.fps) > 0.1:
        issues.append(f"FPS {info['fps']} != {p.fps}")
    if r.get("audio_enabled") and not info["has_audio"]:
        issues.append("Audio expected but missing")
    with SessionLocal() as db:
        texts = [f"{s.order + 1}: {s.headline} | {s.voiceover}" for s in db.get(Project, pid).scenes]
    review = await _llm(step, p, "On-screen text of the ad:\n" + "\n".join(texts) + f"\nCTA: {p.call_to_action}\n\n"
                        "Return JSON: score (1-10), problems (list of short strings; empty if none), verdict "
                        "('pass' or 'revise').",
                        schema=_obj({"score": {"type": "integer"}, "problems": {"type": "array", "items": S},
                                     "verdict": S}), prefer_cloud=True)
    report = {"technical": info, "technical_issues": issues, "text_review": review,
              "passed": not issues, "human_review_required": True}
    with SessionLocal() as db:
        db.get(Project, pid).qc_report = report
        db.commit()
    if issues:
        raise TaskFailed("QC_FAILED", "; ".join(issues), retryable=False)
    return report


async def h_social(pid: int, tid: int, step: str) -> dict:
    p = _project(pid)
    c = _task_out(pid, "creative")
    out = await _llm(step, p, f"Ad: {p.name}. Idea: {c.get('big_idea', '')}. CTA: {p.call_to_action}.\n"
                              f"{_lang_rule(p)}\nReturn JSON: facebook (caption), instagram (caption), "
                              "youtube_title, hashtags (list of 6-10).",
                     schema=_obj({"facebook": S, "instagram": S, "youtube_title": S,
                                  "hashtags": {"type": "array", "items": S}}))
    out["published"] = False
    with SessionLocal() as db:
        db.get(Project, pid).social = out
        db.commit()
    set_agent(step, "waiting_approval", project_id=pid)
    return out


async def run_custom_agent(pid: int, tid: int, step: str) -> dict:
    """Hired agents: run their own system prompt on the task instructions via the shared model."""
    p = _project(pid)
    with SessionLocal() as db:
        t = db.get(Task, tid)
        instr = t.instructions
        upstream = {u.step: u.output_data for u in db.scalars(select(Task).where(Task.id.in_(t.depends_on or [-1])))}
        t.input_data = upstream
        db.commit()
        scenes = [f"{s.order + 1}. {s.headline} | {s.voiceover}" for s in db.get(Project, pid).scenes]
    # Bounded context: each upstream output is truncated so the prompt fits the 4096-token window.
    up = "\n".join(f"[{k}] {json.dumps(v, ensure_ascii=False)[:600]}" for k, v in upstream.items()) or "none"
    res = await _llm(step, p, f"Brief:\n{_brief(p, _brand(p))}\nYour task: {instr}\nWork handed to you:\n{up}\n"
                              f"Current scenes:\n{chr(10).join(scenes) or 'none'}\n\n"
                              'Return JSON: {"summary": "...", "result": ...}.')
    return res


HANDLERS = {"director": h_director, "research": h_research, "creative": h_creative, "script_writer": h_script,
            "storyboard": h_storyboard, "prompt_engineer": h_prompts, "image_artist": h_images,
            "video_producer": h_video_producer, "voice_artist": h_voice, "sound_designer": h_sound,
            "video_editor": h_editor, "qc": h_qc, "social_media": h_social}
