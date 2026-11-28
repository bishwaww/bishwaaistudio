"""REST + SSE API."""
from __future__ import annotations

import asyncio
import hashlib
import json
import mimetypes
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import func, select

from ..agents.definitions import AGENT_STATUSES, PIPELINE
from ..config import PROFILES, settings, storage
from ..database.models import (Agent, ApiUsage, Approval, AuditLog, Brand, ChatMessage, KnowledgeDoc, LlmCall,
                               MediaAsset, Project, RenderJob, ScheduledJob, Scene, SessionLocal, Task, utcnow)
from ..orchestration import engine as eng
from ..providers import tts
from ..providers.llm import LLMError, chat_json, claude_configured, ollama_status, ollama_unload
from ..resource_manager.manager import resources
from ..services import knowledge
from ..services.events import audit, bus
from ..services.ffmpeg_tools import nvenc_works
from ..services.renderer import CAMERAS, TRANSITIONS
from .schemas import (AgentIn, BrandIn, ChatIn, DocIn, ProjectIn, RuntimeSettingsIn, SceneIn, ScheduleIn)

router = APIRouter(prefix="/api")

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp"}
AUDIO_EXT = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac"}
VIDEO_EXT = {".mp4", ".mov", ".webm"}
FONT_EXT = {".ttf", ".otf"}
DOC_EXT = {".pdf", ".txt", ".md", ".csv", ".json", ".srt"}
KINDS = {"image": IMAGE_EXT, "product": IMAGE_EXT, "logo": IMAGE_EXT, "reference": IMAGE_EXT | VIDEO_EXT,
         "voiceover": AUDIO_EXT, "music": AUDIO_EXT, "audio": AUDIO_EXT, "video": VIDEO_EXT, "font": FONT_EXT,
         "document": DOC_EXT, "attachment": IMAGE_EXT | DOC_EXT}


def row(o) -> dict:
    d = {c.name: getattr(o, c.name) for c in o.__table__.columns}
    return d


def _get(db, model, id_: int):
    o = db.get(model, id_)
    if not o:
        raise HTTPException(404, f"{model.__name__} {id_} not found")
    return o


# ------------------------------------------------------------------ system ---
@router.get("/health")
async def health():
    st = await ollama_status()
    return {"status": "ok", "ollama": st.get("reachable"), "ollama_version": st.get("version"),
            "model_installed": any(m["name"] == settings.ollama_model for m in st.get("models", [])),
            "nvenc": nvenc_works(), "ffmpeg": shutil.which("ffmpeg") is not None,
            "claude_configured": claude_configured(), "profile": resources.profile, **_brain()}


def _brain() -> dict:
    from ..providers import claude as cl
    s = cl.get_settings()
    ok, why = cl.usable()
    label = next((m["label"].split(" —")[0] for m in cl.MODELS if m["id"] == s["model"]), s["model"])
    return {"claude_mode": s["mode"], "claude_model": s["model"], "claude_active": ok, "claude_reason": why,
            "brain": f"{label} (Qwen fallback)" if ok else "Local Qwen 3.5 4B"}


@router.get("/events")
async def events(request: Request):
    q = bus.subscribe()

    async def gen():
        try:
            yield "retry: 3000\n\n"
            while True:
                if await request.is_disconnected():
                    break
                try:
                    payload = await asyncio.wait_for(q.get(), timeout=15)
                    yield f"data: {payload}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            bus.unsubscribe(q)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/hardware")
async def hardware():
    snap = await asyncio.to_thread(resources.snapshot)
    st = await ollama_status()
    with SessionLocal() as db:
        counts = dict(db.execute(select(Task.status, func.count()).group_by(Task.status)).all())
        last = db.scalar(select(LlmCall).where(LlmCall.tokens_per_second > 0).order_by(LlmCall.id.desc()))
        rj = db.scalar(select(RenderJob).order_by(RenderJob.id.desc()))
    snap.update({"ollama": st, "tasks": counts, "last_tokens_per_second": last.tokens_per_second if last else None,
                 "last_render": row(rj) if rj else None, "nvenc": nvenc_works()})
    return snap


@router.get("/settings")
async def get_settings():
    return {"hardware_profile": resources.profile, "profiles": PROFILES,
            "intelligence_mode": settings.intelligence_mode, "claude_configured": claude_configured(),
            "anthropic_model": settings.anthropic_model or None, "allow_paid_apis": settings.allow_paid_apis,
            "ollama_model": settings.ollama_model, "ollama_fallback_model": settings.ollama_fallback_model,
            "context_length": resources.profile_settings["num_ctx"], "timezone": settings.default_timezone,
            "budgets": {"project": settings.default_project_budget_usd, "daily": settings.daily_api_budget_usd,
                        "monthly": settings.monthly_api_budget_usd}, "usd_to_lkr": settings.usd_to_lkr,
            "tts_voices": tts.list_voices(), "storage_dir": str(settings.storage_dir),
            "providers": {"video": {"local-ffmpeg": "ready", "kling": "Not Configured", "runway": "Not Configured",
                                    "veo": "Not Configured"},
                          "image": {"uploads": "ready", "generated-backgrounds": "ready",
                                    "comfyui": "Not Configured"},
                          "tts": {"windows-sapi": "ready (English only)" if tts.list_voices() else "unavailable",
                                  "cloud": "Not Configured"}}}


