
from contextlib import asynccontextmanager
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.api.v1 import (
    admin,
    ai,
    analytics,
    applications,
    auth,
    notifications,
    opportunities,
    students,
)
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine
from app.core.errors import register_exception_handlers
from app.core.middleware import RequestIDMiddleware
from app.seed import seed_demo_data


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        seed_demo_data(db)
    finally:
        db.close()

    yield


def _find_static_dir() -> Path | None:
    env_dir = os.environ.get("STATIC_DIR")

    candidates = [
        Path(env_dir) if env_dir else None,
        Path(__file__).resolve().parents[1] / "static",
        Path(__file__).resolve().parents[3] / "frontend" / "dist",
    ]

    for c in candidates:
        if c and (c / "index.html").is_file():
            return c

    return None


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="RankWise API",
        version="0.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(RequestIDMiddleware)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["ETag", "X-Request-Id"],
    )

    register_exception_handlers(app)

    @app.get("/healthz")
    def healthz():
        return {"status": "ok"}

    @app.get("/readyz")
    def readyz():
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ready"}

    prefix = settings.api_prefix

    app.include_router(auth.router, prefix=prefix)
    app.include_router(students.router, prefix=prefix)
    app.include_router(opportunities.router, prefix=prefix)
    app.include_router(applications.router, prefix=prefix)
    app.include_router(ai.router, prefix=prefix)
    app.include_router(notifications.router, prefix=prefix)
    app.include_router(analytics.router, prefix=prefix)
    app.include_router(admin.router, prefix=prefix)

    static_dir = _find_static_dir()

    if static_dir:
        assets_dir = static_dir / "assets"

        if assets_dir.is_dir():
            app.mount(
                "/assets",
                StaticFiles(directory=assets_dir),
                name="assets",
            )

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa(full_path: str):
            target = (static_dir / full_path).resolve()

            if (
                full_path
                and str(target).startswith(str(static_dir.resolve()))
                and target.is_file()
            ):
                return FileResponse(target)

            return FileResponse(static_dir / "index.html")

    return app


app = create_app()
