from typing import Annotated

from fastapi import APIRouter, HTTPException, Query
from pydantic import StringConstraints

from features.products.repository_reads import ProductReadsDep
from features.products.schemas import CustomerProductDetailOut, PaginatedProductList
from shared.deps import PaginationDep, PositivePathId

customer_router = APIRouter()

# Strips outer whitespace and rejects blank search queries with 422 automatically.
SearchQuery = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100), Query()]


# ============================================================================= #
#                                    Public                                     #
# ============================================================================= #


@customer_router.get("/products", response_model=PaginatedProductList)
def list_products(pagination: PaginationDep, reads: ProductReadsDep):
    return reads.list_products(pagination=pagination, is_customer=True)


@customer_router.get("/products/search", response_model=PaginatedProductList)
def search_products(name: SearchQuery, pagination: PaginationDep, reads: ProductReadsDep):
    result = reads.search_products(name, pagination=pagination, is_customer=True)
    if result["total"] == 0:
        raise HTTPException(status_code=404, detail=f"No products found matching '{name}'.")
    return result


@customer_router.get("/products/{product_id}", response_model=CustomerProductDetailOut)
@customer_router.get("/products/{product_id}/details", response_model=CustomerProductDetailOut)
def get_product_details(product_id: PositivePathId, reads: ProductReadsDep):
    product = reads.get_product(product_id, is_customer_query=True)
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found.")
    return product
