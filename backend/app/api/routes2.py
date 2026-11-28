"""Bishwa AI Studio additions: workspaces, Claude (settings, key, chat), updates (git), tools status."""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from ..config import ROOT_DIR, settings
from ..database.models import (Agent, Brand, Conversation, ConversationMessage, MediaAsset, Project, SessionLocal,
                               Task, Workspace, utcnow)
from ..providers import claude as cl
from ..services import gitops
from ..services.events import audit, bus
from ..services.secrets import set_secret

router = APIRouter(prefix="/api")


def row(o) -> dict:
    return {c.name: getattr(o, c.name) for c in o.__table__.columns}


# ------------------------------------------------------------------ workspaces
class WorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    kind: str = "own"
    tagline: str = ""
    description: str = ""
    services: list[str] = []
    color: str = "#F5B700"
    font: str = ""
    folder_path: str = ""
    website: str = ""
    order: int = 0


@router.get("/workspaces")
async def workspaces():
    with SessionLocal() as db:
        out = []
        for w in db.scalars(select(Workspace).order_by(Workspace.kind, Workspace.order, Workspace.name)):
            d = row(w)
            brand_ids = [b.id for b in db.scalars(select(Brand).where(Brand.workspace_id == w.id))]
            d["brand_count"] = len(brand_ids)
            d["project_count"] = db.scalar(select(func.count()).select_from(Project)
                                           .where(Project.brand_id.in_(brand_ids or [-1]))) or 0
            d["has_logo"] = bool(w.logo_path and Path(w.logo_path).exists())
            d["folder_online"] = bool(w.folder_path) and Path(w.folder_path).exists()
            out.append(d)
        return out


@router.get("/workspaces/{wid}")
async def workspace(wid: int):
    with SessionLocal() as db:
        w = db.get(Workspace, wid)
        if not w:
            raise HTTPException(404)
        brands = list(db.scalars(select(Brand).where(Brand.workspace_id == wid).order_by(Brand.name)))
        ids = [b.id for b in brands]
        projects = [{"id": p.id, "name": p.name, "status": p.status, "brand_id": p.brand_id, "created_at": p.created_at}
                    for p in db.scalars(select(Project).where(Project.brand_id.in_(ids or [-1]))
                                        .order_by(Project.id.desc()).limit(50))]
        return {**row(w), "brands": [{**row(b), "folder_online": bool(b.folder_path) and Path(b.folder_path).exists()}
                                     for b in brands], "projects": projects,
                "has_logo": bool(w.logo_path and Path(w.logo_path).exists()),
                "folder_online": bool(w.folder_path) and Path(w.folder_path).exists()}


@router.get("/workspaces/{wid}/logo")
async def workspace_logo(wid: int):
    with SessionLocal() as db:
        w = db.get(Workspace, wid)
    if not w or not w.logo_path or not Path(w.logo_path).exists():
        raise HTTPException(404)
    p = Path(w.logo_path).resolve()
    if not p.is_relative_to(settings.storage_dir.resolve()):
        raise HTTPException(404)
    return FileResponse(p)


@router.post("/workspaces")
async def create_workspace(body: WorkspaceIn):
    if body.kind not in ("own", "work"):
        raise HTTPException(400, "kind must be own or work")
    with SessionLocal() as db:
        if db.scalar(select(Workspace).where(Workspace.name == body.name)):
            raise HTTPException(409, "A workspace with that name exists")
        w = Workspace(**body.model_dump())
        db.add(w)
        db.commit()
        audit("workspace", f"Workspace created: {w.name}")
        return row(w)


@router.put("/workspaces/{wid}")
async def update_workspace(wid: int, body: WorkspaceIn):
    with SessionLocal() as db:
        w = db.get(Workspace, wid)
        if not w:
            raise HTTPException(404)
        for k, v in body.model_dump().items():
            setattr(w, k, v)
        db.commit()
        return row(w)


