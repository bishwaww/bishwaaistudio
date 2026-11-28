"""In-process event bus feeding Server-Sent Events to the UI, plus audit logging."""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from typing import Any

from ..database.models import AuditLog, SessionLocal


class EventBus:
    def __init__(self) -> None:
        self._subscribers: set[asyncio.Queue] = set()
        self._loop: asyncio.AbstractEventLoop | None = None

    def bind_loop(self, loop: asyncio.AbstractEventLoop) -> None:
        self._loop = loop

    def subscribe(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=500)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue) -> None:
        self._subscribers.discard(q)

    def _deliver(self, payload: str) -> None:
        for q in list(self._subscribers):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass  # slow client; drop rather than grow memory

    def publish(self, kind: str, data: dict[str, Any]) -> None:
        payload = json.dumps({"kind": kind, "data": data, "ts": datetime.now(timezone.utc).isoformat()},
                             default=str)
        if self._loop is None:
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is self._loop:
            self._deliver(payload)
        else:
            self._loop.call_soon_threadsafe(self._deliver, payload)


bus = EventBus()


def audit(kind: str, message: str, agent: str = "", project_id: int | None = None,
          data: dict | None = None, publish: bool = True) -> None:
    with SessionLocal() as db:
        db.add(AuditLog(kind=kind, agent=agent, project_id=project_id, message=message, data=data or {}))
        db.commit()
    if publish:
        bus.publish("log", {"kind": kind, "agent": agent, "project_id": project_id, "message": message})