@router.put("/settings")
async def put_settings(body: RuntimeSettingsIn):
    if body.hardware_profile:
        if body.hardware_profile not in PROFILES:
            raise HTTPException(400, "unknown profile")
        resources.profile = body.hardware_profile
    if body.intelligence_mode:
        if body.intelligence_mode not in ("local", "hybrid", "cloud"):
            raise HTTPException(400, "unknown mode")
        if body.intelligence_mode != "local" and not claude_configured():
            raise HTTPException(400, "Claude is not configured (set ANTHROPIC_API_KEY, ANTHROPIC_MODEL and "
                                     "ALLOW_PAID_APIS=true in .env). Staying in Local Only mode.")
        settings.intelligence_mode = body.intelligence_mode
    audit("settings", f"Runtime settings changed: {body.model_dump(exclude_none=True)}")
    return await get_settings()


# ------------------------------------------------------------------ models ---
@router.get("/models")
async def models():
    st = await ollama_status()
    with SessionLocal() as db:
        stats = db.execute(select(LlmCall.model, func.count(), func.avg(LlmCall.tokens_per_second),
                                  func.avg(LlmCall.total_seconds), func.sum(LlmCall.json_valid))
                           .group_by(LlmCall.model)).all()
    st["stats"] = [{"model": m, "calls": c, "avg_tps": round(t or 0, 1), "avg_seconds": round(s or 0, 1),
                    "json_valid": v} for m, c, t, s, v in stats]
    st["configured"] = {"primary": settings.ollama_model, "fallback": settings.ollama_fallback_model,
                        "active": resources.active_model()}
    return st


@router.post("/models/unload")
async def unload():
    await ollama_unload()
    audit("model", "Model unloaded on request")
    return await ollama_status()


@router.post("/models/test")
async def test_model():
    try:
        r = await chat_json("system", "You are a health check. Return JSON only.",
                            'Return {"status": "LOCAL_AI_READY"}', schema={"type": "object", "properties": {
                                "status": {"type": "string"}}, "required": ["status"]}, num_predict=32)
    except LLMError as e:
        raise HTTPException(503, f"[{e.code}] {e}")
    with SessionLocal() as db:
        last = db.scalar(select(LlmCall).order_by(LlmCall.id.desc()))
    return {"result": r, "call": row(last) if last else None}


# ------------------------------------------------------------------ agents ---
@router.get("/agents")
async def list_agents(include_archived: bool = False):
    with SessionLocal() as db:
        q = select(Agent).order_by(Agent.desk, Agent.id)
        if not include_archived:
            q = q.where(Agent.lifecycle != "archived")
        return [row(a) for a in db.scalars(q)]


@router.get("/agents/statuses")
async def statuses():
    return AGENT_STATUSES


@router.get("/agents/{code}")
async def get_agent(code: str):
    with SessionLocal() as db:
        a = db.scalar(select(Agent).where(Agent.code == code))
        if not a:
            raise HTTPException(404, "agent not found")
        tasks = [row(t) for t in db.scalars(select(Task).where(Task.receiver_agent == code)
                                            .order_by(Task.id.desc()).limit(20))]
        return {**row(a), "recent_tasks": tasks}


def _slug(s: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in s.lower()).strip("_")[:30] or "agent"


@router.post("/agents")
async def hire(body: AgentIn):
    with SessionLocal() as db:
        code = f"{_slug(body.title)}_{uuid.uuid4().hex[:4]}"
        desk = (db.scalar(select(func.max(Agent.desk))) or 0) + 1
        a = Agent(code=code, engine="llm", desk=desk, builtin=False, **body.model_dump())
        db.add(a)
        db.commit()
        audit("agent", f"Hired {a.name} ({a.title})", agent=code)
        bus.publish("agents_changed", {})
        return row(a)


@router.put("/agents/{code}")
async def edit_agent(code: str, body: AgentIn):
    with SessionLocal() as db:
        a = db.scalar(select(Agent).where(Agent.code == code))
        if not a:
            raise HTTPException(404)
        for k, v in body.model_dump().items():
            setattr(a, k, v)
        db.commit()
        bus.publish("agents_changed", {})
        return row(a)


@router.post("/agents/{code}/duplicate")
async def duplicate_agent(code: str):
    with SessionLocal() as db:
        a = db.scalar(select(Agent).where(Agent.code == code))
        if not a:
            raise HTTPException(404)
        d = {k: v for k, v in row(a).items() if k not in ("id", "code", "created_at", "status", "current_task",
                                                         "progress", "completed_jobs", "failed_jobs", "builtin",
                                                         "desk")}
        d["name"] = a.name + " (copy)"
        n = Agent(code=f"{_slug(a.title)}_{uuid.uuid4().hex[:4]}", builtin=False,
                  desk=(db.scalar(select(func.max(Agent.desk))) or 0) + 1, **d)
        if n.engine != "llm":
            n.engine = "llm"
        db.add(n)
        db.commit()
        bus.publish("agents_changed", {})
        return row(n)


@router.post("/agents/{code}/lifecycle/{action}")
async def lifecycle(code: str, action: str):
    m = {"pause": "paused", "activate": "active", "archive": "archived", "restore": "active"}
    if action not in m:
        raise HTTPException(400, "action must be pause|activate|archive|restore")
    with SessionLocal() as db:
        a = db.scalar(select(Agent).where(Agent.code == code))
        if not a:
            raise HTTPException(404)
        if a.builtin and action == "archive":
            raise HTTPException(400, "Core production agents cannot be archived (they are required by the "
                                     "video pipeline); pause instead.")
        a.lifecycle = m[action]
        a.status = "offline" if m[action] != "active" else "idle"
        db.commit()
        bus.publish("agents_changed", {})
        return row(a)


