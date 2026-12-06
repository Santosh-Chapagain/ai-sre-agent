"""Inventory: product catalogue and stock, with a Redis cache in front of Postgres.

Cache-aside pattern: read Redis first; on a miss read Postgres and store the result in Redis
for 30 seconds. If Redis is down we fall back to Postgres, which keeps the shop working
but puts more load on the database: a classic incident chain.
"""

import json
from contextlib import asynccontextmanager

import redis.asyncio as redis
from fastapi import FastAPI
from fastapi.responses import JSONResponse, Response
from redis.exceptions import RedisError

from shoplite.common.app import create_app
from shoplite.common.config import settings
from shoplite.common.db import Database
from shoplite.common.log import get_logger
from shoplite.common.metrics import CACHE_REQUESTS
from shoplite.common.models import StockRequest

CACHE_TTL_S = 30

log = get_logger("shoplite.inventory")
db = Database()
cache = redis.from_url(
    settings.redis_url, socket_timeout=0.5, socket_connect_timeout=0.5, decode_responses=True
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await db.connect()
    log.info("service started")
    yield
    await cache.aclose()
    await db.close()


app = create_app(title="ShopLite Inventory", lifespan=lifespan)


def _cache_failed(operation: str, exc: RedisError) -> None:
    CACHE_REQUESTS.labels(settings.service_name, "error").inc()
    log.warning(
        "cache unavailable, falling back to database",
        operation=operation,
        error_type=type(exc).__name__,
        error=str(exc),
    )


async def cache_get(key: str) -> str | None:
    try:
        value = await cache.get(key)
    except RedisError as exc:
        _cache_failed("get", exc)
        return None
    CACHE_REQUESTS.labels(settings.service_name, "hit" if value is not None else "miss").inc()
    return value


async def cache_set(key: str, value: str) -> None:
    try:
        await cache.set(key, value, ex=CACHE_TTL_S)
    except RedisError as exc:
        _cache_failed("set", exc)


async def cache_delete(key: str) -> None:
    try:
        await cache.delete(key)
    except RedisError as exc:
        _cache_failed("delete", exc)


@app.get("/products")
async def list_products() -> Response:
    cached = await cache_get("products:all")
    if cached is not None:
        return Response(cached, media_type="application/json")
    rows = await db.fetch(
        "list_products", "SELECT id, name, price_cents, stock FROM products ORDER BY id LIMIT 100"
    )
    body = json.dumps([dict(r) for r in rows])
    await cache_set("products:all", body)
    return Response(body, media_type="application/json")


@app.get("/products/{product_id}")
async def get_product(product_id: int) -> Response:
    key = f"product:{product_id}"
    cached = await cache_get(key)
    if cached is not None:
        return Response(cached, media_type="application/json")
    row = await db.fetchrow(
        "get_product", "SELECT id, name, price_cents, stock FROM products WHERE id = $1", product_id
    )
    if row is None:
        return JSONResponse(status_code=404, content={"error": "product_not_found"})
    body = json.dumps(dict(row))
    await cache_set(key, body)
    return Response(body, media_type="application/json")


@app.post("/reserve")
async def reserve(req: StockRequest):
    # Atomic check-and-decrement: two concurrent buyers can never oversell the last item.
    row = await db.fetchrow(
        "reserve_stock",
        "UPDATE products SET stock = stock - $2 WHERE id = $1 AND stock >= $2 "
        "RETURNING price_cents, stock",
        req.product_id,
        req.quantity,
    )
    if row is None:
        exists = await db.fetchval("product_exists", "SELECT 1 FROM products WHERE id = $1", req.product_id)
        if exists is None:
            return JSONResponse(status_code=404, content={"error": "product_not_found"})
        return JSONResponse(status_code=409, content={"error": "out_of_stock"})
    await cache_delete(f"product:{req.product_id}")
    return {"product_id": req.product_id, "price_cents": row["price_cents"], "remaining_stock": row["stock"]}


@app.post("/release")
async def release(req: StockRequest):
    await db.execute(
        "release_stock", "UPDATE products SET stock = stock + $2 WHERE id = $1", req.product_id, req.quantity
    )
    await cache_delete(f"product:{req.product_id}")
    return {"released": True}
