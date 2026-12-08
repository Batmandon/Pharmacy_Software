from collections.abc import Callable
from typing import Any
import psycopg

from shared.deps import PaginationParams


def resolve_pagination(page: int | PaginationParams = 1, page_size: int = 20, pagination: PaginationParams | None = None) -> PaginationParams:
    # Ye helper int (page, page_size) ya PaginationParams object dono ko ek standard PaginationParams me badalta hai.
    # Output flow: agar pagination diya hai toh wahi return hota hai; agar page khud PaginationParams hai toh wahi return hota hai; warna naya PaginationParams(page, page_size) banta hai.
    if pagination is not None:
        return pagination
    if isinstance(page, PaginationParams):
        return page
    return PaginationParams(page=max(1, page), page_size=max(1, min(100, page_size)))


def paginate_query(conn: psycopg.Connection, *, select_sql: str, from_where_sql: str, order_by_sql: str, params: tuple[Any, ...] = (), page: int | PaginationParams = 1, page_size: int = 20, pagination: PaginationParams | None = None, count_sql: str | None = None, count_params: tuple[Any, ...] | None = None, row_transform: Callable[[dict[str, Any]], None] | None = None) -> dict[str, Any]:
    # Ye shared function kisi bhi SQL list query ko paginate karta hai aur total row count nikal kar standard dict deta hai.
    # Output flow:
    # 1. resolve_pagination se page, page_size, aur SQL offset nikalta hai.
    # 2. SELECT + FROM/WHERE + ORDER BY + LIMIT/OFFSET run karke current page ke items fetch karta hai.
    # 3. Agar row_transform callback diya ho (jaise expiry_status add karna), toh har item par chalata hai.
    # 4. count_sql (ya default SELECT COUNT(*) AS total) run karke total count nikalta hai.
    # 5. {"items": items, "page": ..., "page_size": ..., "total": total} dict return karta hai.
    resolved = resolve_pagination(page, page_size, pagination)
    effective_count_params = params if count_params is None else count_params
    effective_count_sql = count_sql if count_sql is not None else f"SELECT COUNT(*) AS total {from_where_sql}"

    with conn.cursor() as cur:
        cur.execute(
            f"{select_sql} {from_where_sql} ORDER BY {order_by_sql} LIMIT %s OFFSET %s",
            (*params, resolved.page_size, resolved.offset),
        )
        items = cur.fetchall()
        if row_transform is not None:
            for item in items:
                row_transform(item)
        cur.execute(effective_count_sql, effective_count_params)
        total = cur.fetchone()["total"]

    return {"items": items, "page": resolved.page, "page_size": resolved.page_size, "total": total}


__all__ = ["paginate_query", "resolve_pagination"]