@router.post("/agents/{code}/test")
async def test_agent(code: str, payload: dict):
    prompt = str(payload.get("prompt", "Introduce yourself in one sentence."))[:2000]
    with SessionLocal() as db:
        a = db.scalar(select(Agent).where(Agent.code == code))
    if not a:
        raise HTTPException(404)
    if a.engine != "llm":
        raise HTTPException(400, f"{a.name} uses the {a.engine} engine, not an LLM; test it through a project.")
    eng.set_agent(code, "thinking", task="Test prompt")
    try:
        res = await chat_json(code, a.system_prompt or f"You are {a.title}. Return JSON only.",
                              prompt + '\nReturn JSON: {"answer": "..."}', temperature=a.temperature,
                              on_wait=lambda s: eng.set_agent(code, s))
        eng.set_agent(code, "idle", task="")
        return res
    except LLMError as e:
        eng.set_agent(code, "failed", task=str(e)[:200])
        raise HTTPException(503, f"[{e.code}] {e}")


# ------------------------------------------------------------------ brands ---
@router.get("/brands")
async def brands():
    with SessionLocal() as db:
        out = []
        for b in db.scalars(select(Brand).order_by(Brand.name)):
            d = row(b)
            d["doc_count"] = db.scalar(select(func.count()).select_from(KnowledgeDoc)
                                       .where(KnowledgeDoc.brand_id == b.id))
            d["asset_count"] = db.scalar(select(func.count()).select_from(MediaAsset)
                                         .where(MediaAsset.brand_id == b.id))
            out.append(d)
        return out


@router.post("/brands")
async def create_brand(body: BrandIn):
    with SessionLocal() as db:
        if db.scalar(select(Brand).where(Brand.name == body.name)):
            raise HTTPException(409, "brand exists")
        b = Brand(**body.model_dump())
        db.add(b)
        db.commit()
        return row(b)


@router.get("/brands/{bid}")
async def get_brand(bid: int):
    with SessionLocal() as db:
        b = _get(db, Brand, bid)
        docs = [row(d) for d in db.scalars(select(KnowledgeDoc).where(KnowledgeDoc.brand_id == bid))]
        assets = [row(a) for a in db.scalars(select(MediaAsset).where(MediaAsset.brand_id == bid))]
        projects = [{"id": p.id, "name": p.name, "status": p.status}
                    for p in db.scalars(select(Project).where(Project.brand_id == bid))]
        return {**row(b), "docs": docs, "assets": assets, "projects": projects}


@router.put("/brands/{bid}")
async def update_brand(bid: int, body: BrandIn):
    with SessionLocal() as db:
        b = _get(db, Brand, bid)
        for k, v in body.model_dump().items():
            setattr(b, k, v)
        db.commit()
        return row(b)


@router.post("/brands/{bid}/docs")
async def add_doc(bid: int, body: DocIn):
    with SessionLocal() as db:
        _get(db, Brand, bid)
        d = KnowledgeDoc(brand_id=bid, title=body.title, content=body.content)
        db.add(d)
        db.commit()
        knowledge.index_doc(d)
        return row(d)


@router.delete("/brands/{bid}/docs/{did}")
async def del_doc(bid: int, did: int):
    with SessionLocal() as db:
        d = _get(db, KnowledgeDoc, did)
        db.delete(d)
        db.commit()
    knowledge.unindex_doc(did)
    return {"deleted": did}


@router.get("/brands/{bid}/search")
async def search_brand(bid: int, q: str):
    return knowledge.search(bid, q, limit=10)


# ------------------------------------------------------------------ media ----
@router.post("/media")
async def upload(file: UploadFile = File(...), kind: str = Form("image"), project_id: int | None = Form(None),
                 brand_id: int | None = Form(None)):
    if kind not in KINDS:
        raise HTTPException(400, f"kind must be one of {sorted(KINDS)}")
    ext = Path(file.filename or "").suffix.lower()
    if ext not in KINDS[kind]:
        raise HTTPException(400, f"{ext or 'file'} not allowed for {kind}; allowed: {sorted(KINDS[kind])}")
    dest_dir = storage("uploads", datetime.now().strftime("%Y%m"))
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{uuid.uuid4().hex}{ext}"  # never use the client filename as a path
    h, size, limit = hashlib.sha256(), 0, settings.max_upload_mb * 2**20
    with dest.open("wb") as f:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > limit:
                f.close()
                dest.unlink(missing_ok=True)
                raise HTTPException(413, f"File exceeds {settings.max_upload_mb} MB")
            h.update(chunk)
            f.write(chunk)
    width = height = duration = None
    try:
        if ext in IMAGE_EXT:
            from PIL import Image
            with Image.open(dest) as im:
                im.verify()
            with Image.open(dest) as im:
                width, height = im.size
        elif ext in AUDIO_EXT | VIDEO_EXT:
            from ..services.ffmpeg_tools import probe, summarize_probe
            s = summarize_probe(await asyncio.to_thread(probe, dest))
            duration, width, height = s["duration"], s["width"], s["height"]
            if not duration:
                raise ValueError("no duration")
        elif ext == ".pdf":
            with dest.open("rb") as fh:
                if fh.read(5) != b"%PDF-":
                    raise ValueError("not a PDF")
        elif ext in DOC_EXT:
            dest.read_bytes().decode("utf-8")  # text documents must be UTF-8
    except Exception:
        dest.unlink(missing_ok=True)
        raise HTTPException(400, "File content is not a valid image/audio/video of the declared type")
    with SessionLocal() as db:
        a = MediaAsset(kind=kind, filename=(file.filename or dest.name)[:300], path=str(dest),
                       mime=mimetypes.guess_type(dest.name)[0] or "", size_bytes=size, sha256=h.hexdigest(),
                       width=width, height=height, duration=duration, project_id=project_id, brand_id=brand_id)
        db.add(a)
        db.commit()
        audit("media", f"Uploaded {kind}: {a.filename}", project_id=project_id)
        return row(a)


