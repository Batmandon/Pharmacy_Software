from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status

from features.auth.auth_repo import require_admin
from features.orders.order_model import (
    AddCartItem,
    AddCartItemOut,
    AdminOrderDetailOut,
    AdminOrderListOut,
    CartOut,
    DashboardStatsOut,
    OrderDetailOut,
    OrderListOut,
    OrderStatus,
    OrderStatusChangeOut,
    PlaceOrder,
    PlaceOrderOut,
    UpdateOrderStatus,
)
from features.orders.order_repo import (
    AddressNotFound,
    EmptyCart,
    InvalidPrescription,
    MissingBatchPrice,
    OrderRepository,
    OutOfStock,
    PrescriptionRequired,
)
from features.products.repository_reads import ReadProductOperation
from shared.deps import CurrentUser, CurrentUserId, DbConn, PaginationDep, PositivePathId, get_verified_user_id, unwrap_result
from shared.notifications import get_order_customer_email, notify_order_placed, notify_order_status_changed
from shared.schemas import MessageResponse

router = APIRouter(prefix="/orders", tags=["orders"], dependencies=[Depends(get_verified_user_id)])
OrderRepoDep = Annotated[OrderRepository, Depends()]


@router.post("/items", status_code=status.HTTP_201_CREATED, response_model=AddCartItemOut)
def add_cart_item(item: AddCartItem, user_id: CurrentUserId, repo: OrderRepoDep):
    result = unwrap_result(repo.add_cart_item(user_id, item.product_id, item.quantity))
    return {"message": "Cart item added successfully", "cart_item": result}


@router.delete("/items/{product_id}", response_model=MessageResponse)
def delete_cart_item(product_id: PositivePathId, user_id: CurrentUserId, repo: OrderRepoDep):
    unwrap_result(repo.delete_cart_item(user_id, product_id))
    return {"message": "Cart item removed successfully"}


@router.get("/items", response_model=CartOut)
def get_cart_items(user_id: CurrentUserId, repo: OrderRepoDep):
    try:
        result = repo.get_cart_items(user_id)
    except OutOfStock as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Not enough stock for {e.product_name}")
    except MissingBatchPrice as e:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Batch price is not set for {e.product_name}")

    return unwrap_result(result)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=PlaceOrderOut)
def place_order(order: PlaceOrder, background_tasks: BackgroundTasks, user: CurrentUser, user_id: CurrentUserId, repo: OrderRepoDep):
    # Order place karne ke baad background me customer aur admin ko confirmation email bhejta hai.
    try:
        result = repo.place_order(
            user_id=user_id,
            address_id=order.address_id,
            payment_method=order.payment_method.value,
            delivery_preference=order.delivery_preference.value if order.delivery_preference else None,
            prescription_id=order.prescription_id,
        )
        background_tasks.add_task(notify_order_placed, user["sub"], result["order_id"], result["total"], order.payment_method.value)
        return result
    except AddressNotFound:
        raise HTTPException(status_code=404, detail="Address not found")
    except EmptyCart:
        raise HTTPException(status_code=400, detail="Cart is empty")
    except OutOfStock as e:
        raise HTTPException(status_code=409, detail=f"Not enough stock for {e.product_name}")
    except MissingBatchPrice as e:
        raise HTTPException(status_code=409, detail=f"Batch price is not set for {e.product_name}")
    except PrescriptionRequired as e:
        raise HTTPException(status_code=400, detail=f"Prescription required for {e.product_name}")
    except InvalidPrescription:
        raise HTTPException(status_code=400, detail="Prescription does not exist or is not approved")


@router.get("", response_model=OrderListOut)
@router.get("/account/orders", response_model=OrderListOut)
def my_orders(pagination: PaginationDep, user_id: CurrentUserId, repo: OrderRepoDep):
    return repo.list_orders(user_id, pagination=pagination)


@router.get("/{order_id}", response_model=OrderDetailOut)
def get_order(order_id: PositivePathId, user_id: CurrentUserId, repo: OrderRepoDep):
    order = repo.get_order(order_id, user_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@router.post("/{order_id}/cancel", response_model=OrderStatusChangeOut)
def cancel_order(order_id: PositivePathId, user_id: CurrentUserId, repo: OrderRepoDep):
    unwrap_result(repo.cancel_order(order_id, user_id))
    return {"message": "Order cancelled successfully", "order_id": order_id, "status": OrderStatus.cancelled}


# ---------- Admin dashboard ----------
# Second router in this file (different prefix + admin-only). Include it in main.py too.
admin_router = APIRouter(prefix="/admin", tags=["admin-orders"], dependencies=[Depends(require_admin)])


@admin_router.get("/dashboard", response_model=DashboardStatsOut)
def dashboard(repo: OrderRepoDep, conn: DbConn):
    stats = repo.get_dashboard_stats()
    counts = ReadProductOperation(conn).get_counts()
    return {**stats, **counts}


@admin_router.get("/orders", response_model=AdminOrderListOut)
def admin_list_orders(pagination: PaginationDep, repo: OrderRepoDep, status_filter: OrderStatus | None = Query(None, alias="status")):
    return repo.list_all_orders(status_filter.value if status_filter else None, pagination=pagination)


@admin_router.get("/orders/{order_id}", response_model=AdminOrderDetailOut)
def admin_get_order(order_id: PositivePathId, repo: OrderRepoDep):
    order = repo.get_order_admin(order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@admin_router.patch("/orders/{order_id}/status", response_model=OrderStatusChangeOut)
def update_order_status(body: UpdateOrderStatus, order_id: PositivePathId, background_tasks: BackgroundTasks, repo: OrderRepoDep):
    # Admin status update ke baad customer ko background me status email bhejta hai.
    result = unwrap_result(repo.update_order_status(order_id, body.status.value))
    customer_email = get_order_customer_email(repo.conn, order_id)
    background_tasks.add_task(notify_order_status_changed, customer_email, order_id, result["status"])
    return {"message": "Order status updated", "order_id": order_id, "status": result["status"]}