@router.delete("/workspaces/{wid}")
async def delete_workspace(wid: int):
    """Deletes the workspace only; its brands and projects are kept (moved to 'Unassigned')."""
    with SessionLocal() as db:
        w = db.get(Workspace, wid)
        if not w:
            raise HTTPException(404)
        for b in db.scalars(select(Brand).where(Brand.workspace_id == wid)):
            b.workspace_id = None
        name = w.name
        db.delete(w)
        db.commit()
    audit("workspace", f"Workspace deleted: {name} (brands kept, now unassigned)")
    return {"deleted": wid}


@router.patch("/brands/{bid}/workspace")
async def move_brand(bid: int, payload: dict):
    with SessionLocal() as db:
        b = db.get(Brand, bid)
        if not b:
            raise HTTPException(404)
        wid = payload.get("workspace_id")
        if wid is not None and not db.get(Workspace, int(wid)):
            raise HTTPException(404, "workspace not found")
        b.workspace_id = int(wid) if wid is not None else None
        if "folder_path" in payload:
            b.folder_path = str(payload["folder_path"])[:500]
        db.commit()
        return row(b)


@router.delete("/brands/{bid}")
async def delete_brand(bid: int):
    """Deletes the brand profile and its knowledge docs. Projects stay (unlinked); media files stay on disk."""
    from ..database.models import KnowledgeDoc
    from ..services import knowledge
    with SessionLocal() as db:
        b = db.get(Brand, bid)
        if not b:
            raise HTTPException(404)
        for p in db.scalars(select(Project).where(Project.brand_id == bid)):
            p.brand_id = None
        for a in db.scalars(select(MediaAsset).where(MediaAsset.brand_id == bid)):
            a.brand_id = None
        for d in db.scalars(select(KnowledgeDoc).where(KnowledgeDoc.brand_id == bid)):
            knowledge.unindex_doc(d.id)
            db.delete(d)
        name = b.name
        db.delete(b)
        db.commit()
    audit("brand", f"Brand deleted: {name}")
    return {"deleted": bid}


@router.delete("/agents/{code}")
async def delete_agent(code: str):
    with SessionLocal() as db:
        a = db.scalar(select(Agent).where(Agent.code == code))
        if not a:
            raise HTTPException(404)
        if db.scalar(select(Task).where(Task.receiver_agent == code, Task.status.in_(["queued", "running"]))):
            raise HTTPException(409, f"{a.name} has work in progress; wait or cancel it first")
        if a.builtin:
            raise HTTPException(400, f"{a.name} is part of the built-in video pipeline. Archive (hide) them instead; "
                                     "they can be restored any time.")
        db.delete(a)
        db.commit()
    bus.publish("agents_changed", {})
    audit("agent", f"Employee deleted: {code}")
    return {"deleted": code}


# ------------------------------------------------------------------ Claude settings
class KeyIn(BaseModel):
    key: str = Field(min_length=0, max_length=300)


@router.get("/claude/settings")
async def claude_settings():
    return {**cl.get_settings(), "key": cl.key_status(), "models": cl.MODELS, "pricing": cl.PRICING,
            "month_spend_usd": round(cl.month_spend(), 4), "usd_to_lkr": settings.usd_to_lkr}


@router.put("/claude/settings")
async def put_claude_settings(payload: dict):
    try:
        s = cl.update_settings(payload)
    except ValueError as e:
        raise HTTPException(400, str(e))
    audit("settings", f"Claude settings changed: {payload}")
    return {**s, "key": cl.key_status()}


@router.post("/claude/key")
async def save_key(body: KeyIn):
    key = body.key.strip()
    if key:
        test = await cl.test_key(key)
        if not test["ok"]:
            raise HTTPException(400, test["message"])
    set_secret(cl.KEY_NAME, key or None)
    audit("settings", "Claude API key saved (encrypted)" if key else "Claude API key removed")
    return {"key": cl.key_status(), "test": (await cl.test_key()) if key else {"ok": False, "message": "removed"}}


@router.post("/claude/test")
async def test_claude():
    return await cl.test_key()


