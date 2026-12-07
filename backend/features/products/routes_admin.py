import psycopg

from typing import Annotated
from fastapi import APIRouter, HTTPException, Path, Query

from features.products.repository_reads import ProductReadsDep
from features.products.repository_writes import ProductWritesDep
from features.products.schemas import (
    AdminProductList, BatchCreateOut, CatalogDeleteOut, CatalogItemOut, CatalogListOut, CatalogSuggestionOut,
    CreateBatch, CreateBrand, CreateCategory, CreateSalt, CreateSupplier,
    EditBatch, EditBrand, EditCategory, EditSalt, EditSupplier,
    ExpiryListOut, MessageResponse, ProductBatchCreateOut, ProductBatchUpdateOut, ProductCountsOut,
    ProductDetailOut, ProductWithBatch, SaltStrengthListOut, StockAlertOut, SupplierListOut, SupplierOut,
    UpdateProductWithBatch,
)
from shared.deps import PaginationDep, PositivePathId, unwrap_result

admin_router = APIRouter()

# ============================================================================= #
#                    Admin: product + first batch (one transaction)             #
# ============================================================================= #

FK_MESSAGES = {
    "products_category_id_fkey": "That category does not exist.",
    "products_brand_id_fkey": "That brand does not exist.",
    "product_salts_salt_id_fkey": "One of the salts does not exist.",
    "batches_supplier_id_fkey": "That supplier does not exist.",
}

DUPLICATE_PRODUCT = "A product with the same name, form, pack size and salts (with strengths) already exists."


def _missing_item(exc):
    return HTTPException(status_code=422, detail=FK_MESSAGES.get(exc.diag.constraint_name, "A selected item does not exist."))


@admin_router.post("/products", status_code=201, response_model=ProductBatchCreateOut)
def add_product(data: ProductWithBatch, writes: ProductWritesDep):
    # Both inserts share writes.conn (same request = same transaction), so any error rolls back both.
    try:
        created_product = writes.add_product(data.product)
    except psycopg.errors.UniqueViolation:
        raise HTTPException(status_code=409, detail=DUPLICATE_PRODUCT)
    except psycopg.errors.ForeignKeyViolation as exc:
        raise _missing_item(exc)

    batch = CreateBatch(product_id=created_product["id"], **data.batch.model_dump())
    created_batch = unwrap_result(writes.create_batch(batch))
    return {"message": "Product and batch added successfully", "product_id": created_product["id"], "batch_id": created_batch["id"]}


@admin_router.put("/products/{product_id}", response_model=ProductBatchUpdateOut)
def update_product(product_id: PositivePathId, data: UpdateProductWithBatch, writes: ProductWritesDep):
    # Everything runs in one transaction; any error rolls back both product and batch edits.
    try:
        if data.product is not None:
            unwrap_result(writes.update_product(product_id, data.product))

        if data.batch is not None:
            if not writes.batch_belongs_to_product(data.batch_id, product_id):
                raise HTTPException(status_code=404, detail=f"Batch {data.batch_id} does not exist for product {product_id}.")
            unwrap_result(writes.edit_batch(data.batch_id, data.batch))
    except psycopg.errors.UniqueViolation as exc:
        if exc.diag.constraint_name == "products_signature_key":
            raise HTTPException(status_code=409, detail=DUPLICATE_PRODUCT)
        raise HTTPException(status_code=409, detail="This batch number already exists for the product.")
    except psycopg.errors.ForeignKeyViolation as exc:
        raise _missing_item(exc)

    return {"message": "Updated successfully", "updated": {"product": data.product is not None, "batch": data.batch is not None}}


@admin_router.delete("/products/{product_id}", response_model=MessageResponse)
def delete_product(product_id: PositivePathId, writes: ProductWritesDep):
    try:
        unwrap_result(writes.delete_product(product_id))
    except psycopg.errors.ForeignKeyViolation:
        raise HTTPException(status_code=409, detail="Cannot delete: this product still has batches, cart items or orders.")
    return {"message": "Product deleted successfully"}


# ============================================================================= #
#                   Admin: batches of an existing product                     #
# ============================================================================= #


@admin_router.post("/batches", status_code=201, response_model=BatchCreateOut)
def create_batch(batch: CreateBatch, writes: ProductWritesDep):
    result = unwrap_result(writes.create_batch(batch))
    return {"message": "Batch created successfully", "batch_id": result["id"]}


@admin_router.patch("/batches/{batch_id}", response_model=MessageResponse)
def edit_batch(batch_id: PositivePathId, batch: EditBatch, writes: ProductWritesDep):
    unwrap_result(writes.edit_batch(batch_id, batch))
    return {"message": "Batch updated successfully"}


@admin_router.delete("/batches/{batch_id}", response_model=MessageResponse)
def delete_batch(batch_id: PositivePathId, writes: ProductWritesDep):
    try:
        unwrap_result(writes.delete_batch(batch_id))
    except psycopg.errors.ForeignKeyViolation:
        raise HTTPException(status_code=409, detail="This batch was sold in an order and cannot be deleted. Set its quantity to 0 instead.")
    return {"message": "Batch deleted successfully"}


@admin_router.get("/batches/stock-alerts", response_model=list[StockAlertOut])
def list_stock_alerts(reads: ProductReadsDep):
    return reads.list_stock_alerts()


@admin_router.get("/products", response_model=AdminProductList)
def list_products(pagination: PaginationDep, reads: ProductReadsDep):
    return reads.list_products(pagination=pagination)