@router.get("/media")
async def list_media(project_id: int | None = None, brand_id: int | None = None, kind: str | None = None):
    with SessionLocal() as db:
        q = select(MediaAsset).order_by(MediaAsset.id.desc())
        if project_id:
            q = q.where(MediaAsset.project_id == project_id)
        if brand_id:
            q = q.where(MediaAsset.brand_id == brand_id)
        if kind:
            q = q.where(MediaAsset.kind == kind)
        return [row(a) for a in db.scalars(q.limit(500))]


@router.patch("/media/{aid}")
async def patch_media(aid: int, payload: dict):
    with SessionLocal() as db:
        a = _get(db, MediaAsset, aid)
        if "project_id" in payload:
            a.project_id = payload["project_id"]
        if "brand_id" in payload:
            a.brand_id = payload["brand_id"]
        if payload.get("kind") in KINDS:
            a.kind = payload["kind"]
        db.commit()
        return row(a)


@router.get("/media/{aid}/file")
async def media_file(aid: int):
    with SessionLocal() as db:
        a = _get(db, MediaAsset, aid)
    p = Path(a.path).resolve()
    if not p.is_relative_to(settings.storage_dir.resolve()) or not p.exists():
        raise HTTPException(404)
    return FileResponse(p, media_type=a.mime or None)


@router.delete("/media/{aid}")
async def delete_media(aid: int):
    with SessionLocal() as db:
        a = _get(db, MediaAsset, aid)
        if db.scalar(select(Scene).where(Scene.asset_id == aid)):
            raise HTTPException(409, "Asset is used by a scene; replace it there first")
        p = Path(a.path).resolve()
        db.delete(a)
        db.commit()
    if p.is_relative_to(storage("uploads").resolve()):
        p.unlink(missing_ok=True)
    return {"deleted": aid}


# ------------------------------------------------------------------ projects -
def project_detail(db, p: Project) -> dict:
    d = row(p)
    d["scenes"] = [row(s) for s in p.scenes]
    d["tasks"] = [row(t) for t in db.scalars(select(Task).where(Task.project_id == p.id).order_by(Task.id))]
    d["assets"] = [row(a) for a in db.scalars(select(MediaAsset).where(MediaAsset.project_id == p.id))]
    d["renders"] = [row(r) for r in db.scalars(select(RenderJob).where(RenderJob.project_id == p.id)
                                                .order_by(RenderJob.id.desc()).limit(5))]
    d["approval"] = (lambda a: row(a) if a else None)(
        db.scalar(select(Approval).where(Approval.project_id == p.id).order_by(Approval.id.desc())))
    d["brand"] = db.get(Brand, p.brand_id).name if p.brand_id else None
    d["has_preview"] = storage("projects", str(p.id), "preview.mp4").exists()
    return d


@router.get("/projects")
async def list_projects():
    with SessionLocal() as db:
        out = []
        for p in db.scalars(select(Project).order_by(Project.id.desc())):
            tasks = list(db.scalars(select(Task).where(Task.project_id == p.id)))
            done = sum(t.status == "completed" for t in tasks)
            out.append({**{k: v for k, v in row(p).items() if k not in ("script", "research", "social", "concept",
                                                                      "qc_report")},
                        "brand": db.get(Brand, p.brand_id).name if p.brand_id else None,
                        "steps_done": done, "steps_total": len(tasks)})
        return out


def create_project_row(body: ProjectIn) -> int:
    with SessionLocal() as db:
        if body.brand_id:
            _get(db, Brand, body.brand_id)
        p = Project(**body.model_dump(exclude={"asset_ids"}))
        db.add(p)
        db.flush()
        for aid in body.asset_ids:
            a = db.get(MediaAsset, aid)
            if a:
                a.project_id = p.id
        db.commit()
        audit("project", f"Project created: {p.name}", project_id=p.id)
        return p.id


@router.post("/projects")
async def create_project(body: ProjectIn, start: bool = True):
    if body.provider != "local":
        raise HTTPException(400, f"Provider '{body.provider}' is Not Configured. Only the local FFmpeg engine is "
                                 "available until a cloud provider is configured.")
    if body.budget_usd > 0 and not settings.allow_paid_apis:
        raise HTTPException(400, "Paid APIs are disabled (ALLOW_PAID_APIS=false); budget must be 0")
    pid = create_project_row(body)
    if start:
        eng.start_pipeline(pid)
    with SessionLocal() as db:
        return project_detail(db, db.get(Project, pid))


@router.get("/projects/{pid}")
async def get_project(pid: int):
    with SessionLocal() as db:
        return project_detail(db, _get(db, Project, pid))


@router.patch("/projects/{pid}")
async def patch_project(pid: int, payload: dict):
    allowed = {"name", "call_to_action", "captions", "logo", "music", "voice_type", "visual_style", "language"}
    with SessionLocal() as db:
        p = _get(db, Project, pid)
        for k, v in payload.items():
            if k in allowed:
                setattr(p, k, v)
        db.commit()
        return project_detail(db, p)


