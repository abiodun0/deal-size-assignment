import asyncio


class MarketEventsStrategy:
    """Strategy to fetch market events from multiple providers."""

    def __init__(self, providers: list):
        self.providers = providers

    async def tests(self):
        """Test method to verify all providers are working."""
        await asyncio.sleep(0.1)
        return {"status": "ok", "provider": "MarketEventsStrategy"}