"""Brand memory retrieval with SQLite FTS5 (keyword search, no embedding model kept in memory)."""
from __future__ import annotations

import re

from sqlalchemy import select, text

from ..orchestration.workflows import default_definition, script_only_definition  # noqa: E402

from ..agents.definitions import DEFAULT_AGENTS
from ..database.models import Agent, Brand, KnowledgeDoc, Organization, SessionLocal, User, engine


def index_doc(doc: KnowledgeDoc) -> None:
    with engine.begin() as c:
        c.execute(text("DELETE FROM knowledge_fts WHERE doc_id = :d"), {"d": doc.id})
        c.execute(text("INSERT INTO knowledge_fts(title, content, brand_id, doc_id) VALUES (:t,:c,:b,:d)"),
                  {"t": doc.title, "c": doc.content, "b": doc.brand_id, "d": doc.id})


def unindex_doc(doc_id: int) -> None:
    with engine.begin() as c:
        c.execute(text("DELETE FROM knowledge_fts WHERE doc_id = :d"), {"d": doc_id})


def search(brand_id: int, query: str, limit: int = 3) -> list[dict]:
    terms = [t for t in re.findall(r"\w+", query, re.UNICODE) if len(t) > 2][:12]
    if not terms:
        return []
    q = " OR ".join(f'"{t}"' for t in terms)
    with engine.connect() as c:
        rows = c.execute(text("SELECT doc_id, title, snippet(knowledge_fts, 1, '', '', ' … ', 40) "
                              "FROM knowledge_fts WHERE knowledge_fts MATCH :q AND brand_id = :b "
                              "ORDER BY rank LIMIT :l"), {"q": q, "b": brand_id, "l": limit}).fetchall()
    return [{"doc_id": r[0], "title": r[1], "snippet": r[2]} for r in rows]


# Companies and clients are private: they live in config/companies.json (git-ignored), never in the code.
def load_company_config() -> list[dict]:
    from ..config import ROOT_DIR
    for name in ("companies.json", "companies.example.json"):
        p = ROOT_DIR / "config" / name
        if p.exists():
            import json
            return json.loads(p.read_text(encoding="utf-8")).get("workspaces", [])
    return []


def make_dark_logo(src: str, dst, mode: str) -> bool:
    """Make a transparent logo for the black UI from the owner's files (F: may be unplugged)."""
    from pathlib import Path
    from PIL import Image
    s = Path(src)
    if not s.exists():
        return False
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(s) as im:
        im = im.convert("RGBA")
        px = im.load()
        for y in range(im.height):
            for x in range(im.width):
                r, g, b, a = px[x, y]
                lum = (r * 299 + g * 587 + b * 114) // 1000
                if mode == "dark_bg":      # drop the black background
                    if max(r, g, b) < 40:
                        px[x, y] = (0, 0, 0, 0)
                else:                      # black ink on white -> white ink on transparent
                    px[x, y] = (248, 250, 252, max(0, 255 - lum) * a // 255)
        bbox = im.getbbox()
        if bbox:
            im = im.crop(bbox)
        im.thumbnail((800, 300))
        im.save(dst)
    return True


def seed_defaults() -> None:
    from ..config import storage
    from ..database.models import Workflow, Workspace
    with SessionLocal() as db:
        if not db.scalar(select(Organization)):
            org = Organization(name="Bishwa AI Studio")
            db.add(org)
            db.flush()
            db.add(User(name="Bishwa", organization_id=org.id))
        else:
            for org in db.scalars(select(Organization)):
                if org.name.endswith("International") and org.name != "Bishwa AI Studio":
                    org.name = "Bishwa AI Studio"
        for spec in DEFAULT_AGENTS:
            if not db.scalar(select(Agent).where(Agent.code == spec["code"])):
                d = dict(spec)
                d.setdefault("model", "local")
                db.add(Agent(**d, builtin=True))
        companies = load_company_config()
        first_run = not db.scalar(select(Workspace))
        for spec in companies:
            spec = dict(spec)
            clients = spec.pop("clients", [])
            src, mode = spec.pop("logo_src", ""), spec.pop("logo_mode", "")
            w = db.scalar(select(Workspace).where(Workspace.name == spec["name"]))
            if not w:
                if not first_run:
                    continue  # the owner deleted it in the app: don't bring it back
                w = Workspace(**{k: v for k, v in spec.items() if hasattr(Workspace, k)})
                db.add(w)
                db.flush()
            if src and not w.logo_path:
                slug = w.name.lower().replace(" ", "-")
                dst = storage("brands", slug, "logo-dark.png")
                try:
                    if make_dark_logo(src, dst, mode):
                        w.logo_path = str(dst)
                except Exception:
                    pass
            for c in clients:
                b = db.scalar(select(Brand).where(Brand.name == c["name"]))
                if not b and first_run:
                    db.add(Brand(name=c["name"], preferred_language="si", workspace_id=w.id,
                                 folder_path=c.get("folder_path", "")))
                elif b and b.workspace_id is None:
                    b.workspace_id, b.folder_path = w.id, b.folder_path or c.get("folder_path", "")
        for name, fn in (("Default video production", default_definition),
                         ("Script & storyboard only", script_only_definition)):
            if not db.scalar(select(Workflow).where(Workflow.name == name)):
                db.add(Workflow(name=name, version=1, definition=fn(), is_template=True))
        db.commit()
