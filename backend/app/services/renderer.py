"""Local FFmpeg motion engine (Mode A – Free Local Video).

This is locally rendered motion-graphics video (Ken Burns, text animation, transitions, logo,
voice-over/music mixing) – NOT generative cinematic AI video.

Pipeline per project:
  1. per scene: background PNG (uploaded asset or original generated graphic) -> zoompan
     -> ASS text layer (libass + HarfBuzz shaping, so Sinhala renders correctly) -> logo -> clip.mp4
     Clips are cached by an input hash so unchanged scenes are never re-rendered.
  2. xfade-chain all clips, mix voice-over + music, loudness-normalise, encode MP4 (+faststart).
  3. ffprobe validation + thumbnail.
"""
from __future__ import annotations

import hashlib
import json
import math
import random
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from ..config import storage
from .ffmpeg_tools import FFmpegError, probe, run_ffmpeg, summarize_probe, video_encoder_args

XFADE = 0.5  # seconds of overlap between scenes
FONTS_DIR = storage("fonts")

TRANSITIONS = {"fade": "fade", "crossfade": "fade", "slide_left": "slideleft", "slide_up": "slideup",
               "wipe": "wipeleft", "zoom": "zoomin", "dissolve": "dissolve", "circle": "circleopen",
               "cut": "fade"}
CAMERAS = ["zoom_in", "zoom_out", "pan_left", "pan_right", "static"]


def dims(aspect: str, short_side: int) -> tuple[int, int]:
    table = {"9:16": (9, 16), "1:1": (1, 1), "4:5": (4, 5), "16:9": (16, 9)}
    a, b = table.get(aspect, (9, 16))
    if a <= b:
        w, h = short_side, round(short_side * b / a)
    else:
        w, h = round(short_side * a / b), short_side
    return w - w % 2, h - h % 2


@dataclass
class SceneSpec:
    index: int
    duration: float
    headline: str
    caption: str
    camera: str
    transition: str
    image_path: Path | None
    palette: list[str]
    style_seed: int


@dataclass
class RenderSpec:
    width: int
    height: int
    fps: int
    language: str
    scenes: list[SceneSpec]
    logo_path: Path | None
    voice_paths: list[Path | None]  # one optional voice clip per scene
    voiceover_full: Path | None      # uploaded full voice-over (overrides per-scene)
    music_path: Path | None
    music_mode: str                  # none | ambient | upload
    cta: str
    brand_name: str


# ------------------------------------------------------------------ helpers --
def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]


