from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Annotated, Any

from pydantic import BaseModel, Field, model_validator

from shared.schemas import PositiveId, StrictModel

CartQuantity = Annotated[int, Field(ge=1, le=20)]


class DeliveryPreference(str, Enum):
    home = "home"
    pickup = "pickup"


class PaymentMethod(str, Enum):
    cod = "cod"
    online = "online"


class OrderStatus(str, Enum):
    pending = "pending"
    confirmed = "confirmed"
    processing = "processing"
    shipped = "shipped"
    delivered = "delivered"
    cancelled = "cancelled"


class AddCartItem(StrictModel):
    product_id: PositiveId
    quantity: CartQuantity


class UpdateCartItem(StrictModel):
    quantity: CartQuantity


class PlaceOrder(StrictModel):
    address_id: PositiveId | None = None
    payment_method: PaymentMethod
    delivery_preference: DeliveryPreference = DeliveryPreference.home
    prescription_id: PositiveId | None = None

    @model_validator(mode="after")
    def require_delivery_address(self):
        if self.delivery_preference == DeliveryPreference.home and self.address_id is None:
            raise ValueError("address_id is required for home delivery.")
        return self


class UpdateOrderStatus(StrictModel):
    status: OrderStatus


class CartItemRecord(BaseModel):
    id: int
    user_id: int
    product_id: int
    quantity: int


class AddCartItemOut(BaseModel):
    message: str
    cart_item: CartItemRecord


class CartItemOut(BaseModel):
    product_id: int
    name: str
    strength: str | None = None
    pack_size: str | None = None
    img_url: str | None = None
    quantity: int
    price: Decimal
    line_total: Decimal


class CartOut(BaseModel):
    items: list[CartItemOut]
    total: Decimal


class PlaceOrderOut(BaseModel):
    order_id: int
    total: Decimal


class OrderSummaryOut(BaseModel):
    id: int
    status: OrderStatus
    total: Decimal
    payment_method: str
    created_at: datetime


class OrderListOut(BaseModel):
    items: list[OrderSummaryOut]
    page: int
    page_size: int
    total: int


class OrderItemOut(BaseModel):
    name: str
    batch_no: str
    quantity: int
    unit_price: Decimal
    mrp: Decimal
    discount_percent: Decimal


class OrderDetailOut(BaseModel):
    id: int
    status: OrderStatus
    address: dict[str, Any]
    total: Decimal
    payment_method: str
    created_at: datetime
    items: list[OrderItemOut]


class OrderStatusChangeOut(BaseModel):
    message: str
    order_id: int
    status: OrderStatus


class DashboardStatsOut(BaseModel):
    today_orders: int
    pending_orders: int
    revenue: Decimal
    total_products: int
    active_products: int


class AdminOrderSummaryOut(BaseModel):
    id: int
    status: OrderStatus
    total: Decimal
    payment_method: str
    created_at: datetime
    customer: str | None


class AdminOrderListOut(BaseModel):
    items: list[AdminOrderSummaryOut]
    page: int
    page_size: int
    total: int


class AdminOrderItemOut(BaseModel):
    name: str
    strength: str | None = None
    pack_size: str | None = None
    batch_no: str
    quantity: int
    unit_price: Decimal
    mrp: Decimal
    discount_percent: Decimal
    line_total: Decimal


class AdminOrderDetailOut(BaseModel):
    id: int
    status: OrderStatus
    address: dict[str, Any]
    total: Decimal
    payment_method: str
    created_at: datetime
    customer: str | None
    customer_phone: str | None
    customer_email: str
    items: list[AdminOrderItemOut]
