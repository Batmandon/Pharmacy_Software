from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status

from features.auth.auth_repo import get_current_user, get_user
from database import get_db
from features.address.address_repo import AddressRepository
from features.address.address_model import CreateAddress, UpdateAddress

router = APIRouter(prefix="/addresses", tags=["addresses"])

# /addresses/abc or /addresses/0 or /addresses/-3 -> 422 before any query runs
AddressId = Annotated[int, Path(gt=0)]


def get_current_user_id(
    user=Depends(get_current_user),
    conn=Depends(get_db),
) -> int:
    """User validation, done once here for every address route."""
    with conn.cursor() as cur:
        row = get_user(cur, user["sub"], ("id",))
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user no longer exists.",
        )
    return row["id"]


def unwrap(result: dict) -> dict:
    """The repository returns {"error", "status_code"} on a known failure."""
    if "error" in result:
        raise HTTPException(status_code=result["status_code"], detail=result["error"])
    return result


@router.get("")
def list_addresses(
    user_id: int = Depends(get_current_user_id),
    conn=Depends(get_db),
):
    result = AddressRepository(conn).list_addresses(user_id)
    return unwrap(result)


@router.post("", status_code=status.HTTP_201_CREATED)
def create_address(
    address: CreateAddress,
    user_id: int = Depends(get_current_user_id),
    conn=Depends(get_db),
):
    result = AddressRepository(conn).create_address(user_id, address)
    return {"message": "Address created successfully", "address": unwrap(result)}


@router.put("/{address_id}")
def update_address(
    address_id: AddressId,
    address: UpdateAddress,
    user_id: int = Depends(get_current_user_id),
    conn=Depends(get_db),
):
    result = AddressRepository(conn).update_address(user_id, address_id, address)
    return {"message": "Address updated successfully", "address": unwrap(result)}


@router.delete("/{address_id}")
def delete_address(
    address_id: AddressId,
    user_id: int = Depends(get_current_user_id),
    conn=Depends(get_db),
):
    result = AddressRepository(conn).delete_address(user_id, address_id)
    return {"message": "Address deleted successfully", **unwrap(result)}
