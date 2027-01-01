from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy.orm import Session

from app.modules.audit import AuditView, AuditViewPage, get_audit, search_audit
from app.modules.auth.http import (
    Error,
    session_cookie_dependency,
)
from app.modules.auth.models import Account
from app.modules.organization.routing import Rejected, RouteContext


def register(router: APIRouter, context: RouteContext) -> None:
    settings = context.settings
    query = context.query

    @router.get(
        "/audit/{id}",
        operation_id="getAuditEntry",
        response_model=AuditView,
        tags=["Operations"],
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 404, 422, 503)},
    )
    def audit_entry(id: UUID, request: Request) -> Response:
        return query(request, lambda db, actor: get_audit(db, actor, id), admin=False)

    @router.get(
        "/audit",
        operation_id="listAudit",
        response_model=AuditViewPage,
        tags=["Operations"],
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 422, 503)},
    )
    def list_audit(
        request: Request,
        page: Annotated[int, Query(ge=1, le=10_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
        q: Annotated[str | None, Query(min_length=1, max_length=80)] = None,
        actor_id: UUID | None = None,
        target_id: UUID | None = None,
    ) -> Response:
        def read(db: Session, actor: Account) -> AuditViewPage:
            if actor.role not in ("IT_MANAGER", "ADMIN"):
                raise Rejected(403, "FORBIDDEN")
            return search_audit(db, actor, page, page_size, q, actor_id, target_id)

        return query(request, read, admin=False)
