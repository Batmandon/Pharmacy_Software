from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Annotated, Any, ClassVar

from pydantic import BaseModel, Field, model_validator

from shared.schemas import MessageResponse, PatchModel, PositiveId, StrictModel

MoneyDecimal = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]
DiscountDecimal = Annotated[Decimal, Field(ge=0, le=100, max_digits=5, decimal_places=2)]
GstPercentDecimal = Annotated[Decimal, Field(ge=0, le=Decimal("99.99"), max_digits=4, decimal_places=2)]


class NonEmptyPatchModel(PatchModel):
    # Base PATCH schema requiring at least one field alongside PatchModel's non-null checks.

    @model_validator(mode="after")
    def require_at_least_one_field(self):
        if not self.model_fields_set:
            raise ValueError("Provide at least one field to update")
        return self


def _validate_batch_constraints(mfg_date: date | None, expiry_date: date | None, purchase_price: Decimal | None, mrp: Decimal | None) -> None:
    if mfg_date is not None and expiry_date is not None and expiry_date <= mfg_date:
        raise ValueError("expiry_date must be later than mfg_date")
    if purchase_price is not None and mrp is not None and purchase_price > mrp:
        raise ValueError("purchase_price cannot exceed mrp")


def _check_unique_salts(salts: list["ProductSaltInput"]) -> None:
    ids = [s.salt_id for s in salts]
    if len(ids) != len(set(ids)):
        raise ValueError("Same salt added more than once")


# ============================================================================= #
#                                 Batch schemas                                 #
# ============================================================================= #


class NewBatch(StrictModel):
    # Batch fields without product_id (used when creating a product with its initial batch).
    batch_no: str = Field(min_length=1, max_length=100)
    mfg_date: date | None = None
    expiry_date: date
    quantity: int = Field(ge=0)
    purchase_price: MoneyDecimal | None = None
    mrp: MoneyDecimal | None = None
    discount_percent: DiscountDecimal = Decimal("0")
    supplier_id: PositiveId | None = None
    rack_location: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def validate_batch_values(self):
        _validate_batch_constraints(self.mfg_date, self.expiry_date, self.purchase_price, self.mrp)
        return self


class CreateBatch(NewBatch):
    product_id: PositiveId


class EditBatch(NonEmptyPatchModel):
    # Nullable batch columns may be cleared explicitly with null; required columns cannot.
    allow_none_fields: ClassVar[frozenset[str]] = frozenset({"mfg_date", "purchase_price", "mrp", "supplier_id", "rack_location"})

    product_id: PositiveId | None = None
    batch_no: str | None = Field(default=None, min_length=1, max_length=100)
    mfg_date: date | None = None
    expiry_date: date | None = None
    quantity: int | None = Field(default=None, ge=0)
    purchase_price: MoneyDecimal | None = None
    mrp: MoneyDecimal | None = None
    discount_percent: DiscountDecimal | None = None
    supplier_id: PositiveId | None = None
    rack_location: str | None = Field(default=None, max_length=100)

    @model_validator(mode="after")
    def validate_batch_values(self):
        _validate_batch_constraints(self.mfg_date, self.expiry_date, self.purchase_price, self.mrp)
        return self


# ============================================================================= #
#                               Product schemas                                 #
# ============================================================================= #


class FormType(str, Enum):
    tablet = "Tablet"
    capsule = "Capsule"
    syrup = "Syrup"
    suspension = "Suspension"
    injection = "Injection"
    ointment = "Ointment"
    cream = "Cream"
    gel = "Gel"
    drops = "Drops"
    powder = "Powder"
    inhaler = "Inhaler"
    lotion = "Lotion"
    dry_syrup = "Dry Syrup"
    expectorant = "Expectorant"
    liquid = "Liquid"
    oral_suspension = "Oral Suspension"
    other = "Other"


class ScheduleType(str, Enum):
    otc = "OTC"
    h = "H"
    h1 = "H1"
    x = "X"


