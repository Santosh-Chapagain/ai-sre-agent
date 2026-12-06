"""Runtime settings, read once from environment variables.

All services run from the same image; SERVICE_NAME tells this process which one it is.
Config through environment variables is the "12-factor app" convention: the same image
runs anywhere, only the environment changes.
"""

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    service_name: str = os.getenv("SERVICE_NAME", "unknown")
    app_version: str = os.getenv("APP_VERSION", "1.0.0")
    database_url: str = os.getenv(
        "DATABASE_URL", "postgresql://shoplite:shoplite@localhost:5432/shoplite"
    )
    db_pool_size: int = int(os.getenv("DB_POOL_SIZE", "10"))
    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    orders_url: str = os.getenv("ORDERS_URL", "http://localhost:8001")
    payments_url: str = os.getenv("PAYMENTS_URL", "http://localhost:8002")
    inventory_url: str = os.getenv("INVENTORY_URL", "http://localhost:8003")
    http_timeout_s: float = float(os.getenv("HTTP_TIMEOUT_S", "3"))


settings = Settings()
