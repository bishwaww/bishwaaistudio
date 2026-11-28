"""Unit/integration tests that do not need Ollama. Run: .venv\\Scripts\\python -m pytest tests -q"""
from __future__ import annotations

import asyncio
import io
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
_TMP = tempfile.mkdtemp(prefix="bas-test-")
os.environ["STORAGE_DIR"] = _TMP  # isolated DB + media for tests

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.config import settings, storage  # noqa: E402
from app.database.models import Agent, Project, SessionLocal, Task, init_db  # noqa: E402
from app.providers.llm import extract_json  # noqa: E402
from app.resource_manager.manager import ResourceManager  # noqa: E402
from app.services import renderer  # noqa: E402
from app.services.ffmpeg_tools import probe, summarize_probe  # noqa: E402
from app.services.knowledge import seed_defaults  # noqa: E402

# Sinhala font files for libass
FONTS = Path(_TMP) / "fonts"
FONTS.mkdir(parents=True, exist_ok=True)
for f in ("Nirmala.ttc", "segoeui.ttf", "segoeuib.ttf"):
    src = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / f
    if src.exists() and not (FONTS / f).exists():
        (FONTS / f).write_bytes(src.read_bytes())

init_db()
seed_defaults()

from app.main import app  # noqa: E402

client = TestClient(app)


def test_storage_isolated():
    assert str(settings.storage_dir) == _TMP


def test_dims():
    assert renderer.dims("9:16", 1080) == (1080, 1920)
    assert renderer.dims("16:9", 1080) == (1920, 1080)
    assert renderer.dims("1:1", 720) == (720, 720)
    assert renderer.dims("4:5", 1080) == (1080, 1350)


def test_extract_json():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('noise {"b": "x"} tail') == {"b": "x"}


def test_seeded_agents_and_brands():
    agents = client.get("/api/agents").json()
    assert len(agents) == 13
    assert {a["code"] for a in agents} >= {"director", "script_writer", "video_editor", "qc"}
    brands = client.get("/api/brands").json()
    assert client.get("/api/workspaces").json(), "workspaces seeded from config"
    assert all(not b["product_prices"] and not b["contact_numbers"] for b in brands)  # nothing invented


def test_resource_manager_serialises_llm():
    rm = ResourceManager(llm_concurrency=1)
    active, peak = 0, 0

    async def job():
        nonlocal active, peak
        async with rm.llm_slot("t"):
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.05)
            active -= 1

    async def main():
        await asyncio.gather(*(job() for _ in range(5)))

    asyncio.run(main())
    assert peak == 1


def test_resource_manager_gpu_lock_exclusive():
    rm = ResourceManager()
    order: list[str] = []

    async def job(n):
        async with rm.gpu_slot(n):
            order.append(f"start{n}")
            await asyncio.sleep(0.03)
            order.append(f"end{n}")

    async def main():
        await asyncio.gather(job("a"), job("b"))

    asyncio.run(main())
    assert order in (["starta", "enda", "startb", "endb"], ["startb", "endb", "starta", "enda"])


def _png_bytes(w=400, h=300, color=(200, 50, 50)):
    b = io.BytesIO()
    Image.new("RGB", (w, h), color).save(b, "PNG")
    return b.getvalue()


def test_upload_validation_and_random_names():
    r = client.post("/api/media", data={"kind": "product"}, files={"file": ("../../evil.png", _png_bytes(), "image/png")})
    assert r.status_code == 200, r.text
    a = r.json()
    p = Path(a["path"])
    assert p.exists() and ".." not in p.name and p.parent.parent == storage("uploads")
    assert a["width"] == 400
    bad = client.post("/api/media", data={"kind": "product"}, files={"file": ("x.png", b"not an image", "image/png")})
    assert bad.status_code == 400
    wrong = client.post("/api/media", data={"kind": "logo"}, files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert wrong.status_code == 400


def test_project_validation():
    r = client.post("/api/projects?start=false", json={"name": "x", "resolution": 2160})
    assert r.status_code == 422  # 4K disabled by default
    r = client.post("/api/projects?start=false", json={"name": "x", "provider": "kling"})
    assert r.status_code == 400 and "Not Configured" in r.json()["detail"]


def test_render_sinhala_with_logo_and_audio():
    """Real FFmpeg render: 2 scenes, Sinhala text through libass, logo overlay, ambient audio."""
    logo = Path(_TMP) / "logo.png"
    Image.new("RGBA", (200, 80), (212, 175, 55, 255)).save(logo)
    prod = Path(_TMP) / "prod.png"
    Image.new("RGB", (600, 800), (30, 120, 60)).save(prod)
    pal = ["#0B1120", "#3B82F6", "#8B5CF6"]
    scenes = [renderer.SceneSpec(0, 2.0, "ශ්‍රී ලංකා තේ", "රසවත් තේ කෝප්පයක්", "zoom_in", "fade", prod, pal, 1),
              renderer.SceneSpec(1, 2.0, "Studio", "English line", "pan_right", "slide_left", None, pal, 2)]
    spec = renderer.RenderSpec(360, 640, 30, "si", scenes, logo, [None, None], None, None, "ambient", "අදම අමතන්න", "T")
    out = Path(_TMP) / "exports" / "t.mp4"
    s = renderer.render(spec, Path(_TMP) / "projects" / "1" / "work_final", out)
    info = summarize_probe(probe(out))
    assert info["width"] == 360 and info["height"] == 640
    assert abs(info["duration"] - 4.0) < 0.2
    assert info["fps"] == 30 and info["has_audio"] and info["pix_fmt"] == "yuv420p"
    # second render reuses cached scene clips
    s2 = renderer.render(spec, Path(_TMP) / "projects" / "1" / "work_final", out)
    assert s2["scene_hashes"] == s["scene_hashes"]


def test_cpu_fallback_encoder_args():
    from app.services.ffmpeg_tools import video_encoder_args
    name, args = video_encoder_args(force_cpu=True)
    assert name == "libx264" and "-threads" in args


def test_worker_recovery_requeues_running_tasks():
    from app.orchestration.engine import Worker
    with SessionLocal() as db:
        p = Project(name="recovery")
        db.add(p)
        db.flush()
        t = Task(project_id=p.id, step="director", receiver_agent="director", status="running", lease_owner="dead")
        db.add(t)
        db.commit()
        tid = t.id
    Worker().recover()
    with SessionLocal() as db:
        assert db.get(Task, tid).status == "queued"


def test_hire_agent_uses_shared_model():
    r = client.post("/api/agents", json={"name": "Tara", "title": "Copy Editor", "system_prompt": "Edit copy."})
    assert r.status_code == 200
    a = r.json()
    assert a["model"] == "local" and a["engine"] == "llm" and not a["builtin"]
    assert client.post(f"/api/agents/{a['code']}/lifecycle/archive").status_code == 200
    assert client.post("/api/agents/director/lifecycle/archive").status_code == 400
