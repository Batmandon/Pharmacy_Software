# Imported Libraries
from datetime import datetime
from decimal import Decimal
from enum import Enum
from io import BytesIO
from pathlib import Path
from typing import Literal
from PIL import Image, UnidentifiedImageError

# From FastAPI and Pydantic
from fastapi import UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# Imported Files
from features.orders.order_model import DeliveryPreference
from shared.schemas import PositiveId, StrictModel

MAX_PRESCRIPTION_SIZE = 5 * 1024 * 1024
PRESCRIPTION_IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}


class PrescriptionStatus(str, Enum):
    pending = "pending"
    approved = "approved"
    awaiting_customer_confirmation = "awaiting_customer_confirmation"
    rejected = "rejected"


class PrescriptionPaymentMethod(str, Enum):
    cod = "cod"
    online = "online"


class CustomerPrescription(StrictModel):
    # UploadFile is a FastAPI/Starlette class (not a Pydantic type), so Pydantic needs this flag to accept it
    model_config = ConfigDict(arbitrary_types_allowed=True)
    image: UploadFile

    @field_validator("image")
    @classmethod
    def validate_image(cls, image: UploadFile) -> UploadFile:
        extension = Path(image.filename or "").suffix.lower()
        expected_content_type = PRESCRIPTION_IMAGE_TYPES.get(extension)
        if expected_content_type is None:
            raise ValueError("Prescription image must be a PNG or JPG file")
        if image.content_type != expected_content_type:
            raise ValueError("Prescription image extension and content type must match")
        if image.size is None:
            raise ValueError("Unable to determine prescription image size")
        if image.size > MAX_PRESCRIPTION_SIZE:
            raise ValueError("Prescription image must not exceed 5 MB")
        return image

    @staticmethod
    def validate_image_content(content: bytes, filename: str) -> str:
        try:
            with Image.open(BytesIO(content)) as image:
                image.verify()
                image_format = image.format
        except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise ValueError("Uploaded file is not a valid image") from exc

        expected_format = {".png": "PNG", ".jpg": "JPEG", ".jpeg": "JPEG"}[Path(filename).suffix.lower()]
        if image_format != expected_format:
            raise ValueError("Image content does not match its file extension")
        return expected_format


class PrescriptionItemInput(StrictModel):
    product_id: PositiveId
    quantity: int = Field(ge=1, le=100)


class PrescriptionItemOut(BaseModel):
    product_id: int
    quantity: int


class AdminPrescriptionResponse(BaseModel):
    id: int
    status: PrescriptionStatus
    reviewed_by: int | None
    reviewed_at: datetime | None
    reject_reason: str | None
    pharmacist_note: str | None = None
    items: list[PrescriptionItemOut] = Field(default_factory=list)


class AdminPrescriptionReview(StrictModel):
    status: Literal[PrescriptionStatus.approved, PrescriptionStatus.awaiting_customer_confirmation, PrescriptionStatus.rejected]
    reject_reason: str | None = Field(default=None, max_length=500)
    pharmacist_note: str | None = Field(default=None, max_length=500)
    items: list[PrescriptionItemInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_review(self):
        # Reject status par reject_reason zaroori hai aur medicines/items empty hone chahiye;
        # approve/confirmation par kam se kam 1 unique medicine aur confirmation ke liye pharmacist_note zaroori hai.
        if self.status == PrescriptionStatus.rejected:
            if not self.reject_reason:
                raise ValueError("reject_reason is required when rejecting a prescription")
            if self.items:
                raise ValueError("items must be empty when rejecting a prescription")
            return self

        if self.reject_reason is not None:
            raise ValueError("reject_reason must be omitted unless rejecting a prescription")
        if not self.items:
            raise ValueError("items must be non-empty when approving or requesting confirmation")
        if len({item.product_id for item in self.items}) != len(self.items):
            raise ValueError("Duplicate product_id in prescription items")
        if self.status == PrescriptionStatus.awaiting_customer_confirmation and not self.pharmacist_note:
            raise ValueError("pharmacist_note is required when awaiting customer confirmation")
        return self


class ConfirmPrescriptionOrder(StrictModel):
    delivery_preference: DeliveryPreference = DeliveryPreference.home
    address_id: PositiveId | None = None
    payment_method: PrescriptionPaymentMethod = PrescriptionPaymentMethod.cod

    @model_validator(mode="after")
    def validate_delivery_address(self):
        if self.delivery_preference == DeliveryPreference.home and self.address_id is None:
            raise ValueError("address_id is required for home delivery")
        return self


class PrescriptionCreatedOut(BaseModel):
    id: int
    status: PrescriptionStatus
    patient_name: str | None
    contact_number: str | None
    notes: str | None
    created_at: datetime


class PrescriptionUploadOut(BaseModel):
    message: str
    prescription: PrescriptionCreatedOut


class PrescriptionQuoteItemOut(BaseModel):
    product_id: int
    name: str
    quantity: int
    price: Decimal | None
    available_stock: int


class CustomerPrescriptionOut(BaseModel):
    id: int
    status: PrescriptionStatus
    patient_name: str | None
    contact_number: str | None
    notes: str | None
    pharmacist_note: str | None
    reject_reason: str | None
    created_at: datetime
    items: list[PrescriptionQuoteItemOut]


class CustomerPrescriptionListOut(BaseModel):
    items: list[CustomerPrescriptionOut]


class ConfirmPrescriptionOrderOut(BaseModel):
    message: str
    order_id: int
    total: Decimal


class AdminPrescriptionListItemOut(BaseModel):
    id: int
    customer_email: str
    patient_name: str | None
    contact_number: str | None
    notes: str | None
    status: PrescriptionStatus
    pharmacist_note: str | None
    reject_reason: str | None
    reviewed_by: int | None
    reviewed_at: datetime | None
    created_at: datetime
    items: list[PrescriptionQuoteItemOut]


class AdminPrescriptionListOut(BaseModel):
    items: list[AdminPrescriptionListItemOut]
    page: int
    page_size: int
    total: int
