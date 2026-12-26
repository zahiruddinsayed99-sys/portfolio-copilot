"""FastAPI entrypoint for portfolio-copilot (Port 8010)."""

from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.responses import FileResponse

from backend.app.api.audit import router as audit_router
from backend.app.api.dashboard import router as dashboard_router
from backend.app.api.simulator import router as simulator_router
from backend.app.config import REPO_ROOT, get_settings
from backend.app.db.seed_instruments import seed_instruments
from backend.app.db.session import get_session_factory, init_db

@asynccontextmanager
async def lifespan(_app: FastAPI):
    engine = init_db()
    SessionLocal = get_session_factory(engine)
    with SessionLocal() as session:
        seed_instruments(session)
    yield


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()
    app = FastAPI(
        title="portfolio-copilot",
        version="1.5.0",
        description="Standalone decision-support cockpit for hybrid Indian equity & ETF portfolios.",
        lifespan=lifespan,
    )
    app.include_router(audit_router)
    app.include_router(dashboard_router)
    app.include_router(simulator_router)

    @app.get("/", include_in_schema=False)
    def serve_frontend() -> FileResponse:
        return FileResponse(REPO_ROOT / "frontend" / "index.html")

    @app.get("/health")
    def health() -> dict[str, object]:
        return {
            "status": "ok",
            "app_env": settings.app_env,
            "api_port": settings.api_port,
        }

    return app


app = create_app()