@router.post("/projects/{pid}/{action}")
async def project_action(pid: int, action: str):
    with SessionLocal() as db:
        p = _get(db, Project, pid)
        if action == "start":
            if db.scalar(select(Task).where(Task.project_id == pid, Task.status.in_(["queued", "running"]))):
                raise HTTPException(409, "Workflow already running")
            db.close()
            eng.start_pipeline(pid)
        elif action in ("pause", "resume", "cancel"):
            p.status = {"pause": "paused", "resume": "in_production", "cancel": "cancelled"}[action]
            if action == "cancel":
                for t in db.scalars(select(Task).where(Task.project_id == pid, Task.status == "queued")):
                    t.status = "cancelled"
            db.commit()
            eng.project_event(p)
            audit("project", f"Project {action}d", project_id=pid)
        elif action == "render":
            if db.scalar(select(Task).where(Task.project_id == pid, Task.status.in_(["queued", "running"]))):
                raise HTTPException(409, "Workflow already running")
            db.close()
            eng.start_pipeline(pid, ["voice_artist", "sound_designer", "video_editor", "qc"])
        elif action == "preview":
            db.close()
            try:
                return await eng.render_project(pid, preview=True)
            except eng.TaskFailed as e:
                raise HTTPException(500, f"[{e.code}] {e}")
            finally:
                eng.set_agent("video_editor", "idle", task="", progress=0)
        else:
            raise HTTPException(400, "unknown action")
    with SessionLocal() as db:
        return project_detail(db, db.get(Project, pid))


@router.delete("/projects/{pid}")
async def delete_project(pid: int):
    with SessionLocal() as db:
        p = _get(db, Project, pid)
        if db.scalar(select(Task).where(Task.project_id == pid, Task.status == "running")):
            raise HTTPException(409, "Cancel the running workflow first")
        for a in db.scalars(select(MediaAsset).where(MediaAsset.project_id == pid)):
            a.project_id = None  # keep original uploads
        for t in db.scalars(select(Task).where(Task.project_id == pid)):
            db.delete(t)
        db.delete(p)
        db.commit()
    work = storage("projects", str(pid))
    if work.exists():
        shutil.rmtree(work, ignore_errors=True)
    return {"deleted": pid}


@router.get("/projects/{pid}/video")
async def project_video(pid: int, preview: bool = False, download: bool = False):
    with SessionLocal() as db:
        p = _get(db, Project, pid)
    path = storage("projects", str(pid), "preview.mp4") if preview else Path(p.output_path or "")
    if not path or not path.exists():
        raise HTTPException(404, "No rendered video yet")
    return FileResponse(path, media_type="video/mp4", filename=path.name if download else None)


@router.get("/projects/{pid}/thumbnail")
async def project_thumb(pid: int):
    with SessionLocal() as db:
        p = _get(db, Project, pid)
    t = Path(p.output_path).with_suffix(".jpg") if p.output_path else None
    if not t or not t.exists():
        raise HTTPException(404)
    return FileResponse(t, media_type="image/jpeg")


# ------------------------------------------------------------------ scenes ---
@router.put("/projects/{pid}/scenes/{sid}")
async def update_scene(pid: int, sid: int, body: SceneIn):
    with SessionLocal() as db:
        s = _get(db, Scene, sid)
        if s.project_id != pid:
            raise HTTPException(404)
        data = body.model_dump(exclude_none=True)
        if s.locked and data.keys() - {"locked"}:
            raise HTTPException(409, "Scene is locked; unlock it to edit")
        if data.get("camera") and data["camera"] not in CAMERAS:
            raise HTTPException(400, f"camera must be one of {CAMERAS}")
        if data.get("transition") and data["transition"] not in TRANSITIONS:
            raise HTTPException(400, f"transition must be one of {list(TRANSITIONS)}")
        if data.pop("clear_asset", False):
            s.asset_id = None
        for k, v in data.items():
            setattr(s, k, v)
        s.status = "edited" if not s.locked else s.status
        db.commit()
        return row(s)


def _renumber(db, pid: int, ordered: list[Scene]) -> None:
    for i, s in enumerate(ordered):
        s.order = i


@router.post("/projects/{pid}/scenes/{sid}/duplicate")
async def dup_scene(pid: int, sid: int):
    with SessionLocal() as db:
        p = _get(db, Project, pid)
        s = _get(db, Scene, sid)
        n = Scene(**{k: v for k, v in row(s).items() if k not in ("id", "locked", "clip_path", "clip_hash")})
        scenes = list(p.scenes)
        scenes.insert(scenes.index(s) + 1, n)
        db.add(n)
        _renumber(db, pid, scenes)
        db.commit()
        return project_detail(db, p)


@router.delete("/projects/{pid}/scenes/{sid}")
async def del_scene(pid: int, sid: int):
    with SessionLocal() as db:
        p = _get(db, Project, pid)
        s = _get(db, Scene, sid)
        if s.locked:
            raise HTTPException(409, "Scene is locked")
        db.delete(s)
        db.flush()
        db.refresh(p)
        _renumber(db, pid, list(p.scenes))
        db.commit()
        return project_detail(db, p)


@router.post("/projects/{pid}/scenes/reorder")
async def reorder(pid: int, payload: dict):
    ids = [int(x) for x in payload.get("scene_ids", [])]
    with SessionLocal() as db:
        p = _get(db, Project, pid)
        by = {s.id: s for s in p.scenes}
        if set(ids) != set(by):
            raise HTTPException(400, "scene_ids must contain every scene exactly once")
        _renumber(db, pid, [by[i] for i in ids])
        db.commit()
        db.refresh(p)
        return project_detail(db, p)


