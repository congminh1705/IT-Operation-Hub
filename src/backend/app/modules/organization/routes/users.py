import re
from typing import Annotated
from unicodedata import normalize
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request, Response
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.infrastructure.clock import read_utc
from app.infrastructure.commands import (
    CommandResult,
)
from app.infrastructure.events import (
    Actor,
    SafeFacts,
    Target,
    write_audit,
)
from app.infrastructure.openapi import inline_model_schema
from app.modules.auth.http import (
    COMMAND_HEADERS,
    Error,
    session_cookie_dependency,
    user_view,
)
from app.modules.auth.models import Account
from app.modules.auth.service import (
    TEMPORARY_LIFETIME,
    normalize_identity,
)
from app.modules.organization.access import (
    UserUpdate,
    update_account,
)
from app.modules.organization.containment import WorkAccessHold, open_holds
from app.modules.organization.handover import (
    HandoverCommand,
    HandoverView,
    preview_handover,
    repair_handover,
)
from app.modules.organization.models import Department
from app.modules.organization.routing import Rejected, RouteContext, error_response
from app.modules.organization.schemas import (
    AccountAccessPage,
    AccountAccessView,
)
from app.modules.users.provisioning import (
    ProvisionedAccountView,
    ProvisioningVerification,
    UserCreate,
)


