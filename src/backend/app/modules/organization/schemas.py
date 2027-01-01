from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.infrastructure.events import AuditReason
from app.modules.auth.http import UserView
from app.modules.organization.handover import HandoverItem


class NamedCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    name: str = Field(min_length=1, max_length=120)
    active: bool = True


class NamedUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    expectedVersion: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    active: bool | None = None
    reason: str = Field(min_length=10, max_length=1000)
    reason_code: AuditReason | None = None


class AssignmentOption(BaseModel):
    id: UUID
    name: str


class AssignmentMemberOption(AssignmentOption):
    team_id: UUID


class AssignmentOptions(BaseModel):
    teams: list[AssignmentOption]
    members: list[AssignmentMemberOption]


class NamedView(BaseModel):
    model_config = ConfigDict(from_attributes=True, extra="forbid")
    id: UUID
    name: str
    active: bool
    version: int


class NamedPage(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[NamedView]
    page: int
    page_size: int
    total: int


class TeamUpdate(NamedUpdate):
    intake: bool | None = None
    handover_team_id: UUID | None = Field(default=None, strict=False)
    handover_team_expectedVersion: int | None = Field(default=None, ge=1, strict=True)
    handover: list[HandoverItem] = Field(default_factory=list)


class TeamView(NamedView):
    intake: bool


class TeamPage(BaseModel):
    items: list[TeamView]
    page: int
    page_size: int
    total: int


class AccountAccessView(UserView):
    department_id: UUID | None
    handover_pending: bool


class AccountAccessPage(BaseModel):
    items: list[AccountAccessView]
    page: int
    page_size: int
    total: int


class MemberCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: UUID
    expectedVersion: int = Field(ge=1, strict=True)
    active: bool = Field(strict=True)
    reason: str = Field(min_length=10, max_length=1000)
    reason_code: AuditReason | None = None
    handover: list[HandoverItem] = Field(default_factory=list)


class MemberPage(BaseModel):
    items: list[UserView]
    page: int
    page_size: int
    total: int


class TeamReference(BaseModel):
    id: UUID
    version: int
    request_id: str
