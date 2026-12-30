import asyncio
import time


class Token:
    def __init__(self, issue, clock=time.monotonic):
        self.issue = issue
        self.clock = clock
        self.lock = asyncio.Lock()
        self.value = None
        self.deadline = 0
        self.on_refresh = None

    def restore(self, value, expires):
        remaining = expires - time.time()
        if value and 0 < remaining <= 7200:
            self.value = value
            self.deadline = self.clock() + remaining

    async def get(self, rejected=None):
        async with self.lock:
            now = self.clock()
            if self.value and now < self.deadline and self.value != rejected:
                return self.value
            value, ttl = await self.issue()
            self.deadline = now + ttl - min(120, ttl * 0.15)
            self.value = value
            if self.on_refresh:
                self.on_refresh(value, time.time() + self.deadline - self.clock())
            return value
