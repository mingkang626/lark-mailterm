import asyncio
import time
from collections import defaultdict


class Limiter:
    # Pace requests instead of allowing bursts at minute boundaries.
    spacing = {
        "folders": 0.21,
        "list": 0.105,
        "batch": 0.105,
        "detail": 0.61,
        "users": 0.07,
        "members": 0.07,
        "auth": 1.0,
        "scopes": 0.21,
        "children": 0.21,
        "group": 0.21,
    }

    def __init__(self):
        self.gates = defaultdict(asyncio.Lock)
        self.next = defaultdict(float)
        self.pool = asyncio.Semaphore(6)

    def defer(self, key, seconds):
        self.next[key] = max(self.next[key], time.monotonic() + seconds)

    async def wait(self, key):
        async with self.gates[key]:
            while (delay := self.next[key] - time.monotonic()) > 0:
                await asyncio.sleep(delay)
            self.defer(key, self.spacing[key])
