"""Single-process launcher: one API instance, one task worker, one scheduler.

Serves the same app on two localhost ports (8000 = API, 3000 = UI) without running the worker twice.
"""
from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).parent))

from app.config import settings  # noqa: E402
from app.database.models import init_db  # noqa: E402
from app.main import app  # noqa: E402
from app.orchestration.engine import worker  # noqa: E402
from app.orchestration.scheduler import scheduler_loop  # noqa: E402
from app.services.events import audit, bus  # noqa: E402
from app.services.knowledge import seed_defaults  # noqa: E402


def port_in_use(port: int) -> bool:
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex((settings.app_host, port)) == 0


async def main() -> None:
    busy = [p for p in (settings.app_port, settings.frontend_port) if port_in_use(p)]
    if busy:
        print(f"Port(s) {busy} already in use - BISHWA AI STUDIO (or another program) is already running.", flush=True)
        sys.exit(2)
    init_db()
    seed_defaults()
    bus.bind_loop(asyncio.get_running_loop())
    pid_file = settings.storage_dir / "app.pid"
    pid_file.write_text(str(os.getpid()))
    audit("system", "BISHWA AI STUDIO started")
    servers = [uvicorn.Server(uvicorn.Config(app, host=settings.app_host, port=p, lifespan="off",
                                             log_level="warning", access_log=False))
               for p in (settings.app_port, settings.frontend_port)]
    print(f"BISHWA AI STUDIO  UI: http://localhost:{settings.frontend_port}  API: http://{settings.app_host}:"
          f"{settings.app_port}", flush=True)
    try:
        bg = [asyncio.create_task(worker.run()), asyncio.create_task(scheduler_loop())]
        await asyncio.gather(*(s.serve() for s in servers))
        for s in servers:
            s.should_exit = True
        worker.stop()
        for t in bg:
            t.cancel()
    finally:
        if pid_file.exists() and pid_file.read_text().strip() == str(os.getpid()):
            pid_file.unlink(missing_ok=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
