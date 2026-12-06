"""Load generator: synthetic customers so the system always produces metrics and logs.

Traffic mix: 60% browse products, 30% place an order, 10% look up an earlier order.
Arrivals follow a Poisson process (random gaps averaging 1/RPS seconds), which looks far
more like real users than a perfectly regular tick.

Run: python -m shoplite.loadgen   (env: TARGET_URL, RPS)
"""

import asyncio
import os
import random
import time
from collections import Counter, deque

import httpx

from shoplite.common.log import get_logger, setup_logging

TARGET_URL = os.getenv("TARGET_URL", "http://localhost:8000")
RPS = float(os.getenv("RPS", "5"))
MAX_IN_FLIGHT = 200  # stop piling up requests if the shop becomes very slow
REPORT_EVERY_S = 30
PRODUCT_IDS = list(range(1, 51))

log = get_logger("shoplite.loadgen")


async def one_request(client: httpx.AsyncClient, stats: Counter, recent_orders: deque) -> None:
    roll = random.random()
    try:
        if roll < 0.3:
            response = await client.get("/api/products")
        elif roll < 0.6:
            response = await client.get(f"/api/products/{random.choice(PRODUCT_IDS)}")
        elif roll < 0.9:
            response = await client.post(
                "/api/orders",
                json={"product_id": random.choice(PRODUCT_IDS), "quantity": random.randint(1, 3)},
            )
            if response.status_code == 201:
                recent_orders.append(response.json()["order_id"])
        elif recent_orders:
            response = await client.get(f"/api/orders/{random.choice(recent_orders)}")
        else:
            return
        stats[f"http_{response.status_code}"] += 1
    except httpx.HTTPError as exc:
        stats[f"client_{type(exc).__name__}"] += 1


async def main() -> None:
    setup_logging()
    stats: Counter = Counter()
    recent_orders: deque = deque(maxlen=500)
    in_flight: set[asyncio.Task] = set()
    log.info("load generator started", target=TARGET_URL, rps=RPS)

    async with httpx.AsyncClient(base_url=TARGET_URL, timeout=10) as client:
        last_report = time.monotonic()
        while True:
            if len(in_flight) < MAX_IN_FLIGHT:
                task = asyncio.create_task(one_request(client, stats, recent_orders))
                in_flight.add(task)
                task.add_done_callback(in_flight.discard)
            else:
                stats["skipped_backpressure"] += 1

            await asyncio.sleep(random.expovariate(RPS))

            if time.monotonic() - last_report >= REPORT_EVERY_S:
                log.info("traffic summary", in_flight=len(in_flight), **dict(stats))
                stats.clear()
                last_report = time.monotonic()


if __name__ == "__main__":
    asyncio.run(main())
