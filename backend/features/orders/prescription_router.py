from pathlib import Path
from typing import Annotated
from uuid import uuid4

import psycopg
from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from pydantic import ValidationError

from features.auth.auth_repo import require_admin
from features.orders.order_repo import AddressNotFound, MissingBatchPrice, OutOfStock
from features.orders.prescription_model import (
    AdminPrescriptionListOut,
    AdminPrescriptionResponse,
    AdminPrescriptionReview,
    ConfirmPrescriptionOrder,
    ConfirmPrescriptionOrderOut,
    CustomerPrescription,
    CustomerPrescriptionListOut,
    MAX_PRESCRIPTION_SIZE,
    PrescriptionStatus,
    PrescriptionUploadOut,
)
from features.orders.prescription_repo import PrescriptionRepository
from features.orders.storage_service import (
    StorageError,
    delete_prescription_file,
    fetch_prescription_file,
    upload_prescription_file,
)
from shared.deps import (
    AdminUser,
    CurrentUser,
    CurrentUserId,
    PaginationDep,
    PositivePathId,
    VerifiedIdentity,
    get_verified_user_id,
    unwrap_result,
)
from shared.notifications import (
    get_prescription_customer_email,
    notify_prescription_confirmed,
    notify_prescription_reviewed,
    notify_prescription_uploaded,
)

router = APIRouter(prefix="/prescriptions", tags=["prescriptions"], dependencies=[Depends(get_verified_user_id)])
admin_router = APIRouter(prefix="/admin", tags=["admin-prescriptions"], dependencies=[Depends(require_admin)])
PrescriptionRepoDep = Annotated[PrescriptionRepository, Depends()]


@router.post("", status_code=status.HTTP_201_CREATED, response_model=PrescriptionUploadOut)
async def upload_prescription(
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    user_id: CurrentUserId,
    repo: PrescriptionRepoDep,
    patient_name: Annotated[str, Form(min_length=1, max_length=100)],
    contact_number: Annotated[str, Form(min_length=10, max_length=15)],
    notes: Annotated[str | None, Form(max_length=500)] = None,
    image: UploadFile = File(...),
):
    clean_patient_name = patient_name.strip()
    clean_contact = contact_number.strip()
    clean_notes = notes.strip() if notes is not None else None
    if clean_notes == "":
        clean_notes = None

    if not clean_patient_name:
        raise HTTPException(status_code=422, detail="patient_name cannot be blank")
    if len(clean_contact) < 10:
        raise HTTPException(status_code=422, detail="contact_number must be at least 10 characters")

    try:
        CustomerPrescription(image=image)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=exc.errors(include_input=False, include_context=False)) from exc

    content = await image.read(MAX_PRESCRIPTION_SIZE + 1)
    if len(content) > MAX_PRESCRIPTION_SIZE:
        raise HTTPException(status_code=413, detail="Prescription image must not exceed 5 MB")

    try:
        CustomerPrescription.validate_image_content(content, image.filename or "")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    extension = Path(image.filename or "").suffix.lower()
    file_name = f"{uuid4().hex}{extension}"
    try:
        file_path = upload_prescription_file(file_name, content, image.content_type or "application/octet-stream")
    except StorageError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    try:
        prescription = repo.create_prescription(
            user_id=user_id,
            file_path=file_path,
            patient_name=clean_patient_name,
            contact_number=clean_contact,
            notes=clean_notes,
        )
    except psycopg.Error:
        delete_prescription_file(file_path)
        raise

    background_tasks.add_task(notify_prescription_uploaded, user["sub"], prescription["id"], clean_patient_name)
    return {"message": "Prescription uploaded successfully", "prescription": prescription}


@router.get("", response_model=CustomerPrescriptionListOut)
def list_my_prescriptions(user_id: CurrentUserId, repo: PrescriptionRepoDep):
    return {"items": repo.list_customer_prescriptions(user_id)}


@router.get("/{prescription_id}/file")
def get_prescription_file(prescription_id: PositivePathId, identity: VerifiedIdentity, repo: PrescriptionRepoDep):
    user_id, user_role = identity

    record = repo.get_prescription_file_info(prescription_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Prescription not found")

    is_owner = record["user_id"] == user_id
    is_staff = user_role in ("admin", "pharmacist")
    if not is_owner and not is_staff:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to access this prescription file")

    try:
        content, content_type = fetch_prescription_file(record["file_path"])
    except StorageError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    return Response(content=content, media_type=content_type, headers={"Cache-Control": "private, no-store"})


@router.post("/{prescription_id}/confirm-order", status_code=status.HTTP_201_CREATED, response_model=ConfirmPrescriptionOrderOut)
def confirm_prescription_order(
    prescription_id: PositivePathId,
    payload: ConfirmPrescriptionOrder,
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    user_id: CurrentUserId,
    repo: PrescriptionRepoDep,
):
    try:
        result = repo.confirm_prescription_order(prescription_id, user_id, payload)
    except AddressNotFound:
        raise HTTPException(status_code=404, detail="Address not found")
    except OutOfStock as exc:
        raise HTTPException(status_code=409, detail=f"Not enough stock for {exc.product_name}")
    except MissingBatchPrice as exc:
        raise HTTPException(status_code=409, detail=f"Batch price is not set for {exc.product_name}")

    unwrapped = unwrap_result(result)
    background_tasks.add_task(notify_prescription_confirmed, user["sub"], prescription_id, unwrapped["order_id"], unwrapped["total"])
    return unwrapped


@router.patch("/{prescription_id}/review", response_model=AdminPrescriptionResponse)
def review_prescription(
    prescription_id: PositivePathId,
    review: AdminPrescriptionReview,
    background_tasks: BackgroundTasks,
    repo: PrescriptionRepoDep,
    admin: AdminUser,
):
    # Admin review save hone ke baad customer ko background me review result email bhejta hai.
    result = unwrap_result(repo.review_prescription(prescription_id, admin["sub"], review))
    customer_email = get_prescription_customer_email(repo.conn, prescription_id)
    background_tasks.add_task(notify_prescription_reviewed, customer_email, prescription_id, result["status"], result.get("reject_reason"), result.get("pharmacist_note"))
    return result


@admin_router.get("/prescriptions", response_model=AdminPrescriptionListOut)
def admin_list_prescriptions(
    pagination: PaginationDep,
    repo: PrescriptionRepoDep,
    status_filter: PrescriptionStatus | None = Query(None, alias="status"),
):
    return repo.list_admin_prescriptions(
        status_filter=status_filter.value if status_filter else None,
        pagination=pagination,
    )


@admin_router.patch("/prescriptions/{prescription_id}/review", response_model=AdminPrescriptionResponse)
def admin_review_prescription(
    prescription_id: PositivePathId,
    review: AdminPrescriptionReview,
    background_tasks: BackgroundTasks,
    repo: PrescriptionRepoDep,
    admin: AdminUser,
):
    return review_prescription(prescription_id, review, background_tasks, repo, admin)
