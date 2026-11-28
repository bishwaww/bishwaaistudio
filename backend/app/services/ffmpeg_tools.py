"""Safe FFmpeg/FFprobe helpers. Always argument arrays, never shell strings."""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

from ..config import settings

_FLAGS = 0
if hasattr(subprocess, "CREATE_NO_WINDOW"):
    _FLAGS = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS


def ffmpeg_bin() -> str:
    return shutil.which("ffmpeg") or "ffmpeg"


def ffprobe_bin() -> str:
    return shutil.which("ffprobe") or "ffprobe"


class FFmpegError(Exception):
    pass


def run_ffmpeg(args: list[str], cwd: Path | None = None, timeout: int = 1800) -> None:
    cmd = [ffmpeg_bin(), "-hide_banner", "-nostdin", "-y", "-loglevel", "error", *args]
    r = subprocess.run(cmd, cwd=str(cwd) if cwd else None, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=timeout, creationflags=_FLAGS)
    if r.returncode != 0:
        raise FFmpegError(r.stderr.strip()[-2000:] or f"ffmpeg exited {r.returncode}")


def probe(path: Path) -> dict:
    r = subprocess.run([ffprobe_bin(), "-v", "error", "-print_format", "json", "-show_format",
                        "-show_streams", str(path)], capture_output=True, text=True, timeout=60,
                       creationflags=_FLAGS)
    if r.returncode != 0:
        raise FFmpegError(r.stderr.strip() or "ffprobe failed")
    return json.loads(r.stdout)


def summarize_probe(info: dict) -> dict:
    v = next((s for s in info.get("streams", []) if s.get("codec_type") == "video"), None)
    a = next((s for s in info.get("streams", []) if s.get("codec_type") == "audio"), None)
    fps = None
    if v and v.get("avg_frame_rate", "0/0") != "0/0":
        n, d = v["avg_frame_rate"].split("/")
        fps = round(int(n) / int(d), 3) if int(d) else None
    return {
        "duration": float(info.get("format", {}).get("duration", 0) or 0),
        "size_bytes": int(info.get("format", {}).get("size", 0) or 0),
        "width": v.get("width") if v else None, "height": v.get("height") if v else None,
        "fps": fps, "video_codec": v.get("codec_name") if v else None,
        "pix_fmt": v.get("pix_fmt") if v else None,
        "audio_codec": a.get("codec_name") if a else None, "has_audio": a is not None,
    }


@lru_cache(maxsize=1)
def nvenc_works() -> bool:
    """Actually encode a short clip with h264_nvenc; listing the encoder is not proof it works."""
    if not settings.prefer_nvenc:
        return False
    with tempfile.TemporaryDirectory() as td:
        try:
            run_ffmpeg(["-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30", "-t", "1",
                        "-c:v", "h264_nvenc", "-preset", "p4", "-pix_fmt", "yuv420p",
                        str(Path(td) / "t.mp4")], timeout=60)
            return (Path(td) / "t.mp4").stat().st_size > 0
        except Exception:
            return False


def video_encoder_args(force_cpu: bool = False) -> tuple[str, list[str]]:
    if not force_cpu and nvenc_works():
        return "h264_nvenc", ["-c:v", "h264_nvenc", "-preset", "p4", "-rc", "vbr", "-cq", "23", "-b:v", "0",
                              "-pix_fmt", "yuv420p"]
    return "libx264", ["-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p",
                       "-threads", str(settings.ffmpeg_cpu_threads)]
