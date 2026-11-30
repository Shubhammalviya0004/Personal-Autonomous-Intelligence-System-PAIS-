import asyncio
import logging
from datetime import datetime, timedelta, timezone
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy import select
from app.database.models import ScheduledJob, Task, now

logger = logging.getLogger("pais.scheduler")


class SchedulerService:
    def __init__(self, app):
        self.app = app
        self.scheduler = AsyncIOScheduler(timezone="UTC")
        self.scheduler.add_job(self.tick, "interval", seconds=30, max_instances=1, coalesce=True)
        self.scheduler.add_job(self.maintain, "interval", minutes=5, max_instances=1, coalesce=True)

    def start(self):
        self.scheduler.start()

    async def tick(self):
        app = self.app
        with app.state.db.session() as session:
            jobs = session.scalars(
                select(ScheduledJob)
                .where(ScheduledJob.enabled.is_(True), ScheduledJob.next_run_at <= now())
                .limit(20)
            ).all()
        for job in jobs:
            with app.state.db.session() as session:
                active = session.scalar(
                    select(Task).where(
                        Task.user_id == job.user_id,
                        Task.idempotency_key.startswith("schedule:" + job.id),
                        Task.status.in_(["queued", "running", "awaiting_approval"]),
                    )
                )
            if active:
                continue
            record, _ = app.state.manager.create(
                job.user_id, job.objective, "schedule:" + job.id + ":" + job.next_run_at, kind="scheduled"
            )
            with app.state.db.session() as session:
                stored = session.get(ScheduledJob, job.id)
                if stored:
                    stored.next_run_at = (
                        datetime.now(timezone.utc) + timedelta(minutes=job.interval_minutes)
                    ).isoformat()
            await app.state.manager.launch(record.id)

    async def maintain(self):
        try:
            await asyncio.to_thread(self.app.state.memory.maintain)
            await asyncio.to_thread(self.app.state.derived.sync)
        except Exception as error:
            logger.error("maintenance_failed", extra={"error_type": type(error).__name__})

    def close(self):
        if self.scheduler.running:
            self.scheduler.shutdown(wait=False)
