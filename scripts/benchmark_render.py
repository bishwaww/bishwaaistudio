"""Benchmark the FFmpeg motion engine: NVENC vs libx264, 1080x1920 15 s, 5 scenes, with product image + logo.

Usage: backend\\.venv\\Scripts\\python scripts\\benchmark_render.py
"""
from __future__ import annotations

import json
import shutil
import sys
import threading
import time
from pathlib import Path

import psutil
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import storage  # noqa: E402
from app.resource_manager.manager import gpu_info  # noqa: E402
from app.services import ffmpeg_tools, renderer  # noqa: E402


def sample(stop: threading.Event, acc: dict) -> None:
    psutil.cpu_percent(None)
    while not stop.is_set():
        time.sleep(0.5)
        acc["cpu"].append(psutil.cpu_percent(None))
        acc["ram"].append(psutil.virtual_memory().used / 2**30)
        g = gpu_info()
        acc["vram"].append(g.used_mb)
        acc["gpu"].append(g.util_percent)
        acc["temp"].append(g.temperature_c or 0)


def run(force_cpu: bool) -> dict:
    tmp = storage("temporary", "bench")
    tmp.mkdir(parents=True, exist_ok=True)
    prod = tmp / "product.png"
    im = Image.new("RGB", (900, 1200), (24, 64, 40))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([250, 200, 650, 1000], 40, fill=(212, 175, 55))
    im.save(prod)
    logo = tmp / "logo.png"
    lg = Image.new("RGBA", (300, 120), (0, 0, 0, 0))
    ImageDraw.Draw(lg).rounded_rectangle([0, 0, 299, 119], 20, fill=(59, 130, 246, 230))
    lg.save(logo)
    pal = ["#0B1120", "#3B82F6", "#8B5CF6"]
    heads = ["Meet your AI team", "Plan", "Create", "Edit & automate", "Bishwa AI Studio"]
    scenes = [renderer.SceneSpec(i, 3.0, h, "Benchmark caption line", renderer.CAMERAS[i % 4],
                                 ["fade", "slide_left", "zoom", "dissolve", "fade"][i], prod if i % 2 else None, pal, i)
              for i, h in enumerate(heads)]
    spec = renderer.RenderSpec(1080, 1920, 30, "en", scenes, logo, [None] * 5, None, None, "ambient", "Try it today", "B")
    work = tmp / ("cpu" if force_cpu else "gpu")
    shutil.rmtree(work, ignore_errors=True)
    orig = ffmpeg_tools.video_encoder_args
    if force_cpu:
        renderer.video_encoder_args = lambda force_cpu=False: orig(True)  # type: ignore[assignment]
    acc = {"cpu": [], "ram": [], "vram": [], "gpu": [], "temp": []}
    stop = threading.Event()
    th = threading.Thread(target=sample, args=(stop, acc))
    th.start()
    t = time.monotonic()
    s = renderer.render(spec, work, tmp / f"bench-{'cpu' if force_cpu else 'nvenc'}.mp4")
    wall = time.monotonic() - t
    stop.set()
    th.join()
    renderer.video_encoder_args = orig
    return {"encoder": "libx264" if force_cpu else s["encoder"], "wall_s": round(wall, 2), "duration": s["duration"],
            "w": s["width"], "h": s["height"], "fps": s["fps"], "size_mb": round(s["size_bytes"] / 1e6, 2),
            "realtime_factor": round(s["duration"] / wall, 2), "cpu_avg": round(sum(acc["cpu"]) / max(1, len(acc["cpu"])), 1),
            "cpu_peak": max(acc["cpu"] or [0]), "ram_peak_gb": round(max(acc["ram"] or [0]), 2),
            "vram_peak_mb": max(acc["vram"] or [0]), "gpu_util_peak": max(acc["gpu"] or [0]),
            "gpu_temp_peak": max(acc["temp"] or [0])}


if __name__ == "__main__":
    res = [run(False), run(True)]
    (ROOT / "storage" / "benchmark-render.json").write_text(json.dumps(res, indent=1))
    for r in res:
        print(json.dumps(r))