# ------------------------------------------------------------------ Claude chat
class ChatMsgIn(BaseModel):
    text: str = Field(min_length=1, max_length=100_000)
    attachments: list[int] = []
    model: str | None = None
    effort: str | None = None
    web_search: bool | None = None


@router.get("/claude/conversations")
async def conversations(q: str = ""):
    with SessionLocal() as db:
        query = select(Conversation).order_by(Conversation.pinned.desc(), Conversation.updated_at.desc()).limit(300)
        if q:
            query = query.where(Conversation.title.ilike(f"%{q}%"))
        return [row(c) for c in db.scalars(query)]


@router.post("/claude/conversations")
async def new_conversation(payload: dict | None = None):
    payload = payload or {}
    with SessionLocal() as db:
        c = Conversation(title=str(payload.get("title") or "New chat")[:300],
                         workspace_id=payload.get("workspace_id"), project_id=payload.get("project_id"),
                         system_prompt=str(payload.get("system_prompt") or "")[:20000])
        db.add(c)
        db.commit()
        return row(c)


@router.get("/claude/conversations/{cid}")
async def get_conversation(cid: int):
    with SessionLocal() as db:
        c = db.get(Conversation, cid)
        if not c:
            raise HTTPException(404)
        msgs = [{k: v for k, v in row(m).items() if k != "content"}
                for m in db.scalars(select(ConversationMessage).where(ConversationMessage.conversation_id == cid)
                                    .order_by(ConversationMessage.id))]
        return {**row(c), "messages": msgs}


@router.patch("/claude/conversations/{cid}")
async def patch_conversation(cid: int, payload: dict):
    with SessionLocal() as db:
        c = db.get(Conversation, cid)
        if not c:
            raise HTTPException(404)
        for k in ("title", "pinned", "system_prompt", "workspace_id"):
            if k in payload:
                setattr(c, k, payload[k])
        db.commit()
        return row(c)


@router.delete("/claude/conversations/{cid}")
async def delete_conversation(cid: int):
    with SessionLocal() as db:
        c = db.get(Conversation, cid)
        if not c:
            raise HTTPException(404)
        db.delete(c)
        db.commit()
    return {"deleted": cid}


def _history(db, cid: int) -> list[dict]:
    out = []
    for m in db.scalars(select(ConversationMessage).where(ConversationMessage.conversation_id == cid)
                        .order_by(ConversationMessage.id)):
        if m.role == "user":
            out.append({"role": "user", "content": cl._attachment_blocks(m.attachments) +
                        [{"type": "text", "text": m.text}]})
        elif m.content:
            out.append({"role": "assistant", "content": m.content})
    return out


@router.post("/claude/conversations/{cid}/messages")
async def send_message(cid: int, body: ChatMsgIn):
    with SessionLocal() as db:
        c = db.get(Conversation, cid)
        if not c:
            raise HTTPException(404)
        extra = c.system_prompt
        if c.workspace_id:
            w = db.get(Workspace, c.workspace_id)
            if w:
                rel = "the user's own company" if w.kind == "own" else "the user's employer"
                extra = (extra + f"\n\nCurrent company context: {w.name} ({rel}). {w.tagline}").strip()
        db.add(ConversationMessage(conversation_id=cid, role="user", text=body.text, attachments=body.attachments))
        if c.title == "New chat":
            c.title = body.text.strip().splitlines()[0][:70] or "New chat"
        db.commit()
        history = _history(db, cid)

    async def gen():
        text, thinking = [], []
        try:
            async for ev in cl.chat_stream(history, system_extra=extra, model=body.model, effort=body.effort,
                                           web_search=body.web_search):
                if ev["type"] == "text":
                    text.append(ev["text"])
                elif ev["type"] == "thinking":
                    thinking.append(ev["text"])
                if ev["type"] == "done":
                    with SessionLocal() as db:
                        m = ConversationMessage(conversation_id=cid, role="assistant", text="".join(text),
                                                thinking="".join(thinking), content=ev["content"], model=ev["model"],
                                                usage=ev["usage"], cost_usd=ev["cost_usd"],
                                                stop_reason=ev["stop_reason"] or "")
                        db.add(m)
                        conv = db.get(Conversation, cid)
                        conv.total_cost_usd = (conv.total_cost_usd or 0) + ev["cost_usd"]
                        conv.model = ev["model"]
                        conv.updated_at = utcnow()
                        db.commit()
                        ev = {"type": "done", "message_id": m.id, "usage": ev["usage"], "cost_usd": ev["cost_usd"],
                              "model": ev["model"], "stop_reason": ev["stop_reason"]}
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
        except asyncio.CancelledError:  # user pressed Stop / closed the stream
            if text:
                with SessionLocal() as db:
                    db.add(ConversationMessage(conversation_id=cid, role="assistant", text="".join(text) + "\n\n_(stopped)_",
                                               content=[{"type": "text", "text": "".join(text)}], stop_reason="stopped"))
                    db.commit()
            raise

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


