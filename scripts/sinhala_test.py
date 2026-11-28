"""Sinhala typography test: renders conjuncts, vowel signs, ZWJ forms (rakaransaya/yansaya) into an MP4
and extracts frames for visual inspection. No LLM involved (tests rendering only).

Usage: backend\\.venv\\Scripts\\python scripts\\sinhala_test.py
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.config import storage  # noqa: E402
from app.services.renderer import RenderSpec, SceneSpec, dims, render  # noqa: E402

LINES = [
    ("ශ්‍රී ලංකාවේ තේ", "ක්ෂේත්‍රය · ප්‍රශ්නය · විද්‍යාව"),          # rakaransaya / ZWJ
    ("සිංහල අකුරු", "කෝප්පය · පෞද්ගලික · ගෞරවය · ඥානය"),      # vowel signs, ඥ
    ("අදම අමතන්න", "ද්‍වාරය · ස්වර්ණ · ත්‍යාගය · න්‍යාය"),        # yansaya, conjuncts
]


def main() -> None:
    w, h = dims("9:16", 1080)
    pal = ["#0B1120", "#8B5CF6", "#D4AF37"]
    scenes = [SceneSpec(i, 3.0, a, b, ["zoom_in", "static", "zoom_out"][i], "fade", None, pal, 77 + i)
              for i, (a, b) in enumerate(LINES)]
    spec = RenderSpec(w, h, 30, "si", scenes, None, [None] * 3, None, None, "ambient", "අදම අමතන්න", "Test")
    out = storage("exports", "sinhala-typography-test.mp4")
    s = render(spec, storage("projects", "sinhala-test", "work"), out)
    for i, t in enumerate((1.5, 4.2, 7.6)):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", str(out), "-frames:v", "1",
                        str(storage("exports", f"sinhala-frame-{i + 1}.png"))], check=True)
    print(json.dumps(s, indent=1))


if __name__ == "__main__":
    main()
