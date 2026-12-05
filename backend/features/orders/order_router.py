from fastapi import APIRouter, Depends, HTTPException, Path, status, Query
from features.auth.auth_repo import get_current_user, require_admin
from database import get_db
from features.products.repository_reads import ReadProductOperation
from features.orders.order_repo import (
    AddressNotFound,
    EmptyCart,
    InvalidPrescription,
    MissingBatchPrice,
    OrderRepository,
    OutOfStock,
    PrescriptionRequired,
)
from features.orders.order_model import AddCartItem, OrderStatus, PlaceOrder, UpdateOrderStatus


router = APIRouter(prefix="/orders", tags=["orders"])


@router.post("/items", status_code=status.HTTP_201_CREATED)
def add_cart_item(
    item: AddCartItem,
    user=Depends(get_current_user),
    conn=Depends(get_db),
):
    repository = OrderRepository(conn)
    user_id = repository.get_user_id(user["sub"])
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user no longer exists.",
        )

    result = repository.add_cart_item(user_id, item.product_id, item.quantity)
    if "error" in result:
        raise HTTPException(
            status_code=result["status_code"],
            detail=result["error"],
        )
    return {"message": "Cart item added successfully", "cart_item": result}


@router.delete("/items/{product_id}")
def delete_cart_item(
    product_id: int = Path(gt=0),
    user=Depends(get_current_user),
    conn=Depends(get_db),
):
    repository = OrderRepository(conn)
    user_id = repository.get_user_id(user["sub"])
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user no longer exists.",
        )

    result = repository.delete_cart_item(user_id, product_id)

    if "error" in result:
        raise HTTPException(
            status_code=result["status_code"],
            detail=result["error"],
        )
    return {"message": "Cart item removed successfully"}


@router.get("/items")
def get_cart_items(
    user=Depends(get_current_user),
    conn=Depends(get_db),
):
    try:
        repository = OrderRepository(conn)
        user_id = repository.get_user_id(user["sub"])
        if user_id is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Authenticated user no longer exists.",
            )
        result = repository.get_cart_items(user_id)
    except OutOfStock as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Not enough stock for {e.product_name}",
        )
    except MissingBatchPrice as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Batch price is not set for {e.product_name}",
        )

    if "error" in result:
        raise HTTPException(
            status_code=result["status_code"],
            detail=result["error"],
        )
    return result



@router.post("", status_code=201)
def place_order(order: PlaceOrder,user=Depends(get_current_user),conn=Depends(get_db),):
    repository = OrderRepository(conn)
    user_id = repository.get_user_id(user["sub"])
    if user_id is None:
        raise HTTPException(status_code=401, detail="Authenticated user no longer exists.")

    try:
        return repository.place_order(
            user_id=user_id,
            address_id=order.address_id,
            payment_method=order.payment_method.value,
            delivery_preference=order.delivery_preference,
            prescription_id=order.prescription_id,
        )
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
        raise HTTPException(status_code=400, detail="Prescription does not exist or is not approved",)


@router.get("")
@router.get("/account/orders")
def my_orders(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user=Depends(get_current_user),
    conn=Depends(get_db),
):
    repository = OrderRepository(conn)
    user_id = repository.get_user_id(user["sub"])
    if user_id is None:
        raise HTTPException(status_code=401, detail="Authenticated user no longer exists.")

    return repository.list_orders(user_id, page, page_size)


@router.get("/{order_id}")
def get_order(
    order_id: int,
    user=Depends(get_current_user),
    conn=Depends(get_db),
):
    repository = OrderRepository(conn)
    user_id = repository.get_user_id(user["sub"])
    if user_id is None:
        raise HTTPException(status_code=401, detail="Authenticated user no longer exists.")

    order = repository.get_order(order_id, user_id)

    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@router.post("/{order_id}/cancel")
def cancel_order(
    order_id: int = Path(gt=0),
    user=Depends(get_current_user),
    conn=Depends(get_db),
):
    repository = OrderRepository(conn)
    user_id = repository.get_user_id(user["sub"])
    if user_id is None:
        raise HTTPException(status_code=401, detail="Authenticated user no longer exists.")

    result = repository.cancel_order(order_id, user_id)

    if "error" in result:
        raise HTTPException(status_code=result["status_code"], detail=result["error"])
    return {"message": "Order cancelled successfully", "order_id": order_id, "status": "cancelled"}


# ---------- Admin dashboard ----------
# Second router in this file (different prefix + admin-only). Include it in main.py too.
admin_router = APIRouter(
    prefix="/admin",
    tags=["admin-orders"],
    dependencies=[Depends(require_admin)],
)


@admin_router.get("/dashboard")
def dashboard(conn=Depends(get_db)):
    stats = OrderRepository(conn).get_dashboard_stats()
    counts = ReadProductOperation(conn).get_counts()

    return {**stats, **counts}


@admin_router.get("/orders")
def admin_list_orders(
    status_filter: OrderStatus | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    conn=Depends(get_db),
):
    return OrderRepository(conn).list_all_orders(
        status_filter.value if status_filter else None, page, page_size
    )


@admin_router.get("/orders/{order_id}")
def admin_get_order(
    order_id: int = Path(gt=0),
    conn=Depends(get_db),
):
    order = OrderRepository(conn).get_order_admin(order_id)

    if order is None:
        raise HTTPException(status_code=404, detail="Order not found")
    return order


@admin_router.patch("/orders/{order_id}/status")
def update_order_status(
    body: UpdateOrderStatus,
    order_id: int = Path(gt=0),
    conn=Depends(get_db),
):
    result = OrderRepository(conn).update_order_status(order_id, body.status.value)

    if "error" in result:
        raise HTTPException(status_code=result["status_code"], detail=result["error"])
    return {"message": "Order status updated", "order_id": order_id, "status": result["status"]}
