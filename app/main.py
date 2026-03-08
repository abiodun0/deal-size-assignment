from fastapi import FastAPI
from fastapi.concurrency import asynccontextmanager
from market_events_service.strategy import MarketEventsStrategy

from redis import asyncio as aioredis

from app.config import settings
from app.db import init_db, engine
from app.routers.events import router as events_router

@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup: init DB. Shutdown: close connections."""
    await init_db()
    yield
    await engine.dispose()


app = FastAPI(
    title="Market Events Service",
    version="0.1.0",
    lifespan=lifespan,
)

app.include_router(events_router)

@app.get("/api/v1/health")
async def health():
    """Service health with Redis and DB status."""
    status = {"status": "ok", "redis": "unknown", "database": "unknown"}

    try:
        async with aioredis.from_url(settings.redis_url) as client:
            await client.ping()
        status["redis"] = "ok"
    except Exception as e:
        status["redis"] = f"error: {e}"

    try:
        from sqlalchemy import text
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        status["database"] = "ok"
    except Exception as e:
        status["database"] = f"error: {e}"

    return status

@app.get("tests")
async def tests():
    """Endpoint to test the market events strategy."""
    strategy = MarketEventsStrategy(providers=[])
    return await strategy.tests()
