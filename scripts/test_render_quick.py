import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.services.renderer import RenderSpec, SceneSpec, render, dims
from app.config import storage
w, h = dims("9:16", 480)
pal = ["#0B1120", "#3B82F6", "#8B5CF6"]
scenes = [SceneSpec(0, 2.0, "Hello Studio", "English caption test", "zoom_in", "fade", None, pal, 1),
          SceneSpec(1, 2.0, "සිංහල පරීක්ෂණය", "ශ්‍රී ලංකාවේ හොඳම තේ", "pan_left", "slide_left", None, pal, 2)]
spec = RenderSpec(w, h, 30, "si", scenes, None, [None, None], None, None, "ambient", "අදම අමතන්න", "Test")
print(json.dumps(render(spec, storage("temporary", "quick"), storage("temporary", "quick", "out.mp4")), indent=1))
