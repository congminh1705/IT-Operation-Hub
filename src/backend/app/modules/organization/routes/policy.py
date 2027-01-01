from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.infrastructure.commands import (
    CommandResult,
)
from app.infrastructure.events import (
    Actor,
    SafeFacts,
    Target,
    write_audit,
)
from app.modules.auth.http import (
    Error,
    session_cookie_dependency,
)
from app.modules.auth.models import Account
from app.modules.organization.lookups import read_lookup
from app.modules.organization.routing import Rejected, RouteContext
from app.modules.organization.schemas import (
    NamedPage,
)
from app.modules.sla.policy import (
    PolicyRevision,
    PolicyUpdate,
    PolicyView,
    policy_revision,
    snapshot_policy,
)


def register(router: APIRouter, context: RouteContext) -> None:
    settings = context.settings
    query = context.query
    change = context.change

    @router.get("/sla/policy", operation_id="getSLAPolicy", response_model=PolicyView)
    def get_sla_policy(request: Request) -> Response:
        def read(db: Session, _: Account) -> PolicyView:
            snapshot = snapshot_policy(db)
            if snapshot is None:
                raise Rejected(503, "SLA_POLICY_UNAVAILABLE")
            return snapshot

        return query(request, read)

    @router.patch(
        "/sla/policy", operation_id="updateSLAPolicy", response_model=PolicyView
    )
    def publish_sla_policy(request: Request, body: PolicyUpdate) -> Response:
        def execute(db: Session, actor: Account) -> CommandResult:
            db.execute(text("SELECT pg_advisory_xact_lock(508002)"))
            latest = policy_revision(db)
            if latest is None:
                raise Rejected(503, "SLA_POLICY_UNAVAILABLE")
            if latest.version != body.expectedVersion:
                raise Rejected(409, "STALE_VERSION")
            reason = body.reason.strip()
            if len(reason) < 10:
                raise Rejected(422, "INVALID_CHANGE")
            row = PolicyRevision(
                id=uuid4(),
                version=latest.version + 1,
                priority_budgets=body.priority_budgets.model_dump(),
                reason=reason,
            )
            db.add(row)
            write_audit(
                db,
                actor=Actor("user", actor.id),
                action="sla.policy_publish",
                target=Target("sla_policy_revision", row.id),
                before=SafeFacts(version=latest.version),
                after=SafeFacts(
                    version=row.version,
                    reason_provided=True,
                    reason_code=body.reason_code,
                ),
            )
            return CommandResult(row.id, row.version)

        def read_result(db: Session, result: CommandResult) -> PolicyView:
            row = db.get(PolicyRevision, result.id)
            if row is None or row.version != result.version:
                raise Rejected(503, "SLA_POLICY_UNAVAILABLE")
            return row.snapshot()

        return change(
            request,
            "sla.policy.publish",
            body.model_dump(),
            execute,
            read_result,
            status=200,
        )

    @router.get(
        "/lookups",
        operation_id="listAllowedLookups",
        response_model=NamedPage,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 422, 503)},
    )
    def lookups(
        request: Request,
        kind: Literal[
            "own_department",
            "intake_teams",
            "ticket_categories",
            "automation_teams",
            "asset_recipients",
        ],
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        def read(db: Session, account: Account) -> NamedPage:
            return read_lookup(db, account, kind, page, page_size)

        return query(request, read, admin=False)
