"""Offline TTS through installed Windows SAPI voices (English only on this machine).

Sinhala: no installed Windows voice supports si-LK here, so Sinhala projects use an uploaded
voice-over or are rendered intentionally silent (music only). We never pretend otherwise.
"""
from __future__ import annotations

import os
import subprocess
from functools import lru_cache
from pathlib import Path

_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Constant script; user text is passed through a UTF-8 file named in an env var (no injection).
_PS = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
if ($env:BAS_TTS_VOICE) { $s.SelectVoice($env:BAS_TTS_VOICE) }
$s.Rate = [int]$env:BAS_TTS_RATE
$s.SetOutputToWaveFile($env:BAS_TTS_OUT)
$s.Speak([IO.File]::ReadAllText($env:BAS_TTS_TEXT, [Text.Encoding]::UTF8))
$s.Dispose()
"""

_LIST = r"""
Add-Type -AssemblyName System.Speech
$s = New-Object System.Speech.Synthesis.SpeechSynthesizer
$s.GetInstalledVoices() | Where-Object Enabled | ForEach-Object { $_.VoiceInfo.Name + '|' + $_.VoiceInfo.Culture + '|' + $_.VoiceInfo.Gender }
"""


@lru_cache(maxsize=1)
def list_voices() -> list[dict]:
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _LIST], capture_output=True,
                           text=True, timeout=30, creationflags=_FLAGS)
        out = []
        for line in r.stdout.splitlines():
            parts = line.strip().split("|")
            if len(parts) == 3:
                out.append({"name": parts[0], "culture": parts[1], "gender": parts[2].lower(),
                            "provider": "windows-sapi"})
        return out
    except Exception:
        return []


def supports(language: str) -> bool:
    return any(v["culture"].lower().startswith(language.lower()) for v in list_voices())


def pick_voice(language: str, gender: str) -> str | None:
    vs = [v for v in list_voices() if v["culture"].lower().startswith(language.lower())]
    for v in vs:
        if v["gender"] == gender:
            return v["name"]
    return vs[0]["name"] if vs else None


def synthesize(text: str, out_wav: Path, language: str = "en", gender: str = "female", rate: int = 0) -> Path:
    voice = pick_voice(language, gender)
    if not voice:
        raise RuntimeError(f"No installed Windows voice for language '{language}'")
    out_wav.parent.mkdir(parents=True, exist_ok=True)
    txt = out_wav.with_suffix(".txt")
    txt.write_text(text, encoding="utf-8")
    env = {**os.environ, "BAS_TTS_VOICE": voice, "BAS_TTS_RATE": str(max(-10, min(10, rate))),
           "BAS_TTS_OUT": str(out_wav), "BAS_TTS_TEXT": str(txt)}
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS], env=env,
                       capture_output=True, text=True, timeout=120, creationflags=_FLAGS)
    if r.returncode != 0 or not out_wav.exists():
        raise RuntimeError(f"TTS failed: {r.stderr[-500:]}")
    return out_wav