@router.post("/projects/{pid}/scenes/{sid}/regenerate")
async def regen_scene(pid: int, sid: int, payload: dict | None = None):
    """Rewrite one scene's headline/voice-over with Qwen; other scenes and their rendered clips are kept."""
    note = str((payload or {}).get("instruction", ""))[:500]
    with SessionLocal() as db:
        p = _get(db, Project, pid)
        s = _get(db, Scene, sid)
        if s.locked:
            raise HTTPException(409, "Scene is locked")
        ctx = "\n".join(f"{x.order + 1}. {x.headline} | {x.voiceover}" for x in p.scenes)
        order = s.order
    eng.set_agent("storyboard", "writing", task=f"Regenerating scene {order + 1}", project_id=pid)
    try:
        r = await chat_json("storyboard", "You rewrite one scene of a video ad. Return JSON only.",
                            f"{eng._lang_rule(p)}\nAll scenes:\n{ctx}\nRewrite scene {order + 1}. {note}\n"
                            "Return JSON: headline (max 5 words), voiceover (max 14 words), description.",
                            schema=eng._obj({"headline": eng.S, "voiceover": eng.S, "description": eng.S}),
                            project_id=pid, on_wait=lambda st: eng.set_agent("storyboard", st, project_id=pid))
    except LLMError as e:
        eng.set_agent("storyboard", "failed", project_id=pid)
        raise HTTPException(503, f"[{e.code}] {e}")
    with SessionLocal() as db:
        s = db.get(Scene, sid)
        s.headline = str(r.get("headline", s.headline))[:200]
        s.voiceover = str(r.get("voiceover", s.voiceover))[:600]
        s.description = str(r.get("description", s.description))[:1000]
        s.status = "regenerated"
        db.commit()
    eng.set_agent("storyboard", "idle", task="", progress=0)
    audit("scene", f"Scene {order + 1} regenerated", agent="storyboard", project_id=pid)
    with SessionLocal() as db:
        return project_detail(db, db.get(Project, pid))


# ------------------------------------------------------------------ tasks ----
@router.get("/tasks")
async def tasks(status: str | None = None, limit: int = 100):
    with SessionLocal() as db:
        q = select(Task).order_by(Task.id.desc()).limit(min(limit, 500))
        if status:
            q = q.where(Task.status == status)
        return [row(t) for t in db.scalars(q)]


@router.post("/tasks/{tid}/retry")
async def retry(tid: int):
    with SessionLocal() as db:
        t = _get(db, Task, tid)
        if t.status not in ("failed", "cancelled"):
            raise HTTPException(409, "Only failed/cancelled tasks can be retried")
        t.status, t.retry_count, t.error, t.error_code = "queued", 0, "", ""
        for d in db.scalars(select(Task).where(Task.project_id == t.project_id, Task.status == "cancelled")):
            d.status = "queued"
        p = db.get(Project, t.project_id)
        p.status, p.error = "in_production", ""
        if t.execution_id:
            from ..database.models import WorkflowExecution as _WE
            ex = db.get(_WE, t.execution_id)
            if ex:
                ex.status, ex.finished_at = "running", None
        db.commit()
        eng.project_event(p)
    audit("task", f"Task {tid} ({t.step}) retried manually", project_id=t.project_id)
    return {"retried": tid}


# ------------------------------------------------------------------ approvals
@router.get("/approvals")
async def approvals():
    with SessionLocal() as db:
        out = []
        for a in db.scalars(select(Approval).order_by(Approval.id.desc()).limit(100)):
            p = db.get(Project, a.project_id)
            out.append({**row(a), "project_name": p.name if p else "?", "output_path": p.output_path if p else ""})
        return out


@router.post("/approvals/{aid}/{decision}")
async def decide(aid: int, decision: str, payload: dict | None = None):
    if decision not in ("approve", "reject"):
        raise HTTPException(400)
    with SessionLocal() as db:
        a = _get(db, Approval, aid)
        a.status = "approved" if decision == "approve" else "rejected"
        a.note = str((payload or {}).get("note", ""))[:1000]
        a.decided_at = utcnow()
        p = db.get(Project, a.project_id)
        p.status = "approved" if decision == "approve" else "changes_requested"
        db.commit()
        eng.project_event(p)
    eng.set_agent("social_media", "idle", task="")
    audit("approval", f"Final video {a.status}", project_id=a.project_id)
    return {"id": aid, "status": a.status}


# ------------------------------------------------------------------ chat -----
CHAT_SCHEMA = eng._obj({
    "reply": eng.S,
    "action": {"type": "string", "enum": ["create_project", "regenerate_scene", "render", "none"]},
    "project_name": eng.S, "duration": {"type": "integer"},
    "aspect_ratio": {"type": "string", "enum": ["9:16", "1:1", "4:5", "16:9"]},
    "language": {"type": "string", "enum": ["si", "en"]}, "product": eng.S, "instructions": eng.S,
    "call_to_action": eng.S, "visual_style": eng.S, "scene_number": {"type": "integer"}},
    ["reply", "action"])


@router.get("/chat")
async def chat_history():
    with SessionLocal() as db:
        msgs = list(db.scalars(select(ChatMessage).order_by(ChatMessage.id.desc()).limit(100)))
        return [row(m) for m in reversed(msgs)]


