from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy.orm import Session

from app.infrastructure.commands import (
    CommandResult,
)
from app.modules.auth.http import (
    COMMAND_HEADERS,
    Error,
    session_cookie_dependency,
)
from app.modules.notifications.read import (
    NotificationView,
    NotificationViewPage,
    list_notifications,
    mark_read,
    own_notification,
)
from app.modules.notifications.read import (
    project as project_notification,
)
from app.modules.organization.routing import RouteContext


def register(router: APIRouter, context: RouteContext) -> None:
    settings = context.settings
    configured = context.configured
    authorize = context.authorize
    query = context.query
    change = context.change

    @router.get(
        "/notifications",
        operation_id="listNotifications",
        tags=["Operations"],
        response_model=NotificationViewPage,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 422, 503)},
    )
    def notification_list(
        request: Request,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
        unread_only: bool = False,
    ) -> Response:
        return query(
            request,
            lambda db, actor: list_notifications(
                db, actor, page, page_size, unread_only=unread_only
            ),
            admin=False,
            consistent_snapshot=True,
        )

    @router.post(
        "/notifications/{id}/read",
        operation_id="readNotification",
        tags=["Operations"],
        response_model=NotificationView,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def notification_read(request: Request, id: UUID) -> Response:
        def project(db: Session, result: CommandResult) -> NotificationView:
            actor = authorize(db, request, admin=False, write=True)
            return project_notification(
                db, actor, own_notification(db, actor, result.id)
            )

        return change(
            request,
            "notification.read",
            {"id": str(id)},
            lambda db, actor: mark_read(db, actor, id, configured().clock),
            project,
            status=200,
            admin=False,
        )
