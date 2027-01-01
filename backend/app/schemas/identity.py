import uuid
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
NewPassword = Annotated[str, StringConstraints(min_length=12, max_length=128)]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MeOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    organization_id: uuid.UUID
    organization_name: str
    is_demo: bool
    read_only: bool
    roles: list[str]
    permissions: list[str]


class UserIn(Strict):
    email: EmailStr
    full_name: Name
    password: NewPassword
    roles: list[str] = Field(min_length=1)


class UserPatch(Strict):
    full_name: Name | None = None
    roles: list[str] | None = Field(default=None, min_length=1)
    is_active: bool | None = None


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    roles: list[str]
    created_at: datetime


class UserPage(BaseModel):
    items: list[UserOut]
    next_cursor: str | None = None


class AuditOut(BaseModel):
    seq: int
    action: str
    actor_email: str | None
    target_type: str | None
    target_id: str | None
    details: dict
    created_at: datetime


class AuditPage(BaseModel):
    items: list[AuditOut]
    next_cursor: int | None = None


class ChainStatus(BaseModel):
    intact: bool
    checked: int
    first_broken_seq: int | None = None
