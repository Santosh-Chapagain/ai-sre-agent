"""Orders: coordinates a purchase across inventory and payments.

Flow for POST /orders:
  1. reserve stock in inventory   (404 unknown product, 409 out of stock)
  2. insert order row 'pending'
  3. charge the card in payments  (402 declined)
  4. mark order 'paid'
If a step after the reservation fails, the order is marked failed and the stock released.
This "undo on failure" is called a compensating action.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from shoplite.common.app import create_app
from shoplite.common.config import settings
from shoplite.common.db import Database
from shoplite.common.errors import DependencyError
from shoplite.common.http_client import ServiceClient
from shoplite.common.log import get_logger
from shoplite.common.models import OrderRequest

log = get_logger("shoplite.orders")
db = Database()
client = ServiceClient()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.connect()
    await client.start()
    log.info("service started", db_pool_size=settings.db_pool_size)
    yield
    await client.close()
    await db.close()


app = create_app(title="ShopLite Orders", lifespan=lifespan)


def order_total(price_cents: int, quantity: int) -> int:
    """Price of an order in cents.

    All versions live in one image, so a version check picks the release's code.

    v1.1.0 "Refactor order total calculation" adds a multi-item discount.
    BUG (on purpose, scenario 'bad-deploy'): the discount table has no entry for
    quantity 3, so every 3-item order raises KeyError and returns HTTP 500.
    """
    if settings.app_version == "1.1.0":
        discount_percent = {1: 0, 2: 5}[quantity]
        return price_cents * quantity * (100 - discount_percent) // 100
    return price_cents * quantity


async def record_audit(order_id: int) -> None:
    """v1.2.0 "Add order audit trail": re-read each finished order and log an audit line.

    BUG (on purpose, scenario 'db-connection-leak'): the connection is borrowed by hand
    instead of with `async with db.connection()`, and the early return for unpaid orders
    skips the release. Each declined payment (about 2% of orders) leaks one connection.
    After a few minutes all 10 pool connections are leaked and every order fails.
    """
    if settings.app_version != "1.2.0":
        return
    conn = await db.pool.acquire(timeout=2)
    row = await conn.fetchrow("SELECT status, amount_cents FROM orders WHERE id = $1", order_id)
    if row["status"] != "paid":
        return  # only paid orders are audited... but conn is never given back to the pool
    log.info("order audited", order_id=order_id, amount_cents=row["amount_cents"])
    await db.pool.release(conn)


async def release_stock(order: OrderRequest) -> None:
    """Best-effort compensation: give reserved stock back."""
    try:
        await client.request(
            "inventory", "POST", f"{settings.inventory_url}/release", json=order.model_dump()
        )
    except DependencyError as exc:
        log.warning("could not release reserved stock", product_id=order.product_id, reason=exc.reason)


@app.post("/orders", status_code=201)
async def create_order(order: OrderRequest):
    reserve = await client.request(
        "inventory", "POST", f"{settings.inventory_url}/reserve", json=order.model_dump()
    )
    if reserve.status_code == 404:
        return JSONResponse(status_code=404, content={"error": "product_not_found"})
    if reserve.status_code == 409:
        return JSONResponse(status_code=409, content={"error": "out_of_stock"})
    if reserve.status_code != 200:
        raise DependencyError("inventory", f"unexpected HTTP {reserve.status_code}", reserve.status_code)

    amount_cents = order_total(reserve.json()["price_cents"], order.quantity)
    order_id = await db.fetchval(
        "insert_order",
        "INSERT INTO orders (product_id, quantity, amount_cents, status) "
        "VALUES ($1, $2, $3, 'pending') RETURNING id",
        order.product_id,
        order.quantity,
        amount_cents,
    )

    try:
        charge = await client.request(
            "payments",
            "POST",
            f"{settings.payments_url}/charge",
            json={"order_id": order_id, "amount_cents": amount_cents},
        )
    except DependencyError:
        await db.execute("fail_order", "UPDATE orders SET status = 'failed' WHERE id = $1", order_id)
        await release_stock(order)
        raise

    if charge.status_code == 402:
        await db.execute(
            "decline_order", "UPDATE orders SET status = 'payment_declined' WHERE id = $1", order_id
        )
        await release_stock(order)
        await record_audit(order_id)
        log.info("payment declined", order_id=order_id, amount_cents=amount_cents)
        return JSONResponse(status_code=402, content={"order_id": order_id, "status": "payment_declined"})
    if charge.status_code != 200:
        raise DependencyError("payments", f"unexpected HTTP {charge.status_code}", charge.status_code)

    await db.execute(
        "mark_order_paid",
        "UPDATE orders SET status = 'paid', payment_id = $2 WHERE id = $1",
        order_id,
        charge.json()["payment_id"],
    )
    await record_audit(order_id)
    log.info("order created", order_id=order_id, amount_cents=amount_cents)
    return {"order_id": order_id, "status": "paid", "amount_cents": amount_cents}


@app.get("/orders/{order_id}")
async def get_order(order_id: int):
    row = await db.fetchrow(
        "get_order",
        "SELECT id, product_id, quantity, amount_cents, status, created_at FROM orders WHERE id = $1",
        order_id,
    )
    if row is None:
        return JSONResponse(status_code=404, content={"error": "order_not_found"})
    return dict(row)
