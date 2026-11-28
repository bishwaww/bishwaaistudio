"""Persisted content-calendar scheduler.

Jobs only run while the app (and laptop) is on. On startup, jobs whose time passed while the
app was off are marked `missed` (recovery rule: never auto-run stale work; user can click Run).
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from ..database.models import ScheduledJob, SessionLocal
from ..services.events import audit

GRACE = timedelta(minutes=10)


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _next(d: datetime, rec: str) -> datetime | None:
    return {"daily": d + timedelta(days=1), "weekly": d + timedelta(weeks=1),
            "monthly": d + timedelta(days=30)}.get(rec)


def run_job(sid: int) -> int:
    from ..api.routes import create_project_row
    from ..api.schemas import ProjectIn
    from .engine import start_pipeline
    with SessionLocal() as db:
        s = db.get(ScheduledJob, sid)
        tpl = {"name": s.title, "brand_id": s.brand_id, **(s.project_template or {})}
        pid = create_project_row(ProjectIn(**tpl))
        s.project_id = pid
        nxt = _next(_aware(s.run_at), s.recurrence)
        if nxt:
            s.run_at, s.status = nxt, "scheduled"
        else:
            s.status = "done"
        db.commit()
    start_pipeline(pid)
    audit("schedule", f"Scheduled job '{s.title}' started project {pid}", project_id=pid)
    return pid


def mark_missed() -> None:
    now = datetime.now(timezone.utc)
    with SessionLocal() as db:
        n = 0
        for s in db.scalars(select(ScheduledJob).where(ScheduledJob.status == "scheduled")):
            if _aware(s.run_at) < now - GRACE:
                s.status = "missed"
                n += 1
        db.commit()
    if n:
        audit("schedule", f"{n} scheduled job(s) were missed while the app was offline; run them manually.")


async def scheduler_loop() -> None:
    mark_missed()
    while True:
        await asyncio.sleep(30)
        now = datetime.now(timezone.utc)
        try:
            with SessionLocal() as db:
                due = [s.id for s in db.scalars(select(ScheduledJob).where(ScheduledJob.status == "scheduled"))
                       if _aware(s.run_at) <= now]
            for sid in due:
                run_job(sid)
        except Exception as e:  # noqa: BLE001
            audit("error", f"Scheduler error: {e}")