def register(router: APIRouter, context: RouteContext) -> None:
    settings = context.settings
    configured = context.configured
    authorize = context.authorize
    query = context.query
    change = context.change

    @router.get(
        "/users",
        operation_id="listUsers",
        tags=["Administration"],
        response_model=AccountAccessPage,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 503)},
    )
    def list_users(
        request: Request,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        def read(db: Session, _: Account) -> AccountAccessPage:
            total = db.scalar(select(func.count()).select_from(Account)) or 0
            rows = db.scalars(
                select(Account)
                .order_by(Account.email, Account.id)
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
            held = set(
                db.scalars(
                    select(WorkAccessHold.account_id).where(
                        WorkAccessHold.account_id.in_([row.id for row in rows]),
                        WorkAccessHold.released_at.is_(None),
                    )
                )
            )
            return AccountAccessPage(
                items=[
                    AccountAccessView(
                        **user_view(row).model_dump(),
                        department_id=row.department_id,
                        handover_pending=row.id in held,
                    )
                    for row in rows
                ],
                page=page,
                page_size=page_size,
                total=total,
            )

        return query(request, read)

    @router.patch(
        "/users/{id}",
        operation_id="updateUser",
        tags=["Administration"],
        response_model=AccountAccessView,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def update_user(id: UUID, request: Request, body: UserUpdate) -> Response:
        def project(db: Session, result: CommandResult) -> AccountAccessView:
            account = db.get(Account, result.id)
            if account is None:
                raise Rejected(404, "NOT_FOUND")
            return AccountAccessView(
                **user_view(account).model_dump(),
                department_id=account.department_id,
                handover_pending=bool(open_holds(db, account.id)),
            )

        return change(
            request,
            "account.access_change",
            {"id": str(id), **body.model_dump(mode="json", exclude_unset=True)},
            lambda db, actor: update_account(db, actor, id, body, configured().clock),
            project,
            status=200,
        )

    @router.get(
        "/users/{id}/handover",
        operation_id="previewUserHandover",
        tags=["Administration"],
        response_model=HandoverView,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 404, 422, 503)},
    )
    def preview_user_handover(id: UUID, request: Request) -> Response:
        return query(request, lambda db, _: preview_handover(db, id))

    @router.post(
        "/users/{id}/handover",
        operation_id="repairUserHandover",
        tags=["Administration"],
        response_model=HandoverView,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def repair_user_handover(
        id: UUID, request: Request, body: HandoverCommand
    ) -> Response:
        return change(
            request,
            "account.handover_repair",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: repair_handover(db, actor, id, body, configured().clock),
            lambda db, result: preview_handover(db, result.id),
            status=200,
        )

    @router.post(
        "/users",
        operation_id="createUser",
        response_model=ProvisionedAccountView,
        status_code=201,
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {"schema": inline_model_schema(UserCreate)},
                },
            }
        },
    )
    async def create_user(request: Request) -> Response:
        def authorize_entry() -> None:
            with configured().database.transaction() as db:
                authorize(db, request, admin=True, write=True)

        try:
            await run_in_threadpool(authorize_entry)
        except Rejected as exc:
            return error_response(exc.status, exc.code)
        except SQLAlchemyError:
            return error_response(503, "UNAVAILABLE")

        # Parse manually to keep validation errors from echoing credential input.
        if (
            request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            != "application/json"
        ):
            return error_response(422, "INVALID_INPUT")
        payload = bytearray()
        async for chunk in request.stream():
            if len(payload) + len(chunk) > 4096:
                return error_response(422, "INVALID_INPUT")
            payload.extend(chunk)
        try:
            body = UserCreate.model_validate_json(bytes(payload))
        except ValidationError:
            return error_response(422, "INVALID_INPUT")
        name = body.display_name.strip()
        email = normalize_identity(body.email)
        secret = normalize("NFC", body.initial_password)
        if (
            not name
            or chr(0) in name
            or len(email) > 254
            or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email)
        ):
            return error_response(422, "INVALID_INPUT")

        def verification(db: Session) -> ProvisioningVerification:
            proof = db.get(
                ProvisioningVerification, body.verification_id, with_for_update=True
            )
            if (
                proof is None
                or not proof.active
                or proof.email != email
                or proof.department_id != body.department_id
                or proof.role != body.role
            ):
                raise Rejected(403, "VERIFICATION_REQUIRED")
            verifier = db.get(Account, proof.verified_by)
            if verifier is None or not verifier.active or verifier.role != "ADMIN":
                raise Rejected(403, "VERIFICATION_REQUIRED")
            if body.role != "REQUESTER" and proof.elevated_approval_id is None:
                raise Rejected(403, "ROLE_APPROVAL_REQUIRED")
            return proof

        def execute(db: Session, actor: Account) -> CommandResult:
            service = configured()
            if not settings.blocked_passwords:
                raise Rejected(503, "PASSWORD_POLICY_UNAVAILABLE")
            if (
                not 15 <= len(secret) <= 128
                or secret.casefold() in settings.blocked_passwords
            ):
                raise Rejected(422, "INVALID_INITIAL_PASSWORD")
            proof = verification(db)
            if proof.consumed_account_id is not None:
                raise Rejected(409, "VERIFICATION_USED")
            department = db.get(Department, body.department_id, with_for_update=True)
            if department is None or not department.active:
                raise Rejected(422, "DEPARTMENT_UNAVAILABLE")
            identifier = uuid4()
            row = Account(
                id=identifier,
                email=email,
                display_name=name,
                role=body.role,
                department_id=department.id,
                active=True,
                version=1,
                password_hash=service.hasher.hash(secret),
                temporary_until=read_utc(service.clock) + TEMPORARY_LIFETIME,
            )
            db.add(row)
            db.flush()
            proof.consumed_account_id = identifier
            write_audit(
                db,
                actor=Actor("user", actor.id),
                action="user.provision",
                target=Target("account", identifier),
                before=SafeFacts(),
                after=SafeFacts(
                    active=True,
                    version=1,
                    verification_id=proof.id,
                    approval_id=proof.elevated_approval_id,
                ),
                clock=service.clock,
            )
            return CommandResult(identifier, 1)

        def project(db: Session, result: CommandResult) -> ProvisionedAccountView:
            proof = verification(db)
            row = db.get(Account, result.id)
            if (
                proof.consumed_account_id != result.id
                or row is None
                or not row.active
                or row.version != result.version
                or row.password_hash is None
                or row.temporary_until is None
                or row.temporary_until <= read_utc(configured().clock)
                or not configured().verify(row.password_hash, secret)
            ):
                raise Rejected(409, "REPLAY_STALE")
            return ProvisionedAccountView.model_validate(row)

        return await run_in_threadpool(
            change,
            request,
            "user.provision",
            {
                "verification_id": str(body.verification_id),
                "email": email,
                "display_name": name,
                "department_id": str(body.department_id),
                "role": body.role,
            },
            execute,
            project,
            status=201,
        )
