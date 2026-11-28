"""Create the demonstration project through the running app's API, wait for it, validate the MP4.

Usage (app must be running): backend\\.venv\\Scripts\\python scripts\\create_demo.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
API = "http://127.0.0.1:8000/api"
OUT = ROOT / "storage" / "exports" / "bishwa-ai-studio-demo.mp4"


def main() -> int:
    c = httpx.Client(base_url=API, timeout=60)
    brand = next((b for b in c.get("/brands").json() if b["name"] == "Wyzrex"), None)
    body = {
        "name": "Bishwa AI Studio Introduction", "brand_id": brand["id"] if brand else None,
        "objective": "Introduce the product", "product": "BISHWA AI STUDIO – autonomous AI creative agency software",
        "instructions": 'Message: "Meet your new AI creative team. Plan, create, edit and automate. Powered by Bishwa '
                        'AI Studio." Use modern cinematic technology-inspired motion graphics.',
        "target_audience": "Marketing teams and agencies in Sri Lanka",
        "duration": 15, "aspect_ratio": "9:16", "resolution": 1080, "fps": 30, "language": "en",
        "visual_style": "Modern cinematic technology-inspired motion graphics, deep navy, electric blue, gold",
        "voice_type": "windows-female", "music": "ambient", "captions": True, "logo": False,
        "call_to_action": "Powered by Bishwa AI Studio",
    }
    p = c.post("/projects", json=body).json()
    pid = p["id"]
    print(f"project {pid} started")
    t0, last = time.time(), ""
    while time.time() - t0 < 3600:
        p = c.get(f"/projects/{pid}").json()
        st = " ".join(f"{t['step']}:{t['status']}" for t in p["tasks"])
        if st != last:
            print(f"[{time.time() - t0:6.0f}s] {p['status']} | {st}", flush=True)
            last = st
        if p["status"] in ("awaiting_approval", "failed", "ready", "approved"):
            break
        time.sleep(3)
    if p["status"] == "failed":
        print("FAILED:", p["error"])
        return 1
    src = Path(p["output_path"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, OUT)
    shutil.copyfile(src.with_suffix(".jpg"), OUT.with_suffix(".jpg"))
    info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_streams",
                                      "-show_format", str(OUT)], capture_output=True, text=True).stdout)
    dec = subprocess.run(["ffmpeg", "-v", "error", "-i", str(OUT), "-f", "null", "-"], capture_output=True, text=True)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    a = [s for s in info["streams"] if s["codec_type"] == "audio"]
    report = {"project_id": pid, "file": str(OUT), "decodes_cleanly": dec.returncode == 0 and not dec.stderr.strip(),
              "duration": float(info["format"]["duration"]), "width": v["width"], "height": v["height"],
              "fps": v["avg_frame_rate"], "codec": v["codec_name"], "audio_streams": len(a),
              "seconds_total": round(time.time() - t0, 1), "script": p["script"], "concept": p["concept"],
              "scenes": [{k: s[k] for k in ("order", "duration", "headline", "voiceover", "camera", "transition")}
                         for s in p["scenes"]], "qc": p["qc_report"].get("text_review"), "render": p["renders"][0]}
    (ROOT / "storage" / "demo-report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("file", "decodes_cleanly", "duration", "width", "height", "fps",
                                             "codec", "audio_streams", "seconds_total")}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