@router.post("/chat")
async def chat(body: ChatIn):
    with SessionLocal() as db:
        db.add(ChatMessage(role="user", content=body.message, project_id=body.project_id))
        db.commit()
        recent = list(db.scalars(select(ChatMessage).order_by(ChatMessage.id.desc()).limit(7)))[1:]
        brand = db.get(Brand, body.brand_id) if body.brand_id else None
        brands = [b.name for b in db.scalars(select(Brand))]
    history = "\n".join(f"{m.role}: {m.content[:240]}" for m in reversed(recent))  # bounded context
    eng.set_agent("director", "thinking", task="Chat request")
    try:
        r = await chat_json(
            "director", "You are the AI Director of BISHWA AI STUDIO, a video ad agency. Convert the user's request "
            "into one action. Use create_project for requests to make an ad/video; regenerate_scene to rewrite a "
            "scene of the current project; render to re-render the current project; none to just answer. "
            "Return JSON only.",
            f"Known brands: {', '.join(brands)}\nSelected brand: {brand.name if brand else 'none'}\n"
            f"Current project id: {body.project_id or 'none'}\nRecent conversation:\n{history}\n\n"
            f"User: {body.message}\n\nReturn JSON: reply (short, same language as user), action, and for "
            "create_project: project_name, duration (seconds), aspect_ratio, language (si or en), product, "
            "instructions, call_to_action, visual_style; for regenerate_scene: scene_number.",
            schema=CHAT_SCHEMA, on_wait=lambda s: eng.set_agent("director", s))
    except LLMError as e:
        eng.set_agent("director", "failed", task=str(e)[:100])
        raise HTTPException(503, f"[{e.code}] {e}")
    finally:
        pass
    eng.set_agent("director", "idle", task="")
    action, result = r.get("action", "none"), {}
    try:
        if action == "create_project":
            dur = int(r.get("duration") or 15)
            dur = min([5, 10, 15, 30, 60, 90], key=lambda x: abs(x - dur))
            pin = ProjectIn(name=(r.get("project_name") or body.message[:60])[:200], brand_id=body.brand_id,
                            duration=dur, aspect_ratio=r.get("aspect_ratio") if r.get("aspect_ratio") in
                            ("9:16", "1:1", "4:5", "16:9") else "9:16",
                            language=r.get("language") if r.get("language") in ("si", "en") else "si",
                            product=r.get("product", "")[:300], instructions=body.message,
                            call_to_action=r.get("call_to_action", "")[:300],
                            visual_style=r.get("visual_style", "")[:200], asset_ids=body.asset_ids)
            pid = create_project_row(pin)
            eng.start_pipeline(pid)
            result = {"project_id": pid}
        elif action == "regenerate_scene" and body.project_id and r.get("scene_number"):
            with SessionLocal() as db:
                p = db.get(Project, body.project_id)
                idx = int(r["scene_number"]) - 1
                sc = p.scenes[idx] if p and 0 <= idx < len(p.scenes) else None
            if sc:
                await regen_scene(body.project_id, sc.id, {"instruction": body.message})
                result = {"project_id": body.project_id, "scene_id": sc.id}
        elif action == "render" and body.project_id:
            await project_action(body.project_id, "render")
            result = {"project_id": body.project_id}
    except HTTPException as e:
        result = {"error": e.detail}
    with SessionLocal() as db:
        m = ChatMessage(role="assistant", content=r.get("reply", "OK"), action={"action": action, **result},
                        project_id=result.get("project_id"))
        db.add(m)
        db.commit()
        return row(m)


# ------------------------------------------------------------------ logs/costs
@router.get("/logs")
async def logs(limit: int = 200, kind: str | None = None, project_id: int | None = None):
    with SessionLocal() as db:
        q = select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 1000))
        if kind:
            q = q.where(AuditLog.kind == kind)
        if project_id:
            q = q.where(AuditLog.project_id == project_id)
        return [row(l) for l in db.scalars(q)]


@router.get("/costs")
async def costs():
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        def total(since):
            return db.scalar(select(func.coalesce(func.sum(func.coalesce(ApiUsage.actual_cost_usd,
                                                                         ApiUsage.estimated_cost_usd)), 0))
                             .where(ApiUsage.created_at >= since)) or 0
        by = db.execute(select(ApiUsage.category, func.count(), func.sum(ApiUsage.estimated_cost_usd))
                        .group_by(ApiUsage.category)).all()
        local = db.execute(select(func.count(), func.sum(LlmCall.prompt_tokens), func.sum(LlmCall.output_tokens))
                           .where(~LlmCall.model.like("claude:%"))).one()
        daily, monthly = total(now - timedelta(days=1)), total(now - timedelta(days=30))
    return {"allow_paid_apis": settings.allow_paid_apis, "daily_usd": daily, "monthly_usd": monthly,
            "daily_lkr": round(daily * settings.usd_to_lkr, 2), "monthly_lkr": round(monthly * settings.usd_to_lkr, 2),
            "usd_to_lkr": settings.usd_to_lkr,
            "budgets": {"daily": settings.daily_api_budget_usd, "monthly": settings.monthly_api_budget_usd},
            "by_category": [{"category": c, "calls": n, "usd": s or 0} for c, n, s in by],
            "local_llm": {"calls": local[0], "prompt_tokens": local[1] or 0, "output_tokens": local[2] or 0,
                          "note": "No API charges; electricity and hardware costs still apply."}}


# ------------------------------------------------------------------ calendar -
@router.get("/schedule")
async def schedule():
    with SessionLocal() as db:
        return [row(s) for s in db.scalars(select(ScheduledJob).order_by(ScheduledJob.run_at))]