def generate_background(path: Path, w: int, h: int, palette: list[str], seed: int) -> None:
    """Original vector-style tech background: gradient, glow orbs, grid, light streaks."""
    rnd = random.Random(seed)
    c1, c2 = _hex(palette[0]), _hex(palette[1 % len(palette)])
    accent = _hex(palette[2 % len(palette)])
    small = (w // 2, h // 2)
    mask = Image.linear_gradient("L").rotate(rnd.randint(0, 359), resample=Image.BICUBIC, expand=True)
    m = mask.width // 4
    mask = mask.crop((m, m, mask.width - m, mask.height - m)).resize(small, Image.BICUBIC)
    img = Image.composite(Image.new("RGB", small, c2), Image.new("RGB", small, c1), mask)
    glow = Image.new("RGBA", small, (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for _ in range(5):
        r = rnd.randint(small[0] // 6, small[0] // 2)
        cx, cy = rnd.randint(0, small[0]), rnd.randint(0, small[1])
        col = accent if rnd.random() > .5 else c2
        gd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(*col, rnd.randint(40, 90)))
    glow = glow.filter(ImageFilter.GaussianBlur(small[0] // 10))
    img = Image.alpha_composite(img.convert("RGBA"), glow)
    lines = Image.new("RGBA", small, (0, 0, 0, 0))
    ld = ImageDraw.Draw(lines)
    step = max(24, small[0] // 14)
    for x in range(0, small[0], step):
        ld.line([(x, 0), (x, small[1])], fill=(255, 255, 255, 14), width=1)
    for y in range(0, small[1], step):
        ld.line([(0, y), (small[0], y)], fill=(255, 255, 255, 14), width=1)
    for _ in range(7):
        y0 = rnd.randint(0, small[1])
        ld.line([(0, y0), (small[0], y0 - rnd.randint(-small[1] // 3, small[1] // 3))],
                fill=(*accent, rnd.randint(30, 70)), width=rnd.randint(1, 3))
    for _ in range(40):
        x, y = rnd.randint(0, small[0]), rnd.randint(0, small[1])
        s = rnd.randint(1, 3)
        ld.ellipse([x - s, y - s, x + s, y + s], fill=(255, 255, 255, rnd.randint(60, 160)))
    img = Image.alpha_composite(img, lines).convert("RGB")
    img.resize((w, h), Image.LANCZOS).save(path)


def fit_cover(src: Path, dst: Path, w: int, h: int) -> None:
    """Fill the frame: blurred cover background + the full product image centered (no cropping of packaging)."""
    with Image.open(src) as im:
        im = im.convert("RGB")
        bg = im.copy()
        scale = max(w / bg.width, h / bg.height)
        bg = bg.resize((math.ceil(bg.width * scale), math.ceil(bg.height * scale)), Image.LANCZOS)
        left, top = (bg.width - w) // 2, (bg.height - h) // 2
        bg = bg.crop((left, top, left + w, top + h)).filter(ImageFilter.GaussianBlur(w // 25))
        bg = Image.blend(bg, Image.new("RGB", (w, h), (8, 12, 24)), 0.45)
        fg_scale = min(w * 0.9 / im.width, h * 0.62 / im.height)
        fg = im.resize((max(1, int(im.width * fg_scale)), max(1, int(im.height * fg_scale))), Image.LANCZOS)
        bg.paste(fg, ((w - fg.width) // 2, int(h * 0.36 - fg.height / 2)))
        bg.save(dst)


def _ass_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("{", "(").replace("}", ")").replace("\n", "\\N")


def _ass_time(t: float) -> str:
    t = max(0.0, t)
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    return f"{int(h)}:{int(m):02d}:{s:05.2f}"


def write_scene_ass(path: Path, w: int, h: int, scene: SceneSpec, language: str, is_last: bool, cta: str,
                    clip_len: float) -> None:
    font = "Nirmala UI" if language == "si" else "Segoe UI"
    hs = max(28, int(w * (0.085 if len(scene.headline) < 28 else 0.065)))
    cs = max(18, int(w * 0.042))
    gold = "&H0037AFD4"  # ASS is &HAABBGGRR -> #D4AF37
    header = (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 0\nScaledBorderAndShadow: yes\n"
        f"PlayResX: {w}\nPlayResY: {h}\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, "
        "Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, "
        "MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Head,{font},{hs},&H00FCFAF8,&H00FFFFFF,&H00201108,&H80000000,-1,0,0,0,100,100,0,0,1,"
        f"{max(2, hs // 18)},{max(2, hs // 14)},5,{int(w * .07)},{int(w * .07)},0,1\n"
        f"Style: Cap,{font},{cs},&H00FCFAF8,&H00FFFFFF,&H00000000,&H9A201108,0,0,0,0,100,100,0,0,3,"
        f"{max(6, cs // 3)},0,2,{int(w * .08)},{int(w * .08)},{int(h * .09)},1\n"
        f"Style: Cta,{font},{int(hs * .62)},&H00201108,&H00FFFFFF,{gold},{gold},-1,0,0,0,100,100,0,0,3,"
        f"{max(8, hs // 4)},0,5,{int(w * .1)},{int(w * .1)},0,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    ev = []
    end = _ass_time(clip_len)
    hy = int(h * (0.62 if scene.image_path else 0.45))
    if scene.headline:
        ev.append(f"Dialogue: 1,{_ass_time(0.15)},{end},Head,,0,0,0,,"
                  f"{{\\fad(350,250)\\move({w // 2},{hy + int(h * .03)},{w // 2},{hy},0,450)}}"
                  f"{_ass_escape(scene.headline)}")
        bar_w = int(w * .18)
        ev.append(f"Dialogue: 0,{_ass_time(0.4)},{end},Head,,0,0,0,,{{\\an7\\pos({(w - bar_w) // 2},"
                  f"{hy + int(hs * 1.05)})\\1c{gold}\\bord0\\shad0\\fad(300,250)\\p1}}"
                  f"m 0 0 l {bar_w} 0 {bar_w} {max(4, hs // 10)} 0 {max(4, hs // 10)}{{\\p0}}")
    if scene.caption:
        ev.append(f"Dialogue: 0,{_ass_time(0.3)},{end},Cap,,0,0,0,,{{\\fad(250,200)}}{_ass_escape(scene.caption)}")
    if is_last and cta:
        ev.append(f"Dialogue: 2,{_ass_time(0.6)},{end},Cta,,0,0,0,,"
                  f"{{\\pos({w // 2},{int(h * .78)})\\fad(300,0)\\t(600,900,\\fscx108\\fscy108)\\t(900,1200,"
                  f"\\fscx100\\fscy100)}}{_ass_escape(cta)}")
    path.write_text(header + "\n".join(ev) + "\n", encoding="utf-8")


def _zoompan(camera: str, frames: int, w: int, h: int, fps: int) -> str:
    d = max(frames, 1)
    if camera == "zoom_out":
        z = f"1.18-0.18*on/{d}"
    elif camera == "static":
        z = "1.0"
    elif camera in ("pan_left", "pan_right"):
        z = "1.12"
    else:
        z = f"1.0+0.18*on/{d}"
    if camera == "pan_left":
        x = f"(iw-iw/zoom)*(1-on/{d})"
    elif camera == "pan_right":
        x = f"(iw-iw/zoom)*on/{d}"
    else:
        x = "iw/2-(iw/zoom/2)"
    y = "ih/2-(ih/zoom/2)"
    return f"zoompan=z='{z}':x='{x}':y='{y}':d={d}:s={w}x{h}:fps={fps}"


def scene_hash(spec: RenderSpec, s: SceneSpec, clip_len: float, is_last: bool) -> str:
    img_sig = ""
    if s.image_path and s.image_path.exists():
        st = s.image_path.stat()
        img_sig = f"{s.image_path}:{st.st_size}:{st.st_mtime_ns}"
    logo_sig = str(spec.logo_path.stat().st_size) if spec.logo_path and spec.logo_path.exists() else ""
    raw = json.dumps([spec.width, spec.height, spec.fps, spec.language, s.headline, s.caption, s.camera,
                      img_sig, s.palette, s.style_seed, clip_len, is_last, spec.cta if is_last else "",
                      logo_sig, 3], ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()[:16]


# ------------------------------------------------------------------ main ------
def render_scene(spec: RenderSpec, s: SceneSpec, work: Path, clip_len: float, is_last: bool,
                 force_cpu: bool = False) -> tuple[Path, str]:
    h_ = scene_hash(spec, s, clip_len, is_last)
    out = work / f"scene_{s.index:02d}_{h_}.mp4"
    if out.exists() and out.stat().st_size > 0:
        return out, h_
    bg = work / f"bg_{s.index:02d}.png"
    pw, ph = int(spec.width * 1.25) // 2 * 2, int(spec.height * 1.25) // 2 * 2  # headroom vs zoompan jitter
    if s.image_path and s.image_path.exists():
        fit_cover(s.image_path, bg, pw, ph)
    else:
        generate_background(bg, pw, ph, s.palette, s.style_seed)
    ass = work / f"scene_{s.index:02d}.ass"
    write_scene_ass(ass, spec.width, spec.height, s, spec.language, is_last, spec.cta, clip_len)
    frames = int(round(clip_len * spec.fps))
    fonts_rel = Path("..", "..", "..", "fonts").as_posix()
    vf = f"[0:v]{_zoompan(s.camera, frames, spec.width, spec.height, spec.fps)},format=yuv420p," \
         f"ass={ass.name}:fontsdir={fonts_rel}"
    inputs = ["-loop", "1", "-framerate", str(spec.fps), "-i", bg.name]
    if spec.logo_path and spec.logo_path.exists():
        lw = int(spec.width * 0.2)
        inputs += ["-loop", "1", "-framerate", str(spec.fps), "-i", str(spec.logo_path)]
        vf += f"[base];[1:v]scale={lw}:-1,format=rgba,fade=in:st=0.2:d=0.5:alpha=1[lg];" \
              f"[base][lg]overlay=W-w-{int(spec.width * .05)}:{int(spec.height * .04)}:shortest=1"
    vf += "[v]"
    _, enc = video_encoder_args(force_cpu)
    run_ffmpeg([*inputs, "-filter_complex", vf, "-map", "[v]", "-t", f"{clip_len:.3f}", "-r", str(spec.fps),
                *enc, "-an", out.name], cwd=work)
    return out, h_


def concat_with_transitions(clips: list[Path], lens: list[float], transitions: list[str], out: Path,
                            fps: int, force_cpu: bool = False) -> float:
    if len(clips) == 1:
        shutil.copyfile(clips[0], out)
        return lens[0]
    inputs: list[str] = []
    for c in clips:
        inputs += ["-i", str(c)]
    parts, prev, offset = [], "[0:v]", 0.0
    for i in range(1, len(clips)):
        offset += lens[i - 1] - XFADE
        tr = TRANSITIONS.get(transitions[i - 1], "fade")
        lab = f"[x{i}]"
        parts.append(f"{prev}[{i}:v]xfade=transition={tr}:duration={XFADE}:offset={offset:.3f}{lab}")
        prev = lab
    total = offset + lens[-1]
    _, enc = video_encoder_args(force_cpu)
    run_ffmpeg([*inputs, "-filter_complex", ";".join(parts) + f";{prev}fps={fps}[v]", "-map", "[v]", *enc,
                "-an", str(out)])
    return total


def build_audio(spec: RenderSpec, starts: list[float], total: float, out: Path) -> bool:
    """Mix voice-over (uploaded or per-scene TTS) with music; returns False if silent."""
    inputs: list[str] = []
    filters: list[str] = []
    voice_labels: list[str] = []
    idx = 0
    if spec.voiceover_full and spec.voiceover_full.exists():
        inputs += ["-i", str(spec.voiceover_full)]
        filters.append(f"[{idx}:a]aresample=48000,atrim=0:{total:.3f}[v0]")
        voice_labels.append("[v0]")
        idx += 1
    else:
        for i, vp in enumerate(spec.voice_paths):
            if vp and vp.exists():
                inputs += ["-i", str(vp)]
                ms = int((starts[i] + 0.35) * 1000)
                filters.append(f"[{idx}:a]aresample=48000,adelay={ms}|{ms}[v{idx}]")
                voice_labels.append(f"[v{idx}]")
                idx += 1
    music_label = None
    if spec.music_mode == "upload" and spec.music_path and spec.music_path.exists():
        inputs += ["-stream_loop", "-1", "-i", str(spec.music_path)]
        music_label = f"[{idx}:a]"
        idx += 1
    elif spec.music_mode == "ambient":
        # Original synthesized ambient pad (no third-party audio): A-major chord with slow swell.
        expr = ("0.06*sin(2*PI*110*t)+0.05*sin(2*PI*220*t)*(0.6+0.4*sin(2*PI*0.2*t))"
                "+0.04*sin(2*PI*277.18*t)*(0.6+0.4*sin(2*PI*0.13*t))"
                "+0.035*sin(2*PI*329.63*t)*(0.6+0.4*sin(2*PI*0.17*t))+0.02*sin(2*PI*440*t)*(0.5+0.5*sin(2*PI*2*t))")
        inputs += ["-f", "lavfi", "-i", f"aevalsrc='{expr}|{expr}':s=48000:d={total:.3f}"]
        music_label = f"[{idx}:a]"
        idx += 1
    if not voice_labels and not music_label:
        return False
    fo = max(0.1, total - 1.2)
    if music_label:
        vol = 0.35 if voice_labels else 0.9
        filters.append(f"{music_label}aresample=48000,atrim=0:{total:.3f},volume={vol},"
                       f"afade=in:st=0:d=1,afade=out:st={fo:.2f}:d=1.2[m]")
    mix = voice_labels + (["[m]"] if music_label else [])
    if len(mix) > 1:
        filters.append(f"{''.join(mix)}amix=inputs={len(mix)}:duration=longest:normalize=0[mx]")
        last = "[mx]"
    else:
        last = mix[0]
    filters.append(f"{last}apad,atrim=0:{total:.3f},loudnorm=I=-16:TP=-1.5:LRA=11,aresample=48000[a]")
    run_ffmpeg([*inputs, "-filter_complex", ";".join(filters), "-map", "[a]", "-ac", "2", "-c:a", "aac", "-b:a", "160k",
                "-t", f"{total:.3f}", str(out)])
    return True


def render(spec: RenderSpec, work: Path, out: Path, progress=None) -> dict:
    """Render the full video. Returns validation summary. Raises FFmpegError on failure."""
    t0 = time.monotonic()
    work.mkdir(parents=True, exist_ok=True)
    out.parent.mkdir(parents=True, exist_ok=True)
    n = len(spec.scenes)
    lens = [s.duration + (XFADE if i < n - 1 else 0) for i, s in enumerate(spec.scenes)]
    force_cpu = False
    clips, hashes = [], []
    for i, s in enumerate(spec.scenes):
        try:
            c, hh = render_scene(spec, s, work, lens[i], i == n - 1, force_cpu)
        except FFmpegError:
            if force_cpu:
                raise
            force_cpu = True  # NVENC failure -> CPU fallback for the rest of the job
            c, hh = render_scene(spec, s, work, lens[i], i == n - 1, True)
        clips.append(c)
        hashes.append(hh)
        if progress:
            progress(0.1 + 0.6 * (i + 1) / n, f"Rendered scene {i + 1}/{n}")
    silent = work / "video_only.mp4"
    total = concat_with_transitions(clips, lens, [s.transition for s in spec.scenes], silent, spec.fps,
                                    force_cpu)
    if progress:
        progress(0.8, "Mixing audio")
    starts, acc = [], 0.0
    for i in range(n):
        starts.append(acc)
        acc += lens[i] - XFADE
    audio = work / "audio.m4a"
    has_audio = build_audio(spec, starts, total, audio)
    if has_audio:
        run_ffmpeg(["-i", str(silent), "-i", str(audio), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                    "-c:a", "copy", "-shortest", "-movflags", "+faststart", str(out)])
    else:
        run_ffmpeg(["-i", str(silent), "-c", "copy", "-movflags", "+faststart", str(out)])
    thumb = out.with_suffix(".jpg")
    run_ffmpeg(["-ss", str(min(1.5, total / 2)), "-i", str(out), "-frames:v", "1", "-q:v", "3", str(thumb)])
    summary = summarize_probe(probe(out))
    summary.update({"expected_duration": round(total, 3), "render_seconds": round(time.monotonic() - t0, 2),
                    "encoder": "libx264" if force_cpu else video_encoder_args()[0],
                    "scene_hashes": hashes, "thumbnail": str(thumb), "audio_enabled": has_audio})
    return summary
