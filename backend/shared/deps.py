from typing import Annotated
import psycopg
from fastapi import Depends, HTTPException, Path, Query

from database import get_db
from features.auth.auth_repo import get_current_user, get_user, require_admin
from shared.logger import LoggerDep
from shared.schemas import PositiveId

DbConn = Annotated[psycopg.Connection, Depends(get_db)]
PositivePathId = Annotated[int, Path(gt=0)]
CurrentUser = Annotated[dict, Depends(get_current_user)]
AdminUser = Annotated[dict, Depends(require_admin)]


class PaginationParams:
    """FastAPI query dependency encapsulating pagination page, size, and SQL offset."""

    def __init__(self, page: Annotated[int, Query(ge=1)] = 1, page_size: Annotated[int, Query(ge=1, le=100)] = 20,) -> None:
        self.page = page
        self.page_size = page_size

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


PaginationDep = Annotated[PaginationParams, Depends()]


def get_verified_identity(user: CurrentUser, conn: DbConn) -> tuple[int, str]:
    """Verify the authenticated user still exists in the database and return (id, role)."""
    with conn.cursor() as cur:
        row = get_user(cur, user["sub"], ("id", "role"))

    if row is None:
        raise HTTPException(
            status_code=401,
            detail="Authenticated user no longer exists.",
        )

    return (row["id"], row["role"])


VerifiedIdentity = Annotated[tuple[int, str], Depends(get_verified_identity)]


def get_verified_user_id(identity: VerifiedIdentity) -> int:
    """Extract the verified integer user ID from the verified identity tuple."""
    return identity[0]


CurrentUserId = Annotated[int, Depends(get_verified_user_id)]


def unwrap_result(result: dict) -> dict:
    """Raise HTTPException when a repository/service dict contains an error, else return it."""
    if "error" in result:
        raise HTTPException(
            status_code=result.get("status_code", 400),
            detail=result["error"],
        )
    return result


__all__ = [
    "AdminUser",
    "CurrentUser",
    "CurrentUserId",
    "DbConn",
    "LoggerDep",
    "PaginationDep",
    "PaginationParams",
    "PositiveId",
    "PositivePathId",
    "VerifiedIdentity",
    "get_verified_identity",
    "get_verified_user_id",
    "unwrap_result",
]