@router.post("/schedule")
async def add_schedule(body: ScheduleIn):
    if body.recurrence not in ("none", "daily", "weekly", "monthly"):
        raise HTTPException(400, "bad recurrence")
    tpl = body.project_template or {}
    ProjectIn(**{"name": body.title, **tpl})  # validate now, not at run time
    with SessionLocal() as db:
        run_at = body.run_at if body.run_at.tzinfo else body.run_at.replace(tzinfo=timezone.utc)
        s = ScheduledJob(title=body.title, brand_id=body.brand_id, run_at=run_at, recurrence=body.recurrence,
                         project_template=tpl)
        db.add(s)
        db.commit()
        return row(s)


@router.delete("/schedule/{sid}")
async def cancel_schedule(sid: int):
    with SessionLocal() as db:
        s = _get(db, ScheduledJob, sid)
        s.status = "cancelled"
        db.commit()
        return row(s)


@router.post("/schedule/{sid}/run")
async def run_schedule(sid: int):
    from ..orchestration.scheduler import run_job
    return {"project_id": run_job(sid)}


@router.get("/meta")
async def meta():
    return {"cameras": CAMERAS, "transitions": list(TRANSITIONS), "pipeline": PIPELINE,
            "durations": [5, 10, 15, 30, 60, 90], "aspect_ratios": ["9:16", "1:1", "4:5", "16:9"],
            "resolutions": [720, 1080, 1440]}


# ------------------------------------------------------------------ workflows
from ..database.models import Workflow, WorkflowExecution  # noqa: E402
from ..orchestration import workflows as wfl  # noqa: E402


def _wf_row(w: Workflow) -> dict:
    d = row(w)
    v = wfl.validate(w.definition or {})
    d["node_count"] = len((w.definition or {}).get("nodes", []))
    d["valid"] = v["ok"]
    return d


@router.get("/workflows")
async def list_workflows():
    """Latest version of each named workflow (templates included)."""
    with SessionLocal() as db:
        latest: dict[str, Workflow] = {}
        for w in db.scalars(select(Workflow).order_by(Workflow.name, Workflow.version)):
            latest[w.name] = w
        return [_wf_row(w) for w in sorted(latest.values(), key=lambda w: (not w.is_template, w.name))]


@router.get("/workflows/{wid}")
async def get_workflow(wid: int):
    with SessionLocal() as db:
        w = _get(db, Workflow, wid)
        versions = [{"id": x.id, "version": x.version, "created_at": x.created_at}
                    for x in db.scalars(select(Workflow).where(Workflow.name == w.name).order_by(Workflow.version.desc()))]
        execs = []
        for ex in db.scalars(select(WorkflowExecution).where(WorkflowExecution.workflow_id.in_([v["id"] for v in versions]))
                             .order_by(WorkflowExecution.id.desc()).limit(20)):
            p = db.get(Project, ex.project_id)
            execs.append({**row(ex), "project_name": p.name if p else "?"})
        return {**_wf_row(w), "versions": versions, "executions": execs, "validation": wfl.validate(w.definition)}


@router.post("/workflows/validate")
async def validate_workflow(payload: dict):
    return wfl.validate(payload.get("definition") or {})


@router.post("/workflows")
async def save_workflow(payload: dict):
    """Save a workflow. Saving an existing name creates a new version (old versions are kept)."""
    name = str(payload.get("name", "")).strip()[:200]
    defn = payload.get("definition") or {}
    if not name:
        raise HTTPException(400, "Workflow name is required")
    v = wfl.validate(defn)
    if not v["ok"]:
        raise HTTPException(400, "Invalid workflow: " + "; ".join(v["errors"][:5]))
    with SessionLocal() as db:
        prev = db.scalar(select(Workflow).where(Workflow.name == name).order_by(Workflow.version.desc()))
        if prev and prev.is_template:
            raise HTTPException(400, "Templates are read-only; save under a new name")
        w = Workflow(name=name, version=(prev.version + 1) if prev else 1, definition=defn, is_template=False)
        db.add(w)
        db.commit()
        audit("workflow", f"Workflow '{name}' saved as v{w.version}")
        return _wf_row(w)


@router.delete("/workflows/{wid}")
async def delete_workflow(wid: int):
    with SessionLocal() as db:
        w = _get(db, Workflow, wid)
        if w.is_template:
            raise HTTPException(400, "Templates cannot be deleted")
        ids = [x.id for x in db.scalars(select(Workflow).where(Workflow.name == w.name))]
        if db.scalar(select(WorkflowExecution).where(WorkflowExecution.workflow_id.in_(ids))):
            raise HTTPException(409, "Workflow has execution history; it is kept for the record")
        for x in db.scalars(select(Workflow).where(Workflow.name == w.name)):
            db.delete(x)
        db.commit()
        return {"deleted": w.name}


@router.post("/projects/{pid}/run-workflow/{wid}")
async def run_workflow(pid: int, wid: int):
    with SessionLocal() as db:
        _get(db, Project, pid)
        w = _get(db, Workflow, wid)
        defn = w.definition
    v = wfl.validate(defn)
    if not v["ok"]:
        raise HTTPException(400, "Invalid workflow: " + "; ".join(v["errors"][:5]))
    try:
        ex_id = eng.start_graph(pid, v["steps"], v["deps"], workflow_id=wid)
    except eng.TaskFailed as e:
        raise HTTPException(409, str(e))
    return {"execution_id": ex_id, "steps": v["steps"], "deps": v["deps"], "warnings": v["warnings"]}