# "counts" and "salt-strengths" must stay above "/{product_id}" so they are not read as an id.


@admin_router.get("/products/counts", response_model=ProductCountsOut)
def get_counts(reads: ProductReadsDep):
    return reads.get_counts()


@admin_router.get("/products/salt-strengths", response_model=SaltStrengthListOut)
def get_salt_strengths(reads: ProductReadsDep):
    return reads.salt_strengths()


@admin_router.get("/products/{product_id}", response_model=ProductDetailOut)
def get_product(product_id: PositivePathId, reads: ProductReadsDep):
    product = reads.get_product(product_id)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found.")
    return product


# ============================================================================= #
#                          Admin: Catalog Operations                            #
# ============================================================================= #


def _run_catalog(action, *args):
    # Check-then-insert still needs UniqueViolation handling for concurrent duplicate requests.
    try:
        return unwrap_result(action(*args))
    except psycopg.errors.UniqueViolation:
        raise HTTPException(status_code=409, detail="A record with these unique value(s) already exists.")


@admin_router.get("/categories", response_model=CatalogListOut)
def list_categories(writes: ProductWritesDep):
    return writes.list_items("categories")


@admin_router.post("/categories", status_code=201, response_model=CatalogItemOut)
def create_category(item: CreateCategory, writes: ProductWritesDep):
    return _run_catalog(writes.create_item, "categories", item)


@admin_router.patch("/categories/{item_id}", response_model=CatalogItemOut)
def edit_category(item: EditCategory, item_id: PositivePathId, writes: ProductWritesDep):
    return _run_catalog(writes.edit_item, "categories", item_id, item)


@admin_router.delete("/categories/{item_id}", response_model=CatalogDeleteOut)
def delete_category(item_id: PositivePathId, writes: ProductWritesDep):
    return _run_catalog(writes.delete_item, "categories", item_id)


@admin_router.get("/brands", response_model=CatalogListOut)
def list_brands(writes: ProductWritesDep):
    return writes.list_items("brands")


@admin_router.post("/brands", status_code=201, response_model=CatalogItemOut)
def create_brand(item: CreateBrand, writes: ProductWritesDep):
    return _run_catalog(writes.create_item, "brands", item)


@admin_router.patch("/brands/{item_id}", response_model=CatalogItemOut)
def edit_brand(item: EditBrand, item_id: PositivePathId, writes: ProductWritesDep):
    return _run_catalog(writes.edit_item, "brands", item_id, item)


@admin_router.delete("/brands/{item_id}", response_model=CatalogDeleteOut)
def delete_brand(item_id: PositivePathId, writes: ProductWritesDep):
    return _run_catalog(writes.delete_item, "brands", item_id)


@admin_router.get("/suppliers", response_model=SupplierListOut)
def list_suppliers(writes: ProductWritesDep):
    return writes.list_items("suppliers")


@admin_router.post("/suppliers", status_code=201, response_model=SupplierOut)
def create_supplier(item: CreateSupplier, writes: ProductWritesDep):
    return _run_catalog(writes.create_item, "suppliers", item)


@admin_router.patch("/suppliers/{item_id}", response_model=SupplierOut)
def edit_supplier(item: EditSupplier, item_id: PositivePathId, writes: ProductWritesDep):
    return _run_catalog(writes.edit_item, "suppliers", item_id, item)


@admin_router.delete("/suppliers/{item_id}", response_model=CatalogDeleteOut)
def delete_supplier(item_id: PositivePathId, writes: ProductWritesDep):
    return _run_catalog(writes.delete_item, "suppliers", item_id)


@admin_router.get("/salts", response_model=CatalogListOut)
def list_salts(writes: ProductWritesDep):
    return writes.list_items("salts")


@admin_router.post("/salts", status_code=201, response_model=CatalogItemOut)
def create_salt(item: CreateSalt, writes: ProductWritesDep):
    return _run_catalog(writes.create_item, "salts", item)


@admin_router.patch("/salts/{item_id}", response_model=CatalogItemOut)
def edit_salt(item: EditSalt, item_id: PositivePathId, writes: ProductWritesDep):
    return _run_catalog(writes.edit_item, "salts", item_id, item)


@admin_router.delete("/salts/{item_id}", response_model=CatalogDeleteOut)
def delete_salt(item_id: PositivePathId, writes: ProductWritesDep):
    return _run_catalog(writes.delete_item, "salts", item_id)


@admin_router.get("/expiry/expired", response_model=ExpiryListOut)
def expired(pagination: PaginationDep, reads: ProductReadsDep):
    return reads.list_expiry(expired=True, pagination=pagination)


@admin_router.get("/expiry/expiring", response_model=ExpiryListOut)
def expiring(pagination: PaginationDep, reads: ProductReadsDep, days: Annotated[int, Query(ge=1, le=3650)] = 90):
    return reads.list_expiry(expired=False, within_days=days, pagination=pagination)


# ============================================================================= #
#                       Medicine Catalog Auto-Suggestions                       #
# ============================================================================= #


@admin_router.get("/catalog/suggest/{query}", response_model=list[CatalogSuggestionOut])
def suggest_catalog_medicines_path(query: Annotated[str, Path(min_length=1, max_length=100, description="Medicine name prefix to search")], reads: ProductReadsDep):
    cleaned = query.strip()
    if not cleaned:
        return []
    return reads.suggest_catalog_medicines(cleaned)
