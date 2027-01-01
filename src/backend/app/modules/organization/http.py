from collections.abc import Callable

from fastapi import APIRouter

from app.modules.assistant import service as assistant_service
from app.modules.attachments.storage import (
    PrivateStorage,
)
from app.modules.auth.http import (
    AuthSettings,
)
from app.modules.auth.service import (
    AuthService,
)
from app.modules.organization.routes import (
    assets,
    assistant,
    audit,
    automation,
    catalog,
    knowledge,
    notifications,
    policy,
    reports,
    tickets,
    users,
    work,
    workforce,
)
from app.modules.organization.routing import RouteContext


def organization_router(
    service: AuthService | None,
    settings: AuthSettings,
    *,
    assistant_readiness: Callable[[], bool] | None = None,
    assistant_profile: assistant_service.AssistantProfile | None = None,
    attachment_storage: PrivateStorage | None = None,
) -> APIRouter:
    router = APIRouter(tags=["Administration"])

    context = RouteContext(
        service, settings, assistant_readiness, assistant_profile, attachment_storage
    )
    reports.register(router, context)
    assistant.register(router, context)
    audit.register(router, context)
    notifications.register(router, context)
    workforce.register(router, context)
    assets.register(router, context)
    knowledge.register(router, context)
    automation.register(router, context)
    work.register(router, context)
    users.register(router, context)
    tickets.register(router, context)
    catalog.register(router, context)
    policy.register(router, context)
    return router