class ProductSaltInput(StrictModel):
    salt_id: PositiveId
    strength: str = Field(max_length=100)


class _ProductOptionalFields(StrictModel):
    # Optional metadata fields shared by AddProduct and UpdateProduct.
    brand_id: PositiveId | None = None  # Brand / marketing company; null clears on update.
    hsn_code: str | None = Field(default=None, max_length=20)
    storage_condition: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=1000)
    side_effects: str | None = Field(default=None, max_length=1000)
    dosage_information: str | None = Field(default=None, max_length=1000)
    image_url: str | None = Field(default=None, max_length=200)


class AddProduct(_ProductOptionalFields):
    name: str = Field(min_length=1, max_length=100)
    salts: list[ProductSaltInput] = Field(min_length=1)
    category_id: PositiveId
    form: FormType
    pack_size: str = Field(max_length=50)
    schedule: ScheduleType = ScheduleType.otc
    gst_percent: GstPercentDecimal = Decimal("12")

    @model_validator(mode="after")
    def validate_salts(self):
        _check_unique_salts(self.salts)
        return self


class UpdateProduct(NonEmptyPatchModel, _ProductOptionalFields):
    # Partial update: only sent fields change; optional text/FK fields and pack_size may be set to null.
    allow_none_fields: ClassVar[frozenset[str]] = frozenset(
        {"pack_size", "brand_id", "hsn_code", "storage_condition", "description", "side_effects", "dosage_information", "image_url"}
    )

    name: str | None = Field(default=None, min_length=1, max_length=100)
    salts: list[ProductSaltInput] | None = Field(default=None, min_length=1)
    category_id: PositiveId | None = None
    form: FormType | None = None
    pack_size: str | None = Field(default=None, max_length=50)
    schedule: ScheduleType | None = None
    gst_percent: GstPercentDecimal | None = None

    @model_validator(mode="after")
    def validate_salts(self):
        if self.salts is not None:
            _check_unique_salts(self.salts)
        return self


# ============================================================================= #
#                          Product and batch schemas                            #
# ============================================================================= #


class ProductWithBatch(StrictModel):
    product: AddProduct
    batch: NewBatch


class UpdateProductWithBatch(StrictModel):
    # Edit only the product, only one batch, or both - send just what changed.
    product: UpdateProduct | None = None
    batch_id: PositiveId | None = None
    batch: EditBatch | None = None

    @model_validator(mode="after")
    def validate_update(self):
        if self.product is None and self.batch is None:
            raise ValueError("Send product, batch, or both")
        if self.batch is not None and self.batch_id is None:
            raise ValueError("batch_id is required when batch is sent")
        if self.batch is None and self.batch_id is not None:
            raise ValueError("batch_id was sent without batch")
        if self.batch is not None and "product_id" in self.batch.model_fields_set:
            raise ValueError("product_id cannot be changed here")
        return self


# ============================================================================= #
#                              Catalog schemas                                  #
# ============================================================================= #


class NamedCreate(StrictModel):
    name: str = Field(min_length=1, max_length=100)


class NamedEdit(NonEmptyPatchModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)


class CreateCategory(NamedCreate):
    pass


class EditCategory(NamedEdit):
    pass


class CreateBrand(NamedCreate):
    pass


class EditBrand(NamedEdit):
    pass


class CreateSalt(NamedCreate):
    pass


class EditSalt(NamedEdit):
    pass


class CreateSupplier(StrictModel):
    name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=1, max_length=20)
    gstin: str = Field(min_length=1, max_length=15)


