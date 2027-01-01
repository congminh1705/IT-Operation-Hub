import os
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from pathlib import Path
from unicodedata import normalize

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute

from app.health import router as health_router
from app.infrastructure.database import Database, create_database_engine
from app.infrastructure.observability import RequestTelemetry
from app.modules.assistant.service import AssistantProfile
from app.modules.attachments.storage import LocalStorage, PrivateStorage
from app.modules.auth.http import AuthSettings, auth_router, failure
from app.modules.auth.service import AuthService
from app.modules.organization.http import organization_router
from app.modules.organization.routing import error_response


def create_app(
    service: AuthService | None = None,
    settings: AuthSettings | None = None,
    *,
    assistant_readiness: Callable[[], bool] | None = None,
    assistant_profile: AssistantProfile | None = None,
    attachment_storage: PrivateStorage | None = None,
) -> FastAPI:
    if settings is None:
        blocklist_path = os.getenv("ITOH_PASSWORD_BLOCKLIST")
        blocked = (
            frozenset(
                normalize("NFC", line).casefold()
                for line in Path(blocklist_path)
                .read_text(encoding="utf-8")
                .splitlines()
                if line
            )
            if blocklist_path
            else frozenset()
        )
        settings = AuthSettings(
            frozenset(
                value.strip()
                for value in os.getenv("ITOH_AUTH_ORIGINS", "").split(",")
                if value.strip()
            ),
            secure_cookies=os.getenv("ITOH_AUTH_INSECURE_DEV") != "1",
            blocked_passwords=blocked,
        )
    dsn = os.getenv("ITOH_DATABASE_DSN")
    engine = (
        create_database_engine(dsn)
        if service is None and dsn and settings.origins
        else None
    )
    if engine is not None:
        service = AuthService(Database(engine))
    local_attachment_root = os.getenv("ITOH_PRIVATE_ATTACHMENT_ROOT")
    if attachment_storage is None and local_attachment_root:
        root = Path(local_attachment_root)
        if not root.is_absolute():
            raise ValueError("ITOH_PRIVATE_ATTACHMENT_ROOT must be an absolute path.")
        attachment_storage = LocalStorage(root)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            if engine is not None:
                engine.dispose()

    application = FastAPI(title="IT Operation Hub", lifespan=lifespan)

    application.add_middleware(RequestTelemetry)

    @application.exception_handler(RequestValidationError)
    async def validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        operation = getattr(request.scope.get("route"), "operation_id", None)
        if operation in {
            "listAudit",
            "listConversations",
            "createConversation",
            "getConversation",
            "deleteConversation",
            "listConversationMessages",
            "sendAssistantMessage",
            "prepareReplyDraftHandoff",
            "resolveAssistantManagementForm",
            "getAssistantWorkspaceActivity",
            "getRequesterDashboard",
            "getReports",
            "getCoordinationReport",
            "getProviderUsageReport",
            "getTechnicianDashboard",
            "getAssistantWorkspaceRun",
            "createTicketDraft",
            "createTicketActionPreview",
            "editTicketActionPreview",
            "confirmTicketAction",
            "getTicketActionOutcome",
            "editTicketDraft",
            "confirmTicketDraft",
            "getTicketDraftOutcome",
            "getAssistantSettings",
            "updateAssistantSettings",
            "listNotifications",
            "searchKnowledge",
            "getKnowledgeVersion",
            "createKnowledgeArticle",
            "createKnowledgeVersion",
            "publishKnowledge",
            "changeKnowledgeAccess",
            "getKnowledgeEditorial",
            "retireKnowledge",
            "uploadTicketAttachment",
            "listTicketAttachments",
            "downloadAttachment",
            "readNotification",
            "listTaskAllocationCandidates",
            "createAutomationPolicy",
            "getAutomationPolicy",
            "setAutomationPolicyState",
            "createWorkflowDraft",
            "getWorkflowVersion",
            "publishWorkflowVersion",
            "getTicket",
            "listTickets",
            "listTicketEvents",
            "changeTicketPriority",
            "createWorkforceSkill",
            "listWorkforce",
            "getWorkforce",
            "updateWorkforce",
            "getWorkforceAvailability",
            "recordAbsence",
            "createManualTicketPlan",
            "listTicketPlans",
            "listPlanVersions",
            "listTasks",
            "getTask",
            "assignTask",
            "lockTaskAssignment",
            "updateTaskProgress",
            "transitionTask",
            "updateUser",
            "previewUserHandover",
            "repairUserHandover",
            "setTeamMembership",
            "updateTeam",
            "previewTeamHandover",
        }:
            return error_response(422, "INVALID_INPUT")
        if operation == "getCsrf":
            return failure(422)
        return await request_validation_exception_handler(request, exc)

    application.include_router(health_router, prefix="/api/v1")
    application.include_router(auth_router(service, settings), prefix="/api/v1")
    application.include_router(
        organization_router(
            service,
            settings,
            assistant_readiness=assistant_readiness,
            assistant_profile=assistant_profile,
            attachment_storage=attachment_storage,
        ),
        prefix="/api/v1",
    )
    public_paths = {
        "/api/v1/health/live",
        "/api/v1/health/ready",
        "/api/v1/auth/csrf",
        "/api/v1/auth/login",
    }
    for route in application.routes:
        if isinstance(route, APIRoute):
            extra = dict(route.openapi_extra or {})
            extra.setdefault(
                "security",
                [] if route.path in public_paths else [{"SessionCookie": []}],
            )
            route.openapi_extra = extra
    return application


app = create_app()