# ------------------------------------------------------------------ updates (git)
@router.get("/updates/status")
async def update_status(fetch: bool = False):
    try:
        return await asyncio.to_thread(gitops.status, fetch)
    except gitops.GitError as e:
        raise HTTPException(500, str(e))


@router.post("/updates/pull")
async def update_pull():
    try:
        r = await asyncio.to_thread(gitops.pull)
    except gitops.GitError as e:
        raise HTTPException(409, str(e))
    if r["needs_backend_deps"]:
        py = Path(os.sys.executable)
        await asyncio.to_thread(subprocess.run, [shutil.which("uv") or "uv", "pip", "install", "--python", str(py),
                                                 "-r", str(ROOT_DIR / "backend" / "requirements.txt")],
                                capture_output=True)
    if r["needs_frontend_build"]:
        npm = shutil.which("npm.cmd") or shutil.which("npm")
        if npm:
            b = await asyncio.to_thread(subprocess.run, [npm, "run", "build"], cwd=str(ROOT_DIR / "frontend"),
                                        capture_output=True, text=True)
            r["frontend_build"] = "ok" if b.returncode == 0 else b.stdout[-800:] + b.stderr[-800:]
    audit("update", f"Pulled update: {len(r['files'])} file(s) changed")
    return r


@router.post("/updates/publish")
async def update_publish(payload: dict):
    try:
        r = await asyncio.to_thread(gitops.publish, str(payload.get("message", "")))
    except gitops.GitError as e:
        raise HTTPException(409, str(e))
    audit("update", f"Published to GitHub: {len(r['files'])} file(s), branch {r['branch']}")
    return r


# ------------------------------------------------------------------ tools on this PC
@router.get("/tools")
async def tools():
    def exists(p):
        return bool(p) and Path(p).exists()
    cands = {
        "vidzcut": [r"D:\Vidzcutpro\target\release\vidzcut.exe",
                    os.path.expandvars(r"%LOCALAPPDATA%\vidzcut\vidzcut.exe")],
        "blender": [r"D:\B Software LK\blender.exe"],
        "after_effects": [r"C:\Program Files\Adobe\Adobe After Effects 2023\Support Files\AfterFX.exe"],
        "audition": [r"C:\Program Files\Adobe\Adobe Audition 2023\Adobe Audition.exe"],
        "premiere": [r"C:\Program Files\Adobe\Adobe Premiere Pro 2025\Adobe Premiere Pro.exe"],
        "capcut": [os.path.expandvars(r"%LOCALAPPDATA%\CapCut\Apps\CapCut.exe")],
    }
    out = {k: next((p for p in v if exists(p)), None) for k, v in cands.items()}
    out["external_drive_F"] = Path("F:/").exists()
    return out


# ------------------------------------------------------------------ app control (desktop shell)
@router.post("/system/restart")
async def system_restart():
    """Stop this backend process so the desktop app can start a fresh one (used after updates)."""
    audit("system", "Restart requested")
    loop = asyncio.get_running_loop()
    loop.call_later(0.5, os._exit, 0)
    return {"restarting": True}
