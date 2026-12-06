"""Request bodies shared between services (Pydantic validates them automatically)."""

from pydantic import BaseModel, Field


class OrderRequest(BaseModel):
    product_id: int = Field(ge=1)
    quantity: int = Field(ge=1, le=10)


class StockRequest(BaseModel):
    product_id: int = Field(ge=1)
    quantity: int = Field(ge=1, le=10)


class ChargeRequest(BaseModel):
    order_id: int = Field(ge=1)
    amount_cents: int = Field(ge=1)
