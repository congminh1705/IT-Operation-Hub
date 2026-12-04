"""Resolve trusted form metadata without accepting or submitting form values."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.modules.auth.models import Account
from app.modules.tickets.assignment import MANAGEMENT, TicketCommandRejected


class ManagementIntent(StrEnum):
    TICKET_ASSIGN = "ticket.assign"
    TASK_ASSIGN = "task.assign"
    TASK_LOCK = "task.lock"
    APPROVAL_DECIDE = "approval.decide"
    ASSET_CREATE = "asset.create"
    ASSET_EDIT = "asset.edit"
    ASSET_ASSIGN = "asset.assignment"
    ASSET_RETURN = "asset.return"
    ASSET_TRANSITION = "asset.transition"
    USER_CREATE = "admin.user_create"
    USER_UPDATE = "admin.user_update"
    USER_HANDOVER = "admin.user_handover"
    POLICY_EDIT = "policy.edit"
    WORKFORCE_ABSENCE = "workforce.absence"
    KNOWLEDGE = "knowledge.secure_form"
    COMPENSATION = "task.assignment_compensation"


type Destination = Literal[
    "tickets",
    "tasks",
    "approvals",
    "assets",
    "users",
    "automation",
    "workforce",
    "knowledge",
]


@dataclass(frozen=True)
class Form:
    destination: Destination
    admin_only: bool = False
    secure: bool = False
    operation: str | None = None


FORMS: dict[ManagementIntent, Form] = {
    ManagementIntent.TICKET_ASSIGN: Form("tickets", operation="assignTicket"),
    ManagementIntent.TASK_ASSIGN: Form("tasks", operation="assignTask"),
    ManagementIntent.TASK_LOCK: Form("tasks", operation="lockTaskAssignment"),
    ManagementIntent.APPROVAL_DECIDE: Form("approvals", operation="decideApproval"),
    ManagementIntent.ASSET_CREATE: Form(
        "assets", operation="createPlanningInventoryAsset"
    ),
    ManagementIntent.ASSET_EDIT: Form("assets", operation="updateAsset"),
    ManagementIntent.ASSET_ASSIGN: Form("assets", operation="assignAsset"),
    ManagementIntent.ASSET_RETURN: Form("assets", operation="returnAsset"),
    ManagementIntent.ASSET_TRANSITION: Form("assets", operation="transitionAsset"),
    ManagementIntent.USER_CREATE: Form(
        "users", admin_only=True, secure=True, operation="createUser"
    ),
    ManagementIntent.USER_UPDATE: Form(
        "users", admin_only=True, secure=True, operation="updateUser"
    ),
    ManagementIntent.USER_HANDOVER: Form("users", admin_only=True, secure=True),
    ManagementIntent.POLICY_EDIT: Form("automation"),
    ManagementIntent.WORKFORCE_ABSENCE: Form("workforce"),
    ManagementIntent.KNOWLEDGE: Form("knowledge"),
    ManagementIntent.COMPENSATION: Form("tasks"),
}


class ManagementFormRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    intent: ManagementIntent


class ManagementFormView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    form_key: ManagementIntent
    destination: Destination
    render_mode: Literal["NATIVE_FORM", "SECURE_HANDOFF", "UNSUPPORTED_HANDOFF"]
    operation_id: str | None
    confirmation_required: Literal[True]


def resolve_form(actor: Account, body: ManagementFormRequest) -> ManagementFormView:
    form = FORMS[body.intent]
    if actor.role not in MANAGEMENT or (form.admin_only and actor.role != "ADMIN"):
        raise TicketCommandRejected(403, "FORBIDDEN")
    mode: Literal["NATIVE_FORM", "SECURE_HANDOFF", "UNSUPPORTED_HANDOFF"]
    if form.operation is None:
        mode = "UNSUPPORTED_HANDOFF"
    elif form.secure:
        mode = "SECURE_HANDOFF"
    else:
        mode = "NATIVE_FORM"
    return ManagementFormView(
        form_key=body.intent,
        destination=form.destination,
        render_mode=mode,
        operation_id=form.operation,
        confirmation_required=True,
    )
