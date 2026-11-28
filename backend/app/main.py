"""FastAPI app. Served by run.py on 127.0.0.1:8000 (API) and 127.0.0.1:3000 (built UI + API)."""
from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .api.routes import router
from .api.routes2 import router as router2
from .config import ROOT_DIR

app = FastAPI(title="Bishwa AI Studio", version="0.1.0")
app.add_middleware(CORSMiddleware,
                   allow_origins=["http://localhost:3000", "http://127.0.0.1:3000", "http://localhost:5173",
                                  "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])

_hits: dict[str, deque] = defaultdict(deque)
TRUSTED_ORIGINS = {"http://localhost:3000", "http://127.0.0.1:3000", "http://localhost:5173", "http://127.0.0.1:5173",
                   "http://localhost:8000", "http://127.0.0.1:8000"}


@app.middleware("http")
async def guard(request: Request, call_next):
    # Simple rate limit for mutating calls (local single-user app, but protects against runaway clients).
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        # CSRF guard: browsers always send Origin on cross-site writes. Only the studio's own UI may write.
        origin = request.headers.get("origin")
        if origin and origin not in TRUSTED_ORIGINS:
            return JSONResponse({"detail": "Forbidden origin"}, status_code=403)
        key = request.client.host if request.client else "?"
        q, now = _hits[key], time.monotonic()
        while q and now - q[0] > 60:
            q.popleft()
        if len(q) > 240:
            return JSONResponse({"detail": "Too many requests"}, status_code=429)
        q.append(now)
    try:
        return await call_next(request)
    except Exception as e:  # secure, structured error message
        return JSONResponse({"detail": f"Internal error: {type(e).__name__}"}, status_code=500)


app.include_router(router)
app.include_router(router2)

DIST = ROOT_DIR / "frontend" / "dist"
if (DIST / "assets").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
async def spa(path: str):
    f = (DIST / path).resolve()
    if path and f.is_file() and f.is_relative_to(DIST.resolve()):
        return FileResponse(f)
    idx = DIST / "index.html"
    if idx.exists():
        return FileResponse(idx)
    return JSONResponse({"detail": "Frontend not built. Run: cd frontend; npm run build"}, status_code=404)
