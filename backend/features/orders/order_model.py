from enum import Enum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

PositiveId = Annotated[int, Field(gt=0)]
CartQuantity = Annotated[int, Field(ge=1, le=20)]
DeliveryPreference = Annotated[
    Literal["home", "pickup"],
    Field(description="Order delivery preference: home delivery or in-store pickup."),
]


class PaymentMethod(str, Enum):
    cod = "cod"
    pickup = "pickup"


class AddCartItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: PositiveId
    quantity: CartQuantity


class UpdateCartItem(BaseModel):
    quantity: CartQuantity


class PlaceOrder(BaseModel):
    address_id: PositiveId | None = None
    payment_method: PaymentMethod
    delivery_preference: DeliveryPreference | None = None
    prescription_id: PositiveId | None = None

    @model_validator(mode="after")
    def require_delivery_address(self):
        effective_preference = self.delivery_preference or (
            "pickup" if self.payment_method == PaymentMethod.pickup else "home"
        )
        if effective_preference == "home" and self.address_id is None:
            raise ValueError("address_id is required for home delivery.")
        return self


class OrderStatus(str, Enum):
    pending = "pending"
    confirmed = "confirmed"
    processing = "processing"
    shipped = "shipped"
    delivered = "delivered"
    cancelled = "cancelled"


class UpdateOrderStatus(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: OrderStatus
