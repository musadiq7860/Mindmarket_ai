import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app import models  # noqa: F401
from backend.app.api.routes import router
from backend.app.config import get_settings
from backend.app.database import Base, engine
from backend.app.market_data.collector import run_market_data_collector

settings = get_settings()
logging.basicConfig(level=settings.log_level.upper())
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI):
    if settings.environment == "development":
        Base.metadata.create_all(bind=engine)
        logger.info("Development database schema is ready")
    if settings.market_data_provider != "disabled" and not (
        settings.market_data_license_confirmed
        or (settings.market_data_provider == "kraken_spot" and settings.market_data_research_only)
    ):
        logger.warning("Market-data ingestion is blocked until provider rights are confirmed")
    collector_task = None
    if settings.market_data_provider != "disabled" and (
        settings.market_data_license_confirmed
        or (settings.market_data_provider == "kraken_spot" and settings.market_data_research_only)
    ):
        collector_task = asyncio.create_task(
            run_market_data_collector(settings),
            name="market-data-collector",
        )
    try:
        yield
    finally:
        if collector_task is not None:
            collector_task.cancel()
            with suppress(asyncio.CancelledError):
                await collector_task


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
app.include_router(router, prefix=settings.api_prefix)


@app.get("/")
def root():
    return {"name": settings.app_name, "docs": "/docs", "health": f"{settings.api_prefix}/health"}
