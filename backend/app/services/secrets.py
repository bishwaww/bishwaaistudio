"""Secret storage encrypted with Windows DPAPI (CryptProtectData, current-user scope).

Secrets never leave the backend: the API returns only whether a secret is set plus its last 4 chars.
On non-Windows systems the value falls back to an environment variable only (nothing written to disk).
"""
from __future__ import annotations

import base64
import ctypes
import json
import os
import sys
from ctypes import wintypes

from ..config import settings

_FILE = settings.storage_dir / "secrets.dpapi.json"
_ENTROPY = b"bishwa-ai-studio"


class _Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _Blob:
    buf = ctypes.create_string_buffer(data, len(data))
    return _Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _crypt(data: bytes, protect: bool) -> bytes:
    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    out = _Blob()
    src, ent = _blob(data), _blob(_ENTROPY)
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    args = (ctypes.byref(src), None, ctypes.byref(ent), None, None, 0x01, ctypes.byref(out)) if protect else \
        (ctypes.byref(src), None, ctypes.byref(ent), None, None, 0x01, ctypes.byref(out))
    if not fn(*args):
        raise OSError("DPAPI call failed")
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(out.pbData)


def _load() -> dict:
    if _FILE.exists():
        return json.loads(_FILE.read_text(encoding="utf-8"))
    return {}


def set_secret(name: str, value: str | None) -> None:
    if sys.platform != "win32":
        raise RuntimeError("Encrypted secret storage is only available on Windows; use an environment variable")
    data = _load()
    if value:
        data[name] = base64.b64encode(_crypt(value.encode("utf-8"), True)).decode()
    else:
        data.pop(name, None)
    _FILE.parent.mkdir(parents=True, exist_ok=True)
    _FILE.write_text(json.dumps(data), encoding="utf-8")


def get_secret(name: str, env_fallback: str | None = None) -> str:
    if sys.platform == "win32":
        enc = _load().get(name)
        if enc:
            try:
                return _crypt(base64.b64decode(enc), False).decode("utf-8")
            except OSError:
                pass
    return os.environ.get(env_fallback or name, "") if env_fallback or name else ""


def describe(name: str, env_fallback: str | None = None) -> dict:
    v = get_secret(name, env_fallback)
    return {"set": bool(v), "hint": f"…{v[-4:]}" if len(v) >= 8 else ""}
