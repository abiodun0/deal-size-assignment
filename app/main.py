from fastapi import FastAPI
from market_events_service.strategy import MarketEventsStrategy

app = FastAPI(
    title="Market Events Service",
    version="0.1.0",
)


@app.get("/api/v1/health")
async def health():
    return {"status": "ok"}

@app.get("tests")
async def tests():
    """Endpoint to test the market events strategy."""
    strategy = MarketEventsStrategy(providers=[])
    return await strategy.tests()
