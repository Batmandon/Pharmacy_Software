from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Literal

from fastapi import UploadFile
from PIL import Image, UnidentifiedImageError
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

MAX_PRESCRIPTION_SIZE = 5 * 1024 * 1024
PRESCRIPTION_IMAGE_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}


class CustomerPrescription(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, extra="forbid")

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
        except (
            UnidentifiedImageError,
            OSError,
            SyntaxError,
            Image.DecompressionBombError,
        ) as exc:
            raise ValueError("Uploaded file is not a valid image") from exc

        expected_format = {
            ".png": "PNG",
            ".jpg": "JPEG",
            ".jpeg": "JPEG",
        }[Path(filename).suffix.lower()]
        if image_format != expected_format:
            raise ValueError("Image content does not match its file extension")
        return expected_format


class PrescriptionItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_id: int = Field(ge=1)
    quantity: int = Field(ge=1, le=100)


class AdminPrescriptionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: int
    status: Literal["pending", "approved", "awaiting_customer_confirmation", "rejected"]
    reviewed_by: int | None
    reviewed_at: datetime | None
    reject_reason: str | None
    pharmacist_note: str | None = None
    items: list[PrescriptionItemInput] = Field(default_factory=list)


class AdminPrescriptionReview(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    status: Literal["approved", "awaiting_customer_confirmation", "rejected"]
    reject_reason: str | None = Field(default=None, max_length=500)
    pharmacist_note: str | None = Field(default=None, max_length=500)
    items: list[PrescriptionItemInput] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_review(self):
        if self.status == "rejected":
            if not self.reject_reason:
                raise ValueError("reject_reason is required when rejecting a prescription")
            return self

        if self.reject_reason is not None:
            raise ValueError("reject_reason must be omitted unless rejecting a prescription")
        if not self.items:
            raise ValueError("items must be non-empty when approving or requesting confirmation")
        if len({item.product_id for item in self.items}) != len(self.items):
            raise ValueError("Duplicate product_id in prescription items")
        if self.status == "awaiting_customer_confirmation" and not self.pharmacist_note:
            raise ValueError("pharmacist_note is required when awaiting customer confirmation")
        return self


class ConfirmPrescriptionOrder(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    delivery_preference: Literal["home", "pickup"] = "home"
    address_id: int | None = Field(default=None, ge=1)
    payment_method: Literal["cod", "online"] = "cod"

    @model_validator(mode="after")
    def validate_delivery_address(self):
        if self.delivery_preference == "home" and self.address_id is None:
            raise ValueError("address_id is required for home delivery")
        return self
