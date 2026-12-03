import asyncio
import json
import logging
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from filelock import FileLock, Timeout
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from sqlalchemy.exc import IntegrityError

from app.core.config import Settings
from app.database.session import Database
from app.llm.service import DeepSeekProvider, LLMService
from app.memory.service import MemoryService
from app.memory.derived import DerivedStores
from app.research.sources import ResearchSources
from app.research.service import ResearchService
from app.sandbox.runner import Sandbox
from app.development.workspace import Workspace
from app.tools.registry import ToolRegistry
from app.tools.builtins import register_tools
from app.orchestrator.manager import TaskManager
from app.scheduler.service import SchedulerService
from app.api.auth import router as auth_router
from app.api.routes import router


class JsonFormatter(logging.Formatter):
    def format(self, record):
        return json.dumps(
            {
                "level": record.levelname,
                "logger": record.name,
                "event": record.getMessage(),
                **{key: getattr(record, key) for key in ("task_id", "error_type") if hasattr(record, key)},
            }
        )


def migrate(settings):
    path = Path(__file__).resolve().parents[1]
    config = Config(str(path / "alembic.ini"))
    config.set_main_option("script_location", str(path / "migrations"))
    config.set_main_option("sqlalchemy.url", settings.database_url.replace("%", "%%"))
    command.upgrade(config, "head")


def create_app(settings=None, *, provider=None, migrate_database=True):
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app):
        settings.prepare()
        # Allow a previous owner's Windows file handles to finish closing during a restart.
        # A second backend must still fail: the SQLite scheduler and spending lock need one owner.
        lease = FileLock(str(settings.storage_dir / ".instance.lock"))
        try:
            lease.acquire(timeout=5)
        except Timeout:
            raise RuntimeError(
                "PAIS storage is in use by another backend or backup. "
                "Close the existing PAIS backend before starting another one, "
                "or use scripts/dev.ps1 backend to reuse the running server. "
                f"Storage: {settings.storage_dir}"
            ) from None
        db = None
        try:
            db = Database(settings.database_url)
            app.state.db = db
            if migrate_database:
                await asyncio.to_thread(migrate, settings)
            else:
                db.create_tables()
            adapter = provider or DeepSeekProvider(settings)
            app.state.llm = LLMService(db, settings, adapter)
            app.state.derived = DerivedStores(db, settings)
            app.state.memory = MemoryService(db, app.state.derived)
            app.state.sources = ResearchSources(settings)
            app.state.research = ResearchService(db, app.state.sources, app.state.llm)
            app.state.workspace = Workspace(db, settings.workspace_dir)
            app.state.sandbox = Sandbox(settings)
            app.state.registry = ToolRegistry(db)
            register_tools(app)
            async with AsyncSqliteSaver.from_conn_string(
                str(settings.storage_dir / "checkpoints.db")
            ) as saver:
                await saver.setup()
                app.state.checkpointer = saver
                app.state.manager = TaskManager(app, saver)
                app.state.manager.recover()
                scheduler = SchedulerService(app)
                app.state.scheduler = scheduler
                if settings.enable_scheduler:
                    scheduler.start()
                try:
                    yield
                finally:
                    scheduler.close()
                    await app.state.manager.close()
            await app.state.sources.close()
            if hasattr(adapter, "close"):
                await adapter.close()
            app.state.derived.close()
        finally:
            try:
                if db is not None:
                    db.close()
            finally:
                lease.release()

    app = FastAPI(
        title="PAIS",
        version="0.1.0",
        lifespan=lifespan,
        description="Local-first, authenticated personal intelligence with evidence and controlled execution",
    )
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-PAIS-CSRF", "Last-Event-ID"],
        expose_headers=["X-Task-ID"],
    )
    buckets = defaultdict(deque)

    @app.middleware("http")
    async def protection(request: Request, call_next):
        ip = request.client.host if request.client else "unknown"
        bucket_key = (
            ip,
            "auth" if request.url.path.startswith("/api/auth/") and request.method == "POST" else "general",
        )
        timestamp = time.monotonic()
        if len(buckets) > 10000:
            for key in list(buckets):
                if not buckets[key] or timestamp - buckets[key][-1] > 60:
                    del buckets[key]
        bucket = buckets[bucket_key]
        while bucket and timestamp - bucket[0] > 60:
            bucket.popleft()
        if len(bucket) >= (20 if bucket_key[1] == "auth" else 300):
            return JSONResponse(
                {"detail": "Rate limit exceeded"}, status_code=429, headers={"Retry-After": "60"}
            )
        bucket.append(timestamp)
        if request.method in {"POST", "PATCH", "PUT"}:
            chunks, size = [], 0
            async for chunk in request.stream():
                size += len(chunk)
                if size > 1_000_000:
                    return JSONResponse({"detail": "Request body exceeds limit"}, status_code=413)
                chunks.append(chunk)
            request._body = b"".join(chunks)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Cache-Control"] = (
            "no-store" if not request.url.path.endswith("/events") else "no-cache"
        )
        return response

    @app.exception_handler(ValueError)
    async def value_error(request, error):
        return JSONResponse({"detail": str(error)[:300]}, status_code=400)

    @app.exception_handler(IntegrityError)
    async def integrity_error(request, error):
        return JSONResponse({"detail": "Record conflicts with existing data"}, status_code=409)

    @app.get("/healthz", include_in_schema=False)
    def healthz():
        return {"status": "ok"}

    app.include_router(auth_router)
    app.include_router(router)
    return app


handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter())
logging.getLogger("pais").addHandler(handler)
logging.getLogger("pais").setLevel(logging.INFO)
app = create_app()