class EditSupplier(NonEmptyPatchModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    phone: str | None = Field(default=None, min_length=1, max_length=20)
    gstin: str | None = Field(default=None, min_length=1, max_length=15)


# ============================================================================= #
#                              Response schemas                                 #
# ============================================================================= #


class ProductSaltOut(BaseModel):
    salt_id: int
    name: str
    strength: str | None = None


class BatchOut(BaseModel):
    id: int
    batch_no: str
    mfg_date: date | None
    expiry_date: date
    quantity: int
    purchase_price: Decimal | None
    mrp: Decimal | None
    discount_percent: Decimal
    supplier_id: int | None
    rack_location: str | None


class CustomerProductItemOut(BaseModel):
    id: int
    name: str
    strength: str | None
    form: FormType | str
    pack_size: str | None
    schedule: ScheduleType | str
    image_url: str | None
    category: str | None
    brand: str | None
    requires_prescription: bool
    gst_percent: Decimal
    storage_condition: str | None
    description: str | None
    salt: str | None
    mrp: Decimal | None
    discount_percent: Decimal
    discount_percentage: Decimal
    quantity: int
    selling_price: Decimal | None
    price: Decimal | None


class PaginatedProductList(BaseModel):
    items: list[CustomerProductItemOut]
    page: int
    page_size: int
    total: int


class AdminProductItemOut(BaseModel):
    id: int
    name: str
    strength: str | None
    form: FormType | str
    pack_size: str | None
    schedule: ScheduleType | str
    image_url: str | None
    category: str | None
    brand: str | None
    category_id: int | None
    brand_id: int | None
    gst_percent: Decimal
    hsn_code: str | None
    storage_condition: str | None
    description: str | None
    is_active: bool
    salts: list[ProductSaltOut]
    total_stock: int
    nearest_expiry: date | None
    batches: list[BatchOut]


class AdminProductList(BaseModel):
    items: list[AdminProductItemOut]
    page: int
    page_size: int
    total: int


class ProductDetailOut(BaseModel):
    id: int
    name: str
    strength: str | None
    form: FormType | str
    pack_size: str | None
    schedule: ScheduleType | str
    gst_percent: Decimal
    hsn_code: str | None
    storage_condition: str | None
    description: str | None
    image_url: str | None
    side_effects: str | None
    dosage_information: str | None
    description_uses: str | None
    side_effects_warnings: str | None
    storage_care: str | None
    information_source: str | None
    last_reviewed_at: date | None
    is_active: bool
    category_id: int | None
    brand_id: int | None
    category: str | None
    brand: str | None
    salts: list[ProductSaltOut]
    mrp: Decimal | None
    discount_percent: Decimal | None
    quantity: int | None
    stock_status: str


class CustomerProductDetailOut(ProductDetailOut):
    selling_price: Decimal | None = None
    price: Decimal | None = None


class StockAlertOut(BaseModel):
    product_id: int
    name: str
    form: FormType | str
    current_stock: int
    alert_threshold: int


class ProductCountsOut(BaseModel):
    total_products: int
    active_products: int


class SaltStrengthOut(BaseModel):
    salt_id: int
    strengths: list[str]


class SaltStrengthListOut(BaseModel):
    items: list[SaltStrengthOut]


class ExpiryItemOut(BaseModel):
    product_id: int
    name: str
    batch_id: int
    batch_no: str
    expiry_date: date
    quantity: int
    days_left: int
    status: str


class ExpiryListOut(BaseModel):
    items: list[ExpiryItemOut]
    page: int
    page_size: int
    total: int


class CatalogItemOut(BaseModel):
    id: int
    name: str


class SupplierOut(CatalogItemOut):
    phone: str
    gstin: str


CatalogListOut = list[CatalogItemOut]
SupplierListOut = list[SupplierOut]


class CatalogDeleteOut(BaseModel):
    deleted: bool
    id: int


class CatalogSuggestionOut(BaseModel):
    id: int
    name: str
    brand: str | None
    form: str | None
    pack_size: str | None
    image_url: str | None
    uses: str | None
    side_effects: str | None
    salts: Any = None


class ProductBatchCreateOut(MessageResponse):
    product_id: int
    batch_id: int


class UpdatedFlagsOut(BaseModel):
    product: bool
    batch: bool


class ProductBatchUpdateOut(MessageResponse):
    updated: UpdatedFlagsOut


class BatchCreateOut(MessageResponse):
    batch_id: int
