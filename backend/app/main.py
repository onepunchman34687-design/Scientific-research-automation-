"""FastAPI application entrypoint."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .api import auth, datasets, events, reports, research, settings as settings_api
from .config import get_settings
from .database import init_db
from .workflow.runner import jsonable

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    logger.info("Database ready at %s", settings.database_url)
    logger.info("LLM mode: %s", "live " + settings.llm_model if settings.groq_api_key else "deterministic-rules")
    yield


app = FastAPI(
    title=settings.app_name,
    description=(
        "Multi-agent scientific research platform: literature retrieval, dataset analysis, hypothesis "
        "generation, statistical experimentation, independent critique and report generation, orchestrated "
        "with LangGraph."
    ),
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["Content-Disposition"],
)


@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    return response


app.include_router(auth.router)
app.include_router(research.router)
app.include_router(datasets.router)
app.include_router(reports.router)
app.include_router(events.router)
app.include_router(settings_api.router)


@app.get("/api/health", tags=["system"])
def health() -> dict:
    return {
        "status": "ok",
        "app": settings.app_name,
        "llm": {
            "provider": settings.llm_provider,
            "model": settings.llm_model,
            "mode": "live" if settings.groq_api_key else "deterministic-rules",
        },
        "revision_limit": settings.max_revision_cycles,
        "human_approval": settings.require_human_approval,
    }


@app.get("/", include_in_schema=False)
def root():
    return JSONResponse(
        {
            "app": settings.app_name,
            "docs": "/docs",
            "health": "/api/health",
            "integrity": "Statistics and citations are produced from real data and live APIs.",
        }
    )
