from typing import Annotated

from fastapi import APIRouter, Depends, status

from features.address.address_model import (
    AddressDeleteOut,
    AddressListOut,
    AddressMutationOut,
    CreateAddress,
    UpdateAddress,
)
from features.address.address_repo import AddressRepository
from shared.deps import CurrentUserId, PositivePathId, get_verified_user_id, unwrap_result

router = APIRouter(
    prefix="/addresses",
    tags=["addresses"],
    dependencies=[Depends(get_verified_user_id)],
)

AddressRepoDep = Annotated[AddressRepository, Depends()]


@router.get("", response_model=AddressListOut)
def list_addresses(user_id: CurrentUserId, repo: AddressRepoDep,):
    result = repo.list_addresses(user_id)
    return unwrap_result(result)


@router.post("", status_code=status.HTTP_201_CREATED, response_model=AddressMutationOut)
def create_address(
    address: CreateAddress,
    user_id: CurrentUserId,
    repo: AddressRepoDep,
):
    result = repo.create_address(user_id, address)
    return {"message": "Address created successfully", "address": unwrap_result(result)}


@router.put("/{address_id}", response_model=AddressMutationOut)
def update_address(
    address_id: PositivePathId,
    address: UpdateAddress,
    user_id: CurrentUserId,
    repo: AddressRepoDep,
):
    result = repo.update_address(user_id, address_id, address)
    return {"message": "Address updated successfully", "address": unwrap_result(result)}


@router.delete("/{address_id}", response_model=AddressDeleteOut)
def delete_address(
    address_id: PositivePathId,
    user_id: CurrentUserId,
    repo: AddressRepoDep,
):
    result = repo.delete_address(user_id, address_id)
    return {"message": "Address deleted successfully", **unwrap_result(result)}
