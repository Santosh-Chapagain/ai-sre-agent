"""Gateway: the only public entry point. Routes customer requests to internal services.

Real companies put an API gateway in front so clients never talk to internal services
directly. For incident response it is the place where customers *feel* the problem,
so alerts usually fire here first, even when the cause is deeper.
"""

from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI
from fastapi.responses import Response

from shoplite.common.app import create_app
from shoplite.common.config import settings
from shoplite.common.http_client import ServiceClient
from shoplite.common.log import get_logger
from shoplite.common.models import OrderRequest

log = get_logger("shoplite.gateway")
client = ServiceClient()


@asynccontextmanager
async def lifespan(app: FastAPI):
    await client.start()
    log.info("service started")
    yield
    await client.close()


app = create_app(title="ShopLite Gateway", lifespan=lifespan)


def relay(upstream: httpx.Response) -> Response:
    """Pass the internal service's answer back to the customer unchanged."""
    return Response(
        content=upstream.content,
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type", "application/json"),
    )


@app.get("/api/products")
async def list_products() -> Response:
    return relay(await client.request("inventory", "GET", f"{settings.inventory_url}/products"))


@app.get("/api/products/{product_id}")
async def get_product(product_id: int) -> Response:
    return relay(
        await client.request("inventory", "GET", f"{settings.inventory_url}/products/{product_id}")
    )


@app.post("/api/orders")
async def create_order(order: OrderRequest) -> Response:
    return relay(
        await client.request("orders", "POST", f"{settings.orders_url}/orders", json=order.model_dump())
    )


@app.get("/api/orders/{order_id}")
async def get_order(order_id: int) -> Response:
    return relay(await client.request("orders", "GET", f"{settings.orders_url}/orders/{order_id}"))
