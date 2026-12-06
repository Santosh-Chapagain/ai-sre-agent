"""Payments: pretends to charge a card through an external payment provider.

2% of charges are declined on purpose. Real systems always have some "normal" failures;
the agent must learn that a 402 decline is business-as-usual, not an incident.
"""

import asyncio
import random
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from shoplite.common.app import create_app
from shoplite.common.db import Database
from shoplite.common.log import get_logger
from shoplite.common.models import ChargeRequest

DECLINE_RATE = 0.02

log = get_logger("shoplite.payments")
db = Database()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.connect()
    log.info("service started")
    yield
    await db.close()


app = create_app(title="ShopLite Payments", lifespan=lifespan)


@app.post("/charge")
async def charge(req: ChargeRequest):
    await asyncio.sleep(random.uniform(0.02, 0.08))  # simulated card-network round trip

    if random.random() < DECLINE_RATE:
        await db.execute(
            "insert_payment",
            "INSERT INTO payments (order_id, amount_cents, status) VALUES ($1, $2, 'declined')",
            req.order_id,
            req.amount_cents,
        )
        return JSONResponse(status_code=402, content={"status": "declined"})

    payment_id = await db.fetchval(
        "insert_payment",
        "INSERT INTO payments (order_id, amount_cents, status) VALUES ($1, $2, 'captured') RETURNING id",
        req.order_id,
        req.amount_cents,
    )
    return {"payment_id": payment_id, "status": "captured"}
