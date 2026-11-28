"""Git updates for the app's own repository (github.com/bishwaww/bishwaaistudio).

Only fixed git sub-commands with argument arrays; the user's commit message is passed as one argument.
"""
from __future__ import annotations

import shutil
import subprocess

from ..config import ROOT_DIR

_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0)
REMOTE_URL = "https://github.com/bishwaww/bishwaaistudio.git"


class GitError(Exception):
    pass


def _git(*args: str, timeout: int = 120) -> str:
    if not shutil.which("git"):
        raise GitError("git is not installed")
    r = subprocess.run(["git", *args], cwd=str(ROOT_DIR), capture_output=True, text=True, encoding="utf-8",
                       errors="replace", timeout=timeout, creationflags=_FLAGS)
    if r.returncode != 0:
        raise GitError((r.stderr or r.stdout).strip()[-1500:] or f"git {args[0]} failed")
    return r.stdout.strip()


def status(fetch: bool = False) -> dict:
    out: dict = {"repo": (ROOT_DIR / ".git").exists(), "remote": REMOTE_URL}
    if not out["repo"]:
        return out
    if fetch:
        try:
            _git("fetch", "--quiet", "origin", timeout=60)
            out["fetched"] = True
        except GitError as e:
            out["fetch_error"] = str(e)
    out["branch"] = _git("rev-parse", "--abbrev-ref", "HEAD")
    out["commit"] = _git("log", "-1", "--format=%h %s (%cr)")
    changes = [line for line in _git("status", "--porcelain").splitlines() if line.strip()]
    out["changed_files"] = len(changes)
    out["changes"] = changes[:50]
    try:
        counts = _git("rev-list", "--left-right", "--count", f"HEAD...origin/{out['branch']}").split()
        out["ahead"], out["behind"] = int(counts[0]), int(counts[1])
    except GitError:
        out["ahead"], out["behind"] = None, None
    return out


def pull() -> dict:
    before = _git("rev-parse", "HEAD")
    msg = _git("pull", "--ff-only", "origin", _git("rev-parse", "--abbrev-ref", "HEAD"), timeout=180)
    after = _git("rev-parse", "HEAD")
    changed = _git("diff", "--name-only", before, after).splitlines() if before != after else []
    return {"updated": before != after, "message": msg, "files": changed,
            "needs_frontend_build": any(f.startswith("frontend/") for f in changed),
            "needs_backend_deps": "backend/requirements.txt" in changed,
            "restart_required": before != after}


def publish(message: str) -> dict:
    message = (message or "").strip()[:500] or "Update Bishwa AI Studio"
    _git("add", "-A")
    staged = _git("diff", "--cached", "--name-only").splitlines()
    committed = False
    if staged:
        _git("commit", "-m", message)
        committed = True
    branch = _git("rev-parse", "--abbrev-ref", "HEAD")
    out = _git("push", "-u", "origin", branch, timeout=300)
    return {"committed": committed, "files": staged, "branch": branch, "push": out or "pushed"}
