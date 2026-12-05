from pathlib import Path
from typing import Annotated, Literal
from uuid import uuid4

import psycopg
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Path as PathParameter,
    Query,
    Response,
    UploadFile,
    status,
)
from pydantic import ValidationError

from database import get_db
from features.auth.auth_repo import get_current_user, require_admin
from features.orders.order_repo import (
    AddressNotFound,
    MissingBatchPrice,
    OutOfStock,
)
from features.orders.prescription_model import (
    AdminPrescriptionResponse,
    AdminPrescriptionReview,
    ConfirmPrescriptionOrder,
    CustomerPrescription,
    MAX_PRESCRIPTION_SIZE,
)
from features.orders.prescription_repo import PrescriptionRepository
from features.orders.storage_service import (
    StorageError,
    delete_prescription_file,
    fetch_prescription_file,
    upload_prescription_file,
)

router = APIRouter(prefix="/prescriptions", tags=["prescriptions"])
admin_router = APIRouter(
    prefix="/admin",
    tags=["admin-prescriptions"],
    dependencies=[Depends(require_admin)],
)


@router.post("", status_code=status.HTTP_201_CREATED)
async def upload_prescription(
    patient_name: Annotated[str, Form(min_length=1, max_length=100)],
    contact_number: Annotated[str, Form(min_length=10, max_length=15)],
    notes: Annotated[str | None, Form(max_length=500)] = None,
    image: UploadFile = File(...),
    user=Depends(get_current_user),
    conn=Depends(get_db),
):
    clean_patient_name = patient_name.strip()
    clean_contact = contact_number.strip()
    clean_notes = notes.strip() if notes is not None else None
    if clean_notes == "":
        clean_notes = None

    if not clean_patient_name:
        raise HTTPException(status_code=422, detail="patient_name cannot be blank")
    if len(clean_contact) < 10:
        raise HTTPException(
            status_code=422,
            detail="contact_number must be at least 10 characters",
        )

    repository = PrescriptionRepository(conn)
    user_id, _ = repository.get_user_identity(user["sub"])
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user no longer exists.",
        )

    try:
        CustomerPrescription(image=image)
    except ValidationError as exc:
        raise HTTPException(
            status_code=422,
            detail=exc.errors(include_input=False, include_context=False),
        ) from exc

    content = await image.read(MAX_PRESCRIPTION_SIZE + 1)
    if len(content) > MAX_PRESCRIPTION_SIZE:
        raise HTTPException(
            status_code=413,
            detail="Prescription image must not exceed 5 MB",
        )

    try:
        CustomerPrescription.validate_image_content(content, image.filename or "")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    extension = Path(image.filename or "").suffix.lower()
    file_name = f"{uuid4().hex}{extension}"
    try:
        file_path = upload_prescription_file(
            file_name,
            content,
            image.content_type or "application/octet-stream",
        )
    except StorageError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc

    try:
        prescription = repository.create_prescription(
            user_id=user_id,
            file_path=file_path,
            patient_name=clean_patient_name,
            contact_number=clean_contact,
            notes=clean_notes,
        )
    except psycopg.Error:
        delete_prescription_file(file_path)
        raise

    return {
        "message": "Prescription uploaded successfully",
        "prescription": prescription,
    }


@router.get("")
def list_my_prescriptions(
    user=Depends(get_current_user),
    conn=Depends(get_db),
):
    repository = PrescriptionRepository(conn)
    user_id, _ = repository.get_user_identity(user["sub"])
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user no longer exists.",
        )

    return {"items": repository.list_customer_prescriptions(user_id)}


@router.get("/{prescription_id}/file")
def get_prescription_file(
    prescription_id: int = PathParameter(ge=1),
    user=Depends(get_current_user),
    conn=Depends(get_db),
):
    repository = PrescriptionRepository(conn)
    user_id, user_role = repository.get_user_identity(user["sub"])
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user no longer exists.",
        )

    record = repository.get_prescription_file_info(prescription_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Prescription not found")

    is_owner = record["user_id"] == user_id
    is_staff = user_role in ("admin", "pharmacist")
    if not is_owner and not is_staff:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this prescription file",
        )

    try:
        content, content_type = fetch_prescription_file(record["file_path"])
    except StorageError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return Response(
        content=content,
        media_type=content_type,
        headers={"Cache-Control": "private, no-store"},
    )


@router.post("/{prescription_id}/confirm-order", status_code=status.HTTP_201_CREATED)
def confirm_prescription_order(
    payload: ConfirmPrescriptionOrder,
    prescription_id: int = PathParameter(ge=1),
    user=Depends(get_current_user),
    conn=Depends(get_db),
):
    repository = PrescriptionRepository(conn)
    user_id, _ = repository.get_user_identity(user["sub"])
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user no longer exists.",
        )

    try:
        result = repository.confirm_prescription_order(
            prescription_id,
            user_id,
            payload,
        )
    except AddressNotFound:
        raise HTTPException(status_code=404, detail="Address not found")
    except OutOfStock as exc:
        raise HTTPException(
            status_code=409,
            detail=f"Not enough stock for {exc.product_name}",
        )
    except MissingBatchPrice as exc:
        raise HTTPException(
            status_code=409,
            detail=f"Batch price is not set for {exc.product_name}",
        )

    if "error" in result:
        raise HTTPException(
            status_code=result["status_code"],
            detail=result["error"],
        )
    return result


@router.patch(
    "/{prescription_id}/review",
    response_model=AdminPrescriptionResponse,
)
def review_prescription(
    review: AdminPrescriptionReview,
    prescription_id: int = PathParameter(ge=1),
    admin=Depends(require_admin),
    conn=Depends(get_db),
):
    result = PrescriptionRepository(conn).review_prescription(
        prescription_id,
        admin["sub"],
        review,
    )
    if "error" in result:
        raise HTTPException(
            status_code=result["status_code"],
            detail=result["error"],
        )
    return result


@admin_router.get("/prescriptions")
def admin_list_prescriptions(
    status_filter: Literal[
        "pending",
        "approved",
        "awaiting_customer_confirmation",
        "rejected",
    ]
    | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    conn=Depends(get_db),
):
    return PrescriptionRepository(conn).list_admin_prescriptions(
        status_filter=status_filter,
        page=page,
        page_size=page_size,
    )


@admin_router.patch(
    "/prescriptions/{prescription_id}/review",
    response_model=AdminPrescriptionResponse,
)
def admin_review_prescription(
    review: AdminPrescriptionReview,
    prescription_id: int = PathParameter(ge=1),
    admin=Depends(require_admin),
    conn=Depends(get_db),
):
    return review_prescription(review, prescription_id, admin, conn)
