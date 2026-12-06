from typing import Annotated, ClassVar
from pydantic import BaseModel, ConfigDict, Field, model_validator

PositiveId = Annotated[int, Field(gt=0)]


class StrictModel(BaseModel):
    # Base schema that forbids unexpected fields and strips string whitespace.

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class PatchModel(StrictModel):
    # Base schema for PATCH payloads that reject explicit null on non-nullable fields.

    allow_none_fields: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="after")
    def reject_disallowed_null_fields(self):
        for field_name in sorted(self.model_fields_set):
            if field_name not in self.allow_none_fields and getattr(self, field_name) is None:
                raise ValueError(f"{field_name} cannot be null")
        return self


class MessageResponse(BaseModel):
    # Standard response payload containing a status or confirmation message.

    message: str


__all__ = [
    "MessageResponse",
    "PatchModel",
    "PositiveId",
    "StrictModel",
]
