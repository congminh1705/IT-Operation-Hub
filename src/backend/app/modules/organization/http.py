import asyncio
import json
import os
import re
from base64 import b64decode
from collections.abc import Callable
from datetime import date
from hashlib import sha256
from hmac import compare_digest
from io import BytesIO
from pathlib import Path
from typing import Annotated, Any, Literal, cast
from unicodedata import normalize
from urllib.parse import quote
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.infrastructure.clock import read_utc
from app.infrastructure.commands import (
    CommandResult,
    IdempotencyConflict,
    JsonValue,
    run_idempotent,
)
from app.infrastructure.events import (
    Actor,
    AuditReason,
    SafeFacts,
    Target,
    enqueue_event,
    write_audit,
)
from app.infrastructure.openapi import inline_model_schema
from app.modules.assets.catalog import (
    AssetDetail,
    AssetMetadataUpdate,
    AssetPage,
    AssetRecord,
    AssetScope,
    AssignmentPage,
    asset_assignments,
    asset_detail,
    asset_tickets,
    search_assets,
    update_asset_metadata,
)
from app.modules.assets.inventory import (
    InventoryAssetView,
    InventoryCreate,
    create_inventory_asset,
    inventory_asset_view,
)
from app.modules.assets.lifecycle import (
    AssetIssue,
    AssetReturn,
    AssetTransition,
    issue_asset,
    return_asset,
    transition_asset,
)
from app.modules.assets.planning import (
    PlanningInventoryRequest,
    PlanningInventoryView,
    preview_inventory,
)
from app.modules.assistant import management_forms, workspace
from app.modules.assistant import service as assistant
from app.modules.assistant import storage as chats
from app.modules.assistant import task_actions as task_cards
from app.modules.assistant import ticket_actions as card_actions
from app.modules.assistant import ticket_drafts as drafts
from app.modules.assistant.report_facts import (
    ReportFacts,
    ReportFactsQuery,
    read_report_facts,
)
from app.modules.assistant.ticket_assistance import DraftHandoff, DraftInsertion
from app.modules.attachments import service as attachments
from app.modules.attachments.storage import (
    MAX_BYTES,
    MAX_FILES,
    InvalidAttachment,
    LocalStorage,
    PrivateStorage,
    Upload,
    validate,
)
from app.modules.audit import AuditView, AuditViewPage, get_audit, search_audit
from app.modules.auth.http import (
    COMMAND_HEADERS,
    AuthSettings,
    Error,
    UserView,
    session_cookie_dependency,
    user_view,
)
from app.modules.auth.models import Account
from app.modules.auth.service import (
    TEMPORARY_LIFETIME,
    AuthService,
    normalize_identity,
    revoke_account_sessions,
    session_csrf,
)
from app.modules.automation.approvals import (
    ApprovalDecision,
    ApprovalPage,
    ApprovalView,
    decide,
    get_approval,
    list_approvals,
)
from app.modules.automation.policies import (
    AutomationPolicyPage,
    AutomationPolicyView,
    PolicyCreate,
    PolicyState,
    create_policy,
    get_policy,
    list_policies,
    set_policy_state,
)
from app.modules.automation.run_recovery import RunAccepted, RunRecovery, recover_run
from app.modules.automation.runs import RunView, RunViewPage, get_run, list_runs
from app.modules.automation.workflows import (
    WorkflowDraft,
    WorkflowExecutionView,
    WorkflowPublish,
    WorkflowVersionPage,
    WorkflowVersionView,
    create_draft,
    get_version,
    list_versions,
    publish_version,
    task_workflow,
)
from app.modules.knowledge import retrieval
from app.modules.knowledge import sources as knowledge
from app.modules.knowledge.vector_retrieval import KnowledgeAnswer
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
from app.modules.organization.access import (
    UserUpdate,
    update_account,
)
from app.modules.organization.containment import WorkAccessHold, open_holds
from app.modules.organization.handover import (
    HandoverCommand,
    HandoverItem,
    HandoverView,
    TeamHandoverView,
    affected_work,
    apply_handover,
    apply_team_handover,
    describe_work,
    preview_handover,
    repair_handover,
)
from app.modules.organization.models import Department, Team, TeamMember
from app.modules.organization.team_scope import lock_team_configuration
from app.modules.reports.coordination import (
    CoordinationFilters,
    CoordinationReport,
    coordination_report,
)
from app.modules.reports.tickets import (
    ReportFilters,
    ReportMetric,
    ReportPeriodFilters,
    TicketMetricReport,
    ticket_report,
)
from app.modules.reports.usage import UsageReport, usage_report
from app.modules.reports.warranty import WarrantyMetricReport, warranty_report
from app.modules.sla.policy import (
    PolicyRevision,
    PolicyUpdate,
    PolicyView,
    Priority,
    policy_revision,
    snapshot_policy,
)
from app.modules.tickets.assignment import (
    TicketAssignment,
    TicketCommandRejected,
    assign_ticket,
)
from app.modules.tickets.categories import TicketCategory
from app.modules.tickets.conversation import (
    CommentCreate,
    CommentPage,
    CommentView,
    comment_result,
    create_comment,
    list_comments,
)
from app.modules.tickets.dashboard import RequesterDashboard, requester_dashboard
from app.modules.tickets.intake import (
    IntakeRejected,
    TicketCreate,
    ticket_create_schema,
)
from app.modules.tickets.lifecycle import TicketTransition, transition_ticket
from app.modules.tickets.models import Ticket
from app.modules.tickets.priority import PriorityCommand, change_priority
from app.modules.tickets.read import (
    ListScope,
    Status,
    TicketAccess,
    TicketInternal,
    TicketPage,
    TicketSort,
    get_ticket,
    search_tickets,
)
from app.modules.tickets.service import (
    TicketPublic,
    TicketStatus,
    create_text_ticket,
    public_ticket,
)
from app.modules.tickets.timeline import TicketEventPage, list_ticket_events
from app.modules.users.provisioning import (
    ProvisionedAccountView,
    ProvisioningVerification,
    UserCreate,
)
from app.modules.work_management.allocation import (
    AssignmentCompensation,
    LockCommand,
    TaskAssignment,
    TaskProgress,
    assign_task,
    compensate_assignment,
    set_assignment_lock,
    update_task_progress,
)
from app.modules.work_management.dashboard import (
    TechnicianDashboard,
    technician_dashboard,
)
from app.modules.work_management.feasibility import (
    CandidatePage,
    WorkAction,
    task_candidates,
)
from app.modules.work_management.lifecycle import TaskTransition, transition_task
from app.modules.work_management.plans import PlanActivation, activate_plan
from app.modules.work_management.service import (
    ManualPlanCreate,
    PlanPage,
    PlanView,
    TaskPage,
    TaskStatus,
    TaskView,
    create_manual_plan,
    created_plan,
    get_task,
    list_plans,
    list_tasks,
)
from app.modules.workforce.availability import (
    AbsenceCreate,
    AbsenceReference,
    AvailabilityView,
    CalendarUpdate,
    absence_reference,
    get_availability,
    record_absence,
    update_calendar,
)
from app.modules.workforce.models import Skill
from app.modules.workforce.skills import (
    SkillCatalog,
    SkillCreate,
    SkillView,
    WorkforceDetail,
    WorkforcePage,
    WorkforceRejected,
    WorkforceUpdate,
    WorkforceView,
    catalog_scope,
    create_skill,
    get_workforce,
    list_workforce,
    update_workforce,
)


class Rejected(Exception):
    def __init__(self, status: int, code: str) -> None:
        self.status = status
        self.code = code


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


def normalized_name(value: str) -> tuple[str, str]:
    name = " ".join(normalize("NFKC", value).split())
    key = name.casefold()
    if not name or len(name) > 120 or len(key) > 240 or "\0" in name:
        raise Rejected(422, "INVALID_NAME")
    return name, key


def error_response(status: int, code: str) -> JSONResponse:
    return JSONResponse(
        {
            "code": code,
            "message": {
                401: "Phi?n kh?ng h?p l?.",
                403: "B?n kh?ng c? quy?n th?c hi?n y?u c?u n?y.",
                404: "Kh?ng t?m th?y b?n ghi.",
                409: "D? li?u xung ??t. Vui l?ng ki?m tra l?i.",
                422: "D? li?u kh?ng h?p l?.",
                503: "D?ch v? t?m th?i kh?ng kh? d?ng.",
            }[status],
            "request_id": str(uuid4()),
        },
        status_code=status,
        headers={"Cache-Control": "no-store"},
    )


class AttachmentUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    filename: str = Field(max_length=255)
    media_type: str = Field(max_length=32)
    content_base64: str = Field(max_length=4 * ((MAX_BYTES + 2) // 3))


class AttachmentUploadBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    files: list[AttachmentUpload] = Field(min_length=1, max_length=MAX_FILES)


def attachment_upload_schema() -> dict[str, object]:
    schema = AttachmentUploadBatch.model_json_schema()
    definitions = schema.pop("$defs")
    schema["properties"]["files"]["items"] = definitions["AttachmentUpload"]
    return schema


def organization_router(
    service: AuthService | None,
    settings: AuthSettings,
    *,
    assistant_readiness: Callable[[], bool] | None = None,
    assistant_profile: assistant.AssistantProfile | None = None,
    attachment_storage: PrivateStorage | None = None,
) -> APIRouter:
    router = APIRouter(tags=["Administration"])

    def configured() -> AuthService:
        if service is None:
            raise Rejected(503, "UNAVAILABLE")
        return service

    def authorize(
        db: Session, request: Request, *, admin: bool = False, write: bool = False
    ) -> Account:
        token = request.cookies.get(settings.session_cookie)
        account = (
            configured().account_in_transaction(db, token, lock_account=write)
            if token
            else None
        )
        if account is None:
            raise Rejected(401, "SESSION_INVALID")
        if admin and account.role != "ADMIN":
            raise Rejected(403, "FORBIDDEN")
        if write:
            assert token is not None
            origins = request.headers.getlist("origin")
            csrf = request.headers.getlist("x-csrf-token")
            if (
                len(origins) != 1
                or origins[0] not in settings.origins
                or len(csrf) != 1
                or not compare_digest(session_csrf(token).encode(), csrf[0].encode())
            ):
                raise Rejected(403, "FORBIDDEN")
        return account

    def query(
        request: Request,
        callback: Callable[[Session, Account], BaseModel],
        *,
        admin: bool = True,
        consistent_snapshot: bool = False,
    ) -> Response:
        try:
            with configured().database.transaction() as db:
                if consistent_snapshot:
                    db.connection(execution_options={"isolation_level": "REPEATABLE READ"})
                result = callback(db, authorize(db, request, admin=admin))
                return JSONResponse(
                    result.model_dump(mode="json"),
                    headers={"Cache-Control": "no-store"},
                )
        except (Rejected, TicketCommandRejected, WorkforceRejected) as exc:
            return error_response(exc.status, exc.code)
        except SQLAlchemyError:
            return error_response(503, "UNAVAILABLE")

    assistant_errors: dict[int | str, dict[str, Any]] = {
        code: {"model": Error} for code in (401, 403, 404, 409, 422, 503)
    }

    @router.get(
        "/assistant/report-facts",
        operation_id="getAssistantReportFacts",
        response_model=ReportFacts,
        tags=["Operations"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
    )
    def assistant_report_facts(request: Request, filters: Annotated[ReportFactsQuery, Query()]) -> Response:
        from app.modules.reports.tickets import ReportPeriodFilters

        period = ReportPeriodFilters.model_validate(filters.model_dump(include=set(ReportPeriodFilters.model_fields)))
        details = ReportFilters.model_validate(filters.model_dump()) if filters.metric_id in {metric.value for metric in ReportMetric} else None
        if details is None and any(getattr(filters, key) is not None for key in ("day", "state", "priority", "assignee", "warranty_bucket")):
            raise Rejected(422, "INVALID_REPORT_FILTER")
        return query(request, lambda db, actor: read_report_facts(db, actor, filters.metric_id, period, read_utc(configured().clock), detailed_filters=details), admin=False, consistent_snapshot=True)

    @router.get(
        "/reports",
        operation_id="getReports",
        response_model=TicketMetricReport | WarrantyMetricReport,
        tags=["Operations"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
    )
    def read_report(request: Request, filters: Annotated[ReportFilters, Query()]) -> Response:
        report = warranty_report if filters.metric_id == ReportMetric.WARRANTY else ticket_report
        return query(
            request,
            lambda db, actor: report(db, actor, filters, read_utc(configured().clock)),
            admin=False,
            consistent_snapshot=True,
        )

    @router.get(
        "/reports/coordination",
        operation_id="getCoordinationReport",
        response_model=CoordinationReport,
        tags=["Operations"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
    )
    def read_coordination_report(
        request: Request, filters: Annotated[CoordinationFilters, Query()]
    ) -> Response:
        return query(
            request,
            lambda db, actor: coordination_report(db, actor, filters, read_utc(configured().clock)),
            admin=False,
            consistent_snapshot=True,
        )

    @router.get(
        "/reports/usage",
        operation_id="getProviderUsageReport",
        response_model=UsageReport,
        tags=["Operations"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
    )
    def read_provider_usage_report(
        request: Request, filters: Annotated[ReportPeriodFilters, Query()]
    ) -> Response:
        return query(
            request,
            lambda db, actor: usage_report(db, actor, filters, read_utc(configured().clock)),
            consistent_snapshot=True,
        )

    @router.get(
        "/dashboards/requester",
        operation_id="getRequesterDashboard",
        response_model=RequesterDashboard,
        tags=["Dashboards"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
    )
    def read_requester_dashboard(
        request: Request,
        request_page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        asset_page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        return query(
            request,
            lambda db, actor: requester_dashboard(
                db, actor, read_utc(configured().clock), request_page, asset_page, page_size
            ),
            admin=False,
            consistent_snapshot=True,
        )

    @router.get(
        "/dashboards/technician",
        operation_id="getTechnicianDashboard",
        response_model=TechnicianDashboard,
        tags=["Dashboards"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
    )
    def read_technician_dashboard(
        request: Request,
        assigned_page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        unclaimed_page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        risk_page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        breach_page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        task_page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        return query(
            request,
            lambda db, actor: technician_dashboard(
                db, actor, read_utc(configured().clock),
                assigned_page, unclaimed_page, risk_page, breach_page, task_page, page_size,
            ),
            admin=False,
            consistent_snapshot=True,
        )

    @router.get(
        "/assistant/conversations",
        operation_id="listConversations",
        response_model=chats.ConversationPage,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
    )
    def assistant_conversations(
        request: Request,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        return query(
            request,
            lambda db, actor: chats.list_conversations(db, actor, page, page_size),
            admin=False,
        )

    @router.post(
        "/assistant/conversations",
        operation_id="createConversation",
        status_code=201,
        response_model=chats.ConversationView,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def assistant_create(request: Request, body: chats.ConversationCreate) -> Response:
        return change(
            request,
            "assistant.create",
            body.model_dump(mode="json"),
            lambda db, actor: chats.create_conversation(db, actor, body),
            lambda db, result: chats.conversation_view(
                db, authorize(db, request), result.id
            ),
            status=201,
            admin=False,
        )

    @router.get(
        "/assistant/conversations/{id}",
        operation_id="getConversation",
        response_model=chats.ConversationView,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
    )
    def assistant_conversation(request: Request, id: UUID) -> Response:
        return query(
            request,
            lambda db, actor: chats.conversation_view(db, actor, id),
            admin=False,
        )

    @router.delete(
        "/assistant/conversations/{id}",
        operation_id="deleteConversation",
        status_code=204,
        response_class=Response,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def assistant_delete(request: Request, id: UUID) -> Response:
        result = change(
            request,
            "assistant.delete",
            {"id": str(id)},
            lambda db, actor: chats.delete_conversation(
                db, actor, id, read_utc(configured().clock)
            ),
            lambda db, result: chats.ConversationView.model_validate(
                chats.own_conversation(
                    db, authorize(db, request), result.id, allow_deleted=True
                )
            ),
            status=200,
            admin=False,
        )
        if result.status_code == 200:
            return Response(status_code=204, headers={"Cache-Control": "no-store"})
        return result

    @router.get(
        "/assistant/conversations/{id}/messages",
        operation_id="listConversationMessages",
        response_model=chats.AssistantResultPage,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
    )
    def assistant_history(
        request: Request,
        id: UUID,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        return query(
            request,
            lambda db, actor: assistant.history(
                db, actor, id, read_utc(configured().clock), page, page_size
            ),
            admin=False,
        )

    @router.post(
        "/assistant/conversations/{id}/messages",
        operation_id="sendAssistantMessage",
        response_model=chats.AssistantResult,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    async def assistant_message(
        request: Request, id: UUID, body: chats.AssistantMessage
    ) -> Response:
        try:
            auth = configured()
            clock = auth.clock

            def begin() -> tuple[UUID, assistant.TurnStart]:
                with auth.database.transaction() as db:
                    current = authorize(db, request, write=True)
                    keys = request.headers.getlist("idempotency-key")
                    if len(keys) != 1 or not keys[0].strip() or len(keys[0]) > 128:
                        raise Rejected(422, "INVALID_IDEMPOTENCY_KEY")
                    return current.id, assistant.start_turn(
                        db,
                        current,
                        id,
                        keys[0],
                        body,
                        assistant_profile,
                        read_utc(clock),
                    )

            actor_id, started = await run_in_threadpool(begin)
            if started.replay is not None:
                result = started.replay
            else:
                assert assistant_profile is not None
                try:
                    async with asyncio.timeout(75):
                        answer = await assistant.generate(
                            auth.database,
                            actor_id,
                            started.id,
                            started.search_query or body.content,
                            started.visibility,
                            assistant_profile,
                            clock,
                        )
                except TimeoutError:
                    answer = KnowledgeAnswer("unavailable")

                def complete() -> chats.AssistantResult:
                    with auth.database.transaction() as db:
                        current = authorize(db, request, write=True)
                        if current.id != actor_id:
                            raise Rejected(404, "NOT_FOUND")
                        return assistant.finish_turn(
                            db,
                            current,
                            id,
                            started.id,
                            answer,
                            assistant_profile,
                            read_utc(clock),
                        )

                result = await run_in_threadpool(complete)
            return JSONResponse(
                result.model_dump(mode="json"), headers={"Cache-Control": "no-store"}
            )
        except (Rejected, TicketCommandRejected) as exc:
            return error_response(exc.status, exc.code)
        except SQLAlchemyError:
            return error_response(503, "UNAVAILABLE")

    @router.post(
        "/assistant/conversations/{id}/draft-handoff",
        operation_id="prepareReplyDraftHandoff",
        response_model=DraftHandoff, tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)], responses=assistant_errors,
        openapi_extra={"parameters": [header for header in COMMAND_HEADERS if header["name"] != "Idempotency-Key"]},
    )
    def assistant_draft_handoff(request: Request, id: UUID, body: DraftInsertion) -> Response:
        try:
            with configured().database.transaction() as db:
                actor = authorize(db, request, write=True)
                result = assistant.draft_handoff(db, actor, id, body, read_utc(configured().clock))
                return JSONResponse(result.model_dump(mode="json"), headers={"Cache-Control": "no-store"})
        except (Rejected, TicketCommandRejected) as exc:
            return error_response(exc.status, exc.code)
        except SQLAlchemyError:
            return error_response(503, "UNAVAILABLE")

    @router.post(
        "/assistant/ticket-actions",
        operation_id="createTicketActionPreview",
        status_code=201,
        response_model=card_actions.ActionView,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def prepare_ticket_action(
        request: Request, body: card_actions.ActionCreate
    ) -> Response:
        clock = configured().clock
        return change(
            request,
            "assistant.ticket_action.prepare",
            body.model_dump(mode="json"),
            lambda db, actor: card_actions.prepare(db, actor, body, read_utc(clock)),
            lambda db, result: card_actions.preview(
                db, authorize(db, request), result, read_utc(clock)
            ),
            status=201,
            admin=False,
        )

    @router.patch(
        "/assistant/ticket-actions/{id}",
        operation_id="editTicketActionPreview",
        response_model=card_actions.ActionView,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def edit_ticket_action(
        request: Request, id: UUID, body: card_actions.ActionEdit
    ) -> Response:
        clock = configured().clock
        return change(
            request,
            "assistant.ticket_action.edit",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: card_actions.edit(db, actor, id, body, read_utc(clock)),
            lambda db, result: card_actions.preview(
                db, authorize(db, request), result, read_utc(clock)
            ),
            status=200,
            admin=False,
        )

    @router.post(
        "/assistant/ticket-actions/{id}/confirm",
        operation_id="confirmTicketAction",
        response_model=card_actions.ActionOutcome,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def confirm_ticket_action(
        request: Request, id: UUID, body: card_actions.ActionConfirm
    ) -> Response:
        clock = configured().clock
        return change(
            request,
            "assistant.ticket_action.confirm",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: card_actions.confirm(db, actor, id, body, clock),
            lambda db, result: card_actions.outcome(
                db, authorize(db, request), result.id
            ),
            status=200,
            admin=False,
        )

    @router.get(
        "/assistant/ticket-actions/{id}/outcome",
        operation_id="getTicketActionOutcome",
        response_model=card_actions.ActionOutcome,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
    )
    def ticket_action_outcome(request: Request, id: UUID) -> Response:
        return query(
            request, lambda db, actor: card_actions.outcome(db, actor, id), admin=False
        )

    @router.post(
        "/assistant/task-actions",
        operation_id="createTaskActionPreview",
        status_code=201,
        response_model=task_cards.TaskActionView,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def prepare_task_action(
        request: Request, body: task_cards.TaskActionCreate
    ) -> Response:
        clock = configured().clock
        return change(
            request,
            "assistant.task_action.prepare",
            body.model_dump(mode="json"),
            lambda db, actor: task_cards.prepare(db, actor, body, read_utc(clock)),
            lambda db, result: task_cards.preview(
                db, authorize(db, request), result, read_utc(clock)
            ),
            status=201,
            admin=False,
        )

    @router.patch(
        "/assistant/task-actions/{id}",
        operation_id="editTaskActionPreview",
        response_model=task_cards.TaskActionView,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def edit_task_action(
        request: Request, id: UUID, body: task_cards.TaskActionEdit
    ) -> Response:
        clock = configured().clock
        return change(
            request,
            "assistant.task_action.edit",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: task_cards.edit(db, actor, id, body, read_utc(clock)),
            lambda db, result: task_cards.preview(
                db, authorize(db, request), result, read_utc(clock)
            ),
            status=200,
            admin=False,
        )

    @router.post(
        "/assistant/task-actions/{id}/confirm",
        operation_id="confirmTaskAction",
        response_model=task_cards.TaskActionOutcome,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def confirm_task_action(
        request: Request, id: UUID, body: card_actions.ActionConfirm
    ) -> Response:
        clock = configured().clock
        return change(
            request,
            "assistant.task_action.confirm",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: task_cards.confirm(
                db, actor, id, body.expectedVersion, body.preview_digest, clock
            ),
            lambda db, result: task_cards.outcome(
                db, authorize(db, request), result.id
            ),
            status=200,
            admin=False,
        )

    @router.get(
        "/assistant/task-actions/{id}/outcome",
        operation_id="getTaskActionOutcome",
        response_model=task_cards.TaskActionOutcome,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
    )
    def task_action_outcome(request: Request, id: UUID) -> Response:
        return query(
            request, lambda db, actor: task_cards.outcome(db, actor, id), admin=False
        )

    @router.post(
        "/assistant/management-forms",
        operation_id="resolveAssistantManagementForm",
        response_model=management_forms.ManagementFormView,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
    )
    def assistant_management_form(
        request: Request, body: management_forms.ManagementFormRequest
    ) -> Response:
        return query(
            request, lambda _, actor: management_forms.resolve_form(actor, body), admin=False
        )

    @router.get(
        "/assistant/workspace/activity",
        operation_id="getAssistantWorkspaceActivity",
        response_model=workspace.WorkspaceActivity,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
    )
    def assistant_workspace_activity(
        request: Request,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=50)] = 20,
        ticket_id: UUID | None = None,
    ) -> Response:
        return query(
            request,
            lambda db, actor: workspace.workspace_activity(db, actor, page, page_size, ticket_id),
            admin=False,
        )

    @router.get(
        "/assistant/workspace/runs/{id}",
        operation_id="getAssistantWorkspaceRun",
        response_model=workspace.WorkspaceRunDetail,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
    )
    def assistant_workspace_run(request: Request, id: UUID) -> Response:
        return query(
            request, lambda db, actor: workspace.workspace_run(db, actor, id), admin=False
        )

    @router.get(
        "/assistant/availability",
        operation_id="getAssistantAvailability",
        response_model=chats.AssistantAvailability,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
    )
    def assistant_availability(request: Request) -> Response:
        def read(db: Session, _: Account) -> chats.AssistantAvailability:
            settings = assistant.settings_view(db, assistant_profile, read_utc(configured().clock))
            return chats.AssistantAvailability(enabled=settings.enabled, available=settings.available)
        return query(request, read, admin=False)

    @router.get(
        "/admin/assistant",
        operation_id="getAssistantSettings",
        response_model=chats.AssistantSettings,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
    )
    def assistant_settings(request: Request) -> Response:
        return query(
            request,
            lambda db, _: assistant.settings_view(
                db, assistant_profile, read_utc(configured().clock)
            ),
        )

    @router.patch(
        "/admin/assistant",
        operation_id="updateAssistantSettings",
        response_model=chats.AssistantSettings,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def assistant_settings_update(
        request: Request, body: chats.AssistantSettingsUpdate
    ) -> Response:
        clock = configured().clock
        return change(
            request,
            "assistant.settings",
            body.model_dump(mode="json"),
            lambda db, actor: assistant.update_settings(
                db, actor, body, assistant_profile, clock
            ),
            lambda db, _: assistant.settings_view(
                db, assistant_profile, read_utc(clock)
            ),
            status=200,
        )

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

    def change(
        request: Request,
        operation: str,
        payload: dict[str, JsonValue],
        execute: Callable[[Session, Account], CommandResult],
        project: Callable[[Session, CommandResult], BaseModel],
        *,
        status: int,
        admin: bool = True,
    ) -> Response:
        try:
            database = configured().database
            key = request.headers.getlist("idempotency-key")
            with database.transaction() as db:
                actor_id = authorize(db, request, admin=admin, write=True).id
            if len(key) != 1 or not key[0].strip() or len(key[0]) > 128:
                raise Rejected(422, "INVALID_IDEMPOTENCY_KEY")

            response_body: BaseModel | None = None

            def authorization(db: Session, replay: CommandResult | None) -> None:
                nonlocal response_body
                lock_team_configuration(db)
                if authorize(db, request, admin=admin, write=True).id != actor_id:
                    raise Rejected(403, "FORBIDDEN")
                if replay is not None:
                    response_body = project(db, replay)

            def perform(db: Session) -> CommandResult:
                nonlocal response_body
                result = execute(db, authorize(db, request, admin=admin, write=True))
                db.flush()
                response_body = project(db, result)
                return result

            run_idempotent(
                database,
                actor_id=actor_id,
                operation=operation,
                key=key[0],
                payload=payload,
                authorize=authorization,
                execute=perform,
            )
            assert response_body is not None
            return JSONResponse(
                response_body.model_dump(mode="json"),
                status_code=status,
                headers={"Cache-Control": "no-store"},
            )
        except (
            Rejected,
            IntakeRejected,
            TicketCommandRejected,
            WorkforceRejected,
        ) as exc:
            return error_response(exc.status, exc.code)
        except (IntegrityError, IdempotencyConflict):
            return error_response(409, "CONFLICT")
        except SQLAlchemyError:
            return error_response(503, "UNAVAILABLE")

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
            lambda db, actor: list_notifications(db, actor, page, page_size, unread_only=unread_only),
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

    @router.get(
        "/workforce/skills",
        operation_id="listWorkforceSkills",
        tags=["Workforce"],
        response_model=SkillCatalog,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 503)},
    )
    def workforce_skill_catalog(request: Request) -> Response:
        def read(db: Session, actor: Account) -> SkillCatalog:
            rows = db.scalars(
                select(Skill).where(catalog_scope(db, actor)).order_by(Skill.name_key)
            )
            return SkillCatalog(items=[SkillView.model_validate(row) for row in rows])

        return query(request, read, admin=False)

    @router.post(
        "/workforce/skills",
        operation_id="createWorkforceSkill",
        tags=["Workforce"],
        response_model=SkillView,
        status_code=201,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def workforce_skill_create(request: Request, body: SkillCreate) -> Response:
        def project(db: Session, result: CommandResult) -> SkillView:
            current = authorize(db, request, write=True)
            skill = db.scalar(
                select(Skill).where(Skill.id == result.id, catalog_scope(db, current))
            )
            if skill is None:
                raise Rejected(404, "NOT_FOUND")
            return SkillView.model_validate(skill)

        return change(
            request,
            "workforce.skill_create",
            body.model_dump(mode="json"),
            lambda db, actor: create_skill(db, actor, body, configured().clock),
            project,
            status=201,
            admin=False,
        )

    @router.get(
        "/workforce",
        operation_id="listWorkforce",
        tags=["Workforce"],
        response_model=WorkforcePage,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 404, 422, 503)},
    )
    def workforce_list(
        request: Request,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
        ticket_id: UUID | None = None,
    ) -> Response:
        return query(
            request,
            lambda db, actor: list_workforce(
                db, actor, page, page_size, configured().clock, ticket_id
            ),
            admin=False,
        )

    @router.get(
        "/workforce/{id}",
        operation_id="getWorkforce",
        tags=["Workforce"],
        response_model=WorkforceDetail | WorkforceView,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 404, 422, 503)},
    )
    def workforce_detail(
        id: UUID, request: Request, ticket_id: UUID | None = None
    ) -> Response:
        return query(
            request,
            lambda db, actor: get_workforce(
                db, actor, id, configured().clock, ticket_id
            ),
            admin=False,
        )

    @router.patch(
        "/workforce/{id}",
        operation_id="updateWorkforce",
        tags=["Workforce"],
        response_model=WorkforceDetail,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def workforce_update(
        id: UUID, request: Request, body: WorkforceUpdate | CalendarUpdate
    ) -> Response:
        def project(db: Session, result: CommandResult) -> WorkforceDetail:
            current = authorize(db, request, write=True)
            view = get_workforce(db, current, result.id, configured().clock)
            if not isinstance(view, WorkforceDetail) or (
                isinstance(body, WorkforceUpdate) and current.id == id
            ):
                raise Rejected(403, "FORBIDDEN")
            return view

        operation = (
            "workforce.verify_skills"
            if isinstance(body, WorkforceUpdate)
            else "workforce.calendar_update"
        )

        def perform(db: Session, actor: Account) -> CommandResult:
            if isinstance(body, WorkforceUpdate):
                return update_workforce(db, actor, id, body, configured().clock)
            return update_calendar(db, actor, id, body, configured().clock)

        return change(
            request,
            operation,
            {"id": str(id), **body.model_dump(mode="json")},
            perform,
            project,
            status=200,
            admin=False,
        )

    @router.get(
        "/workforce/{id}/availability",
        operation_id="getWorkforceAvailability",
        tags=["Workforce"],
        response_model=AvailabilityView,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 404, 422, 503)},
    )
    def workforce_availability(
        id: UUID, request: Request, start_date: date, end_date: date
    ) -> Response:
        return query(
            request,
            lambda db, actor: get_availability(db, actor, id, start_date, end_date),
            admin=False,
        )

    @router.post(
        "/workforce/{id}/absences",
        operation_id="recordAbsence",
        tags=["Workforce"],
        response_model=AbsenceReference,
        status_code=201,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def workforce_absence(id: UUID, request: Request, body: AbsenceCreate) -> Response:
        return change(
            request,
            "workforce.absence_create",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: record_absence(db, actor, id, body, configured().clock),
            lambda db, result: absence_reference(
                db, authorize(db, request, write=True), id, result
            ),
            status=201,
            admin=False,
        )

    @router.post(
        "/assets/availability-preview",
        operation_id="previewPlanningInventory",
        tags=["Assets"],
        response_model=PlanningInventoryView,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 422, 503)},
    )
    def inventory_preview(request: Request, body: PlanningInventoryRequest) -> Response:
        clock = configured().clock
        return query(
            request,
            lambda db, actor: preview_inventory(db, actor, body, clock),
            admin=False,
        )

    @router.post(
        "/assets/planning-inventory",
        operation_id="createPlanningInventoryAsset",
        tags=["Assets"],
        status_code=201,
        response_model=InventoryAssetView,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 409, 422, 503)},
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def inventory_create(request: Request, body: InventoryCreate) -> Response:
        return change(
            request,
            "inventory.create_asset",
            body.model_dump(mode="json"),
            lambda db, actor: create_inventory_asset(
                db, actor, body, configured().clock
            ),
            lambda db, result: inventory_asset_view(
                db,
                authorize(db, request, admin=False, write=True),
                result.id,
            ),
            status=201,
            admin=False,
        )

    @router.get(
        "/assets",
        operation_id="listAssets",
        tags=["Assets"],
        response_model=AssetPage,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 422, 503)},
    )
    def assets_search(
        request: Request,
        scope: AssetScope | None = None,
        state: Literal["In Stock", "In Use", "Under Repair", "Retired"] | None = None,
        q: str | None = Query(default=None, max_length=100),
        page: int = Query(default=1, ge=1, le=1_000_000),
        page_size: int = Query(default=25, ge=1, le=100),
    ) -> Response:
        return query(
            request,
            lambda db, actor: search_assets(db, actor, scope, q, page, page_size, state=state),
            admin=False,
        )

    @router.get(
        "/assets/ticket-picker",
        operation_id="listTicketAssetCandidates",
        tags=["Assets"],
        response_model=AssetPage,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 422, 503)},
    )
    def ticket_asset_candidates(
        request: Request,
        q: str | None = Query(default=None, max_length=100),
        page: int = Query(default=1, ge=1, le=1_000_000),
        page_size: int = Query(default=25, ge=1, le=100),
    ) -> Response:
        return query(
            request,
            lambda db, actor: search_assets(
                db, actor, None, q, page, page_size, ticket_picker=True
            ),
            admin=False,
        )

    @router.get(
        "/assets/{asset_id}",
        operation_id="getAsset",
        tags=["Assets"],
        response_model=AssetDetail,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 404, 422, 503)},
    )
    def assets_detail(request: Request, asset_id: UUID) -> Response:
        return query(
            request, lambda db, actor: asset_detail(db, actor, asset_id), admin=False
        )

    @router.patch(
        "/assets/{asset_id}",
        operation_id="updateAsset",
        tags=["Assets"],
        response_model=AssetDetail,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 404, 409, 422, 503)},
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def assets_update(
        request: Request, asset_id: UUID, body: AssetMetadataUpdate
    ) -> Response:
        return change(
            request,
            "inventory.update_asset_metadata",
            {"id": str(asset_id), **body.model_dump(mode="json", exclude_unset=True)},
            lambda db, actor: update_asset_metadata(
                db, actor, asset_id, body, configured().clock
            ),
            lambda db, result: asset_detail(
                db, authorize(db, request, admin=False, write=True), result.id
            ),
            status=200,
            admin=False,
        )


    def project_asset_lifecycle(
        db: Session, request: Request, result: CommandResult
    ) -> AssetDetail:
        actor = authorize(db, request, admin=False, write=True)
        if actor.role not in ("IT_MANAGER", "ADMIN"):
            raise Rejected(403, "FORBIDDEN")
        projection = asset_detail(db, actor, result.id)
        if not isinstance(projection.asset, AssetRecord) or projection.asset.version != result.version:
            raise Rejected(409, "REPLAY_STALE")
        return projection

    @router.post(
        "/assets/{asset_id}/assignments",
        operation_id="assignAsset",
        tags=["Assets"],
        response_model=AssetDetail,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 404, 409, 422, 503)},
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def assignAsset_command(request: Request, asset_id: UUID, body: AssetIssue) -> Response:
        return change(
            request,
            "asset.assignments",
            {"asset_id": str(asset_id), **body.model_dump(mode="json")},
            lambda db, actor: issue_asset(db, actor, asset_id, body, configured().clock),
            lambda db, result: project_asset_lifecycle(db, request, result),
            status=200,
            admin=False,
        )

    @router.post(
        "/assets/{asset_id}/returns",
        operation_id="returnAsset",
        tags=["Assets"],
        response_model=AssetDetail,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 404, 409, 422, 503)},
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def returnAsset_command(request: Request, asset_id: UUID, body: AssetReturn) -> Response:
        return change(
            request,
            "asset.returns",
            {"asset_id": str(asset_id), **body.model_dump(mode="json")},
            lambda db, actor: return_asset(db, actor, asset_id, body, configured().clock),
            lambda db, result: project_asset_lifecycle(db, request, result),
            status=200,
            admin=False,
        )

    @router.post(
        "/assets/{asset_id}/transitions",
        operation_id="transitionAsset",
        tags=["Assets"],
        response_model=AssetDetail,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 404, 409, 422, 503)},
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def transitionAsset_command(request: Request, asset_id: UUID, body: AssetTransition) -> Response:
        return change(
            request,
            "asset.transitions",
            {"asset_id": str(asset_id), **body.model_dump(mode="json")},
            lambda db, actor: transition_asset(db, actor, asset_id, body, configured().clock),
            lambda db, result: project_asset_lifecycle(db, request, result),
            status=200,
            admin=False,
        )

    @router.get(
        "/assets/{asset_id}/assignments",
        operation_id="listAssetAssignments",
        tags=["Assets"],
        response_model=AssignmentPage,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 404, 422, 503)},
    )
    def assets_assignments(
        request: Request,
        asset_id: UUID,
        page: int = Query(default=1, ge=1, le=1_000_000),
        page_size: int = Query(default=25, ge=1, le=100),
    ) -> Response:
        return query(
            request,
            lambda db, actor: asset_assignments(db, actor, asset_id, page, page_size),
            admin=False,
        )

    @router.get(
        "/assets/{asset_id}/tickets",
        operation_id="listAssetTickets",
        tags=["Assets"],
        response_model=TicketPage,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 404, 422, 503)},
    )
    def assets_tickets(
        request: Request,
        asset_id: UUID,
        page: int = Query(default=1, ge=1, le=1_000_000),
        page_size: int = Query(default=25, ge=1, le=100),
    ) -> Response:
        return query(
            request,
            lambda db, actor: asset_tickets(db, actor, asset_id, page, page_size),
            admin=False,
        )


    @router.get(
        "/knowledge",
        operation_id="searchKnowledge",
        tags=["Knowledge"],
        response_model=retrieval.KnowledgeViewPage,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 422, 503)},
    )
    def knowledge_search(
        request: Request,
        q: Annotated[
            str | None, Query(min_length=1, max_length=200, pattern=r"^[^\x00]+$")
        ] = None,
        page: Annotated[int, Query(ge=1, le=10000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        return query(
            request,
            lambda db, actor: retrieval.search_knowledge(
                db, actor.id, q, page, page_size
            ),
            admin=False,
        )

    @router.get(
        "/knowledge/{id}/versions/{version}",
        operation_id="getKnowledgeVersion",
        tags=["Knowledge"],
        response_model=knowledge.KnowledgeView,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 404, 422, 503)},
    )
    def knowledge_version(id: UUID, version: int, request: Request) -> Response:
        return query(
            request,
            lambda db, actor: retrieval.get_knowledge_version(
                db, actor.id, id, version
            ),
            admin=False,
        )

    @router.post(
        "/knowledge",
        operation_id="createKnowledgeArticle",
        tags=["Knowledge"],
        response_model=knowledge.KnowledgeView,
        status_code=201,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 404, 409, 422, 503)},
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def knowledge_create(request: Request, body: knowledge.KnowledgeCreate) -> Response:
        clock = configured().clock
        return change(
            request,
            "knowledge_create",
            body.model_dump(mode="json"),
            lambda db, actor: knowledge.create_article(db, actor, body, clock),
            lambda db, result: knowledge.project_write(
                db,
                authorize(db, request, admin=False, write=True),
                result.id,
                "author",
                clock,
            ),
            status=201,
            admin=False,
        )

    @router.post(
        "/knowledge/{id}/versions",
        operation_id="createKnowledgeVersion",
        tags=["Knowledge"],
        response_model=knowledge.KnowledgeView,
        status_code=201,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 404, 409, 422, 503)},
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def knowledge_version_create(
        id: UUID, request: Request, body: knowledge.KnowledgeVersionCreate
    ) -> Response:
        clock = configured().clock
        return change(
            request,
            "knowledge_version_create",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: knowledge.create_version(db, actor, id, body, clock),
            lambda db, result: knowledge.project_write(
                db,
                authorize(db, request, admin=False, write=True),
                result.id,
                "author",
                clock,
            ),
            status=201,
            admin=False,
        )

    @router.post(
        "/knowledge/{id}/publish",
        operation_id="publishKnowledge",
        tags=["Knowledge"],
        response_model=knowledge.KnowledgeView,
        status_code=200,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 404, 409, 422, 503)},
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def knowledge_publish(
        id: UUID, request: Request, body: knowledge.KnowledgePublish
    ) -> Response:
        clock = configured().clock
        return change(
            request,
            "knowledge_publish",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: knowledge.publish(db, actor, id, body, clock),
            lambda db, result: knowledge.project_write(
                db,
                authorize(db, request, admin=False, write=True),
                result.id,
                "publish",
                clock,
            ),
            status=200,
            admin=False,
        )

    @router.get(
        "/knowledge/editorial",
        operation_id="listKnowledgeManagement",
        response_model=knowledge.KnowledgeManagementPage,
        tags=["Knowledge"], dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 422, 503)},
    )
    def knowledge_management(request: Request, page: Annotated[int, Query(ge=1, le=1_000_000)] = 1, page_size: Annotated[int, Query(ge=1, le=100)] = 20) -> Response:
        return query(request, lambda db, actor: knowledge.management_page(db, actor, configured().clock, page, page_size), admin=False)

    @router.get(
        "/knowledge/{id}/editorial",
        operation_id="getKnowledgeEditorial",
        tags=["Knowledge"], response_model=knowledge.EditorialView,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 404, 422, 503)},
    )
    def knowledge_editorial(
        request: Request, id: UUID,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=20)] = 10,
    ) -> Response:
        return query(
            request,
            lambda db, actor: knowledge.editorial(db, actor, id, configured().clock, page, page_size),
            admin=False,
        )

    @router.post(
        "/knowledge/{id}/retire",
        operation_id="retireKnowledge",
        tags=["Knowledge"], response_model=knowledge.KnowledgeView,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 404, 409, 422, 503)},
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def knowledge_retire(
        id: UUID, request: Request, body: knowledge.KnowledgeRetire
    ) -> Response:
        clock = configured().clock
        return change(
            request, "knowledge_retire", {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: knowledge.retire(db, actor, id, body, clock),
            lambda db, result: knowledge.project_write(
                db, authorize(db, request, write=True), result.id, "publish", clock
            ),
            status=200, admin=False,
        )

    @router.post(
        "/knowledge/{id}/access",
        operation_id="changeKnowledgeAccess",
        tags=["Knowledge"],
        response_model=knowledge.KnowledgeView,
        status_code=200,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 404, 409, 422, 503)},
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def knowledge_access(
        id: UUID, request: Request, body: knowledge.KnowledgeACLCommand
    ) -> Response:
        clock = configured().clock
        return change(
            request,
            "knowledge_access",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: knowledge.change_access(db, actor, id, body, clock),
            lambda db, result: knowledge.project_write(
                db,
                authorize(db, request, admin=False, write=True),
                result.id,
                "access",
                clock,
            ),
            status=200,
            admin=False,
        )

    @router.get(
        "/automation/runs",
        operation_id="listRuns",
        tags=["Runs"],
        response_model=RunViewPage,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 422, 503)},
    )
    def automation_runs(
        request: Request,
        page: Annotated[int, Query(ge=1, le=10000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        return query(
            request,
            lambda db, actor: list_runs(db, actor, page, page_size),
            admin=False,
        )

    @router.get(
        "/automation/runs/{id}",
        operation_id="getRun",
        tags=["Runs"],
        response_model=RunView,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 404, 422, 503)},
    )
    def automation_run(id: UUID, request: Request) -> Response:
        return query(request, lambda db, actor: get_run(db, actor, id), admin=False)

    @router.post(
        "/automation/runs/{id}/retry",
        operation_id="retryRun",
        tags=["Runs"],
        response_model=RunAccepted,
        status_code=202,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def retry_automation_run(id: UUID, request: Request, body: RunRecovery) -> Response:
        def project(db: Session, result: CommandResult) -> RunAccepted:
            actor = authorize(db, request, admin=False, write=True)
            get_run(db, actor, result.id)
            return RunAccepted(run_id=result.id, request_id=str(uuid4()))

        return change(
            request,
            "automation.run_recovery",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: recover_run(db, actor, id, body, configured().clock),
            project,
            status=202,
            admin=False,
        )

    @router.get(
        "/approvals",
        operation_id="listApprovals",
        tags=["Approvals"],
        response_model=ApprovalPage,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 422, 503)},
    )
    def approvals(
        request: Request,
        page: Annotated[int, Query(ge=1, le=10000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        return query(
            request,
            lambda db, actor: list_approvals(db, actor, page, page_size),
            admin=False,
        )

    @router.get(
        "/approvals/{id}",
        operation_id="getApproval",
        tags=["Approvals"],
        response_model=ApprovalView,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 404, 422, 503)},
    )
    def approval(id: UUID, request: Request) -> Response:
        return query(
            request, lambda db, actor: get_approval(db, actor, id), admin=False
        )

    @router.post(
        "/approvals/{id}/decisions",
        operation_id="decideApproval",
        tags=["Approvals"],
        response_model=ApprovalView,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def approval_decision(
        id: UUID, request: Request, body: ApprovalDecision
    ) -> Response:
        response = change(
            request,
            "approval.decide",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: decide(db, actor, id, body, configured().clock),
            lambda db, result: get_approval(
                db, authorize(db, request, admin=False, write=True), result.id
            ),
            status=200,
            admin=False,
        )
        if isinstance(response, JSONResponse) and response.status_code == 200:
            state = ApprovalView.model_validate_json(
                bytes(response.body)
            ).decision_status
            if state in {"Expired", "Superseded"}:
                return error_response(409, f"APPROVAL_{state.upper()}")
        return response

    @router.get(
        "/automation/policies",
        operation_id="listAutomationPolicies",
        response_model=AutomationPolicyPage,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 422, 503)},
    )
    def policy_list(
        request: Request,
        page: Annotated[int, Query(ge=1, le=10000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        return query(
            request,
            lambda db, actor: list_policies(
                db,
                actor,
                page,
                page_size,
                configured().clock,
                assistant_available=interactive_readiness(db),
            ),
            admin=False,
        )

    @router.post(
        "/automation/policies",
        operation_id="createAutomationPolicy",
        response_model=AutomationPolicyView,
        status_code=201,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 409, 422, 503)},
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def policy_create(request: Request, body: PolicyCreate) -> Response:
        clock = configured().clock
        return change(
            request,
            "policy.create",
            body.model_dump(mode="json"),
            lambda db, actor: create_policy(db, actor, body, clock),
            lambda db, result: get_policy(
                db, authorize(db, request, admin=False, write=True), result.id, clock
            ),
            status=201,
            admin=False,
        )

    def interactive_readiness(db: Session) -> bool:
        if assistant_profile is not None:
            return assistant.settings_view(
                db, assistant_profile, read_utc(configured().clock)
            ).available
        if assistant_readiness is None:
            return False
        try:
            return assistant_readiness()
        except Exception:  # noqa: BLE001 - core policy reads do not depend on provider health
            return False

    @router.get(
        "/automation/policies/{id}",
        operation_id="getAutomationPolicy",
        response_model=AutomationPolicyView,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 404, 422, 503)},
    )
    def policy_read(id: UUID, request: Request) -> Response:
        return query(
            request,
            lambda db, actor: get_policy(
                db,
                actor,
                id,
                configured().clock,
                assistant_available=interactive_readiness(db),
            ),
            admin=False,
        )

    @router.patch(
        "/automation/policies/{id}",
        operation_id="setAutomationPolicyState",
        response_model=AutomationPolicyView,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def policy_state(id: UUID, request: Request, body: PolicyState) -> Response:
        clock = configured().clock
        return change(
            request,
            "policy.set_state",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: set_policy_state(db, actor, id, body, clock),
            lambda db, result: get_policy(
                db, authorize(db, request, admin=False, write=True), result.id, clock
            ),
            status=200,
            admin=False,
        )

    @router.get(
        "/automation/workflows",
        operation_id="listWorkflowVersions",
        response_model=WorkflowVersionPage,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 422, 503)},
    )
    def workflow_list(
        request: Request,
        page: Annotated[int, Query(ge=1, le=10000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        return query(
            request,
            lambda db, actor: list_versions(db, actor, page, page_size),
            admin=False,
        )

    @router.post(
        "/automation/workflows",
        operation_id="createWorkflowDraft",
        response_model=WorkflowVersionView,
        status_code=201,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def workflow_draft(request: Request, body: WorkflowDraft) -> Response:
        return change(
            request,
            "workflow.draft_create",
            body.model_dump(mode="json"),
            lambda db, actor: create_draft(db, actor, body, configured().clock),
            lambda db, result: get_version(
                db, authorize(db, request, admin=False, write=True), result.id
            ),
            status=201,
            admin=False,
        )

    @router.get(
        "/automation/workflows/versions/{id}",
        operation_id="getWorkflowVersion",
        response_model=WorkflowVersionView,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 404, 422, 503)},
    )
    def workflow_version(id: UUID, request: Request) -> Response:
        return query(request, lambda db, actor: get_version(db, actor, id), admin=False)

    @router.post(
        "/automation/workflows/versions/{id}/publish",
        operation_id="publishWorkflowVersion",
        response_model=WorkflowVersionView,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def workflow_publish(id: UUID, request: Request, body: WorkflowPublish) -> Response:
        return change(
            request,
            "workflow.publish",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: publish_version(db, actor, id, body, configured().clock),
            lambda db, result: get_version(
                db, authorize(db, request, admin=False, write=True), result.id
            ),
            status=200,
            admin=False,
        )

    @router.get(
        "/tasks/{id}/workflow",
        operation_id="getTaskWorkflow",
        response_model=WorkflowExecutionView,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 404, 422, 503)},
    )
    def workflow_for_task(id: UUID, request: Request) -> Response:
        return query(
            request, lambda db, actor: task_workflow(db, actor, id), admin=False
        )

    @router.post(
        "/tickets/{id}/plans",
        operation_id="createManualTicketPlan",
        tags=["Plans"],
        response_model=PlanView,
        status_code=201,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def manual_ticket_plan(
        id: UUID, request: Request, body: ManualPlanCreate
    ) -> Response:
        return change(
            request,
            "work_plan.manual_create",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: create_manual_plan(
                db, actor, id, body, configured().clock
            ),
            lambda db, result: created_plan(
                db, authorize(db, request, write=True), result
            ),
            status=201,
            admin=False,
        )

    @router.post(
        "/plans/{id}/activate",
        operation_id="activatePlan",
        tags=["Plans"],
        response_model=PlanView,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def activate_ticket_plan(
        id: UUID, request: Request, body: PlanActivation
    ) -> Response:
        return change(
            request,
            "work_plan.activate",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: activate_plan(db, actor, id, body, configured().clock),
            lambda db, result: created_plan(
                db, authorize(db, request, write=True), result
            ),
            status=200,
            admin=False,
        )

    @router.get(
        "/tickets/{id}/plans",
        operation_id="listTicketPlans",
        tags=["Plans"],
        response_model=PlanPage,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 404, 422, 503)},
    )
    def ticket_plans(
        id: UUID,
        request: Request,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        return query(
            request,
            lambda db, actor: list_plans(
                db, actor, id, page, page_size, by_ticket=True
            ),
            admin=False,
        )

    @router.get(
        "/plans/{id}/versions",
        operation_id="listPlanVersions",
        tags=["Plans"],
        response_model=PlanPage,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 404, 422, 503)},
    )
    def plan_versions(
        id: UUID,
        request: Request,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        return query(
            request,
            lambda db, actor: list_plans(
                db, actor, id, page, page_size, by_ticket=False
            ),
            admin=False,
        )

    @router.get(
        "/tasks",
        operation_id="listTasks",
        tags=["Tasks"],
        response_model=TaskPage,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 422, 503)},
    )
    def work_tasks(
        request: Request,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
        scope: ListScope | None = None,
        status: TaskStatus | None = None,
        ticket_id: UUID | None = None,
    ) -> Response:
        return query(
            request,
            lambda db, actor: list_tasks(db, actor, page, page_size, scope, status, ticket_id),
            admin=False,
        )

    @router.get(
        "/tasks/{id}",
        operation_id="getTask",
        tags=["Tasks"],
        response_model=TaskView,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 404, 422, 503)},
    )
    def work_task(id: UUID, request: Request) -> Response:
        return query(request, lambda db, actor: get_task(db, actor, id), admin=False)

    def task_change(
        request: Request,
        task_id: UUID,
        operation: str,
        body: BaseModel,
        perform: Callable[[Session, Account], CommandResult],
    ) -> Response:
        return change(
            request,
            operation,
            {"id": str(task_id), **body.model_dump(mode="json")},
            perform,
            lambda db, result: get_task(
                db, authorize(db, request, write=True), result.id
            ),
            status=200,
            admin=False,
        )

    @router.get(
        "/tasks/{id}/allocation-candidates",
        operation_id="listTaskAllocationCandidates",
        response_model=CandidatePage,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
    )
    def allocation_candidates(
        id: UUID, request: Request, action: WorkAction
    ) -> Response:
        return query(
            request,
            lambda db, actor: task_candidates(
                db, actor, id, action, read_utc(configured().clock)
            ),
            admin=False,
        )

    @router.post(
        "/tasks/{id}/assignment",
        operation_id="assignTask",
        tags=["Tasks"],
        response_model=TaskView,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def work_task_assignment(
        id: UUID, request: Request, body: TaskAssignment
    ) -> Response:
        return task_change(
            request,
            id,
            "task.assigned",
            body,
            lambda db, actor: assign_task(db, actor, id, body, configured().clock),
        )

    @router.post(
        "/tasks/{id}/assignment-compensations",
        operation_id="compensateTaskAssignment",
        tags=["Tasks"],
        response_model=TaskView,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def work_task_compensation(
        id: UUID,
        request: Request,
        body: AssignmentCompensation,
    ) -> Response:
        return task_change(
            request,
            id,
            "task.assignment_compensated",
            body,
            lambda db, actor: compensate_assignment(
                db, actor, id, body, configured().clock
            ),
        )

    @router.post(
        "/tasks/{id}/assignment-lock",
        operation_id="lockTaskAssignment",
        tags=["Tasks"],
        response_model=TaskView,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def work_task_lock(id: UUID, request: Request, body: LockCommand) -> Response:
        return task_change(
            request,
            id,
            "task.assignment_lock_changed",
            body,
            lambda db, actor: set_assignment_lock(
                db, actor, id, body, configured().clock
            ),
        )

    @router.post(
        "/tasks/{id}/progress",
        operation_id="updateTaskProgress",
        tags=["Tasks"],
        response_model=TaskView,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def work_task_progress(id: UUID, request: Request, body: TaskProgress) -> Response:
        return task_change(
            request,
            id,
            "task.progressed",
            body,
            lambda db, actor: update_task_progress(
                db, actor, id, body, configured().clock
            ),
        )

    @router.post(
        "/tasks/{id}/transitions",
        operation_id="transitionTask",
        tags=["Tasks"],
        response_model=TaskView,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def work_task_transition(
        id: UUID, request: Request, body: TaskTransition
    ) -> Response:
        return task_change(
            request,
            id,
            "task.transition",
            body,
            lambda db, actor: transition_task(db, actor, id, body, configured().clock),
        )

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

    @router.get(
        "/tickets",
        operation_id="listTickets",
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 422, 503)},
        response_model=TicketPage,
        tags=["Tickets"],
    )
    def list_tickets(
        request: Request,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
        scope: ListScope | None = None,
        status: Status | None = None,
        priority: Priority | None = None,
        q: Annotated[str | None, Query(max_length=180)] = None,
        sort: TicketSort = "recent",
    ) -> Response:
        def read(db: Session, actor: Account) -> TicketPage:
            if q is not None and chr(0) in q:
                raise Rejected(422, "INVALID_SEARCH")
            return search_tickets(
                db,
                TicketAccess.resolve(db, actor),
                scope=scope,
                status=status,
                priority=priority,
                q=q,
                sort=sort,
                page=page,
                page_size=page_size,
                now=read_utc(configured().clock),
            )

        return query(request, read, admin=False)

    @router.get(
        "/tickets/{id}",
        operation_id="getTicket",
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 404, 422, 503)},
        response_model=TicketPublic | TicketInternal,
        tags=["Tickets"],
    )
    def ticket_detail(request: Request, id: UUID) -> Response:
        def read(db: Session, actor: Account) -> TicketPublic | TicketInternal:
            projection = get_ticket(
                db, TicketAccess.resolve(db, actor), id, read_utc(configured().clock)
            )
            if projection is None:
                raise Rejected(404, "NOT_FOUND")
            return projection

        return query(request, read, admin=False)

    def project_ticket_command(
        request: Request,
        db: Session,
        result: CommandResult,
        *,
        internal_only: bool = True,
    ) -> TicketPublic | TicketInternal:
        current = authorize(db, request, write=True)
        if internal_only and current.role not in ("IT_MANAGER", "ADMIN", "TECHNICIAN"):
            raise Rejected(403, "FORBIDDEN")
        projection = get_ticket(
            db,
            TicketAccess.resolve(db, current),
            result.id,
            read_utc(configured().clock),
        )
        if projection is None or (
            internal_only and not isinstance(projection, TicketInternal)
        ):
            raise Rejected(404, "NOT_FOUND")
        return projection

    @router.get(
        "/tickets/{id}/comments",
        operation_id="listTicketComments",
        response_model=CommentPage,
        tags=["Ticket content"],
    )
    def ticket_comments(
        id: UUID,
        request: Request,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        return query(
            request,
            lambda db, actor: list_comments(db, actor, id, page, page_size),
            admin=False,
        )

    @router.post(
        "/tickets/{id}/comments",
        operation_id="createTicketComment",
        response_model=CommentView,
        status_code=201,
        tags=["Ticket content"],
    )
    def ticket_comment(id: UUID, request: Request, body: CommentCreate) -> Response:
        return change(
            request,
            "ticket.comment",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: create_comment(db, actor, id, body, configured().clock),
            lambda db, result: comment_result(
                db, authorize(db, request, write=True), id, result
            ),
            status=201,
            admin=False,
        )

    def private_storage() -> PrivateStorage:
        if attachment_storage is not None:
            return attachment_storage
        root = os.getenv("ITOH_PRIVATE_ATTACHMENT_ROOT")
        if not root:
            raise Rejected(503, "UNAVAILABLE")
        return LocalStorage(Path(root))

    def draft_body_contract(model: type[BaseModel]) -> dict[str, Any]:
        schema = model.model_json_schema()
        defs = schema.pop("$defs", {})

        def expand(value: Any) -> Any:
            if isinstance(value, dict):
                if "$ref" in value:
                    return expand(defs[value["$ref"].split("/")[-1]])
                return {key: expand(item) for key, item in value.items()}
            if isinstance(value, list):
                return [expand(item) for item in value]
            return value

        return {
            "parameters": COMMAND_HEADERS,
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": expand(schema)}},
            },
        }

    async def read_draft_body[T: BaseModel](request: Request, schema: type[T]) -> T:
        def preflight() -> None:
            with configured().database.transaction() as db:
                authorize(db, request, write=True)
            keys = request.headers.getlist("idempotency-key")
            if len(keys) != 1 or not keys[0].strip() or len(keys[0]) > 128:
                raise Rejected(422, "INVALID_IDEMPOTENCY_KEY")

        await run_in_threadpool(preflight)
        if (
            request.headers.get("content-type", "").split(";")[0].strip().lower()
            != "application/json"
        ):
            raise Rejected(422, "INVALID_INPUT")
        payload = bytearray()
        async for chunk in request.stream():
            if len(payload) + len(chunk) > drafts.MAX_BODY_BYTES:
                raise Rejected(413, "INVALID_INPUT")
            payload.extend(chunk)
        return await run_in_threadpool(schema.model_validate_json, bytes(payload))

    draft_errors: dict[int | str, dict[str, Any]] = {
        code: {"model": Error} for code in (401, 403, 404, 409, 413, 422, 503)
    }

    @router.post(
        "/assistant/ticket-drafts",
        operation_id="createTicketDraft",
        response_model=drafts.DraftView,
        status_code=201,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=draft_errors,
        openapi_extra=draft_body_contract(drafts.DraftCreate),
    )
    async def create_ticket_preview(request: Request) -> Response:
        try:
            body = await read_draft_body(request, drafts.DraftCreate)
            manifest = await run_in_threadpool(draft_manifest, body.files)
            clock = configured().clock
            return await run_in_threadpool(
                change,
                request,
                "assistant.ticket_draft.create",
                {
                    "conversation_id": str(body.conversation_id),
                    "ticket": body.ticket.model_dump(mode="json"),
                    "files": json.dumps(manifest, separators=(",", ":")),
                },
                lambda db, actor: drafts.prepare(
                    db, actor, body, manifest, read_utc(clock)
                ),
                lambda db, result: drafts.preview(
                    db,
                    authorize(db, request),
                    result.id,
                    read_utc(clock),
                    result.version,
                ),
                status=201,
                admin=False,
            )
        except Rejected as exc:
            return error_response(exc.status, exc.code)
        except (InvalidAttachment, ValueError):
            return error_response(422, "INVALID_INPUT")
        except SQLAlchemyError:
            return error_response(503, "UNAVAILABLE")

    def draft_manifest(items: list[drafts.FileInput]) -> drafts.Manifest:
        if items:
            private_storage()
        return drafts.file_manifest(drafts.validated_files(items))

    @router.patch(
        "/assistant/ticket-drafts/{id}",
        operation_id="editTicketDraft",
        response_model=drafts.DraftView,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=draft_errors,
        openapi_extra=draft_body_contract(drafts.DraftEdit),
    )
    async def edit_draft(request: Request, id: UUID) -> Response:
        try:
            body = await read_draft_body(request, drafts.DraftEdit)
            manifest = await run_in_threadpool(draft_manifest, body.files)
            clock = configured().clock
            return await run_in_threadpool(
                change,
                request,
                "assistant.ticket_draft.edit",
                {
                    "id": str(id),
                    "version": body.expectedVersion,
                    "ticket": body.ticket.model_dump(mode="json"),
                    "files": json.dumps(manifest, separators=(",", ":")),
                },
                lambda db, actor: drafts.edit(
                    db, actor, id, body, manifest, read_utc(clock)
                ),
                lambda db, result: drafts.preview(
                    db, authorize(db, request), id, read_utc(clock), result.version
                ),
                status=200,
                admin=False,
            )
        except Rejected as exc:
            return error_response(exc.status, exc.code)
        except (InvalidAttachment, ValueError):
            return error_response(422, "INVALID_INPUT")
        except SQLAlchemyError:
            return error_response(503, "UNAVAILABLE")

    @router.get(
        "/assistant/ticket-drafts/{id}/outcome",
        operation_id="getTicketDraftOutcome",
        response_model=TicketPublic,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=draft_errors,
    )
    def draft_outcome(request: Request, id: UUID) -> Response:
        return query(
            request,
            lambda db, actor: drafts.outcome(
                db, actor, id, read_utc(configured().clock)
            ),
            admin=False,
        )

    @router.post(
        "/assistant/ticket-drafts/{id}/confirm",
        operation_id="confirmTicketDraft",
        response_model=TicketPublic,
        status_code=201,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=draft_errors,
        openapi_extra=draft_body_contract(drafts.DraftConfirm),
    )
    async def confirm_draft(request: Request, id: UUID) -> Response:
        try:
            body = await read_draft_body(request, drafts.DraftConfirm)
            files = await run_in_threadpool(drafts.validated_files, body.files)

            def run() -> Response:
                auth = configured()
                now = read_utc(auth.clock)
                reservation = None
                if files:
                    storage = private_storage()
                    batch, objects = attachments.reserve(auth.database, files, now)
                    reservation = (storage, batch, objects)
                manifest = drafts.file_manifest(files)
                try:
                    return change(
                        request,
                        "assistant.ticket_draft.confirm",
                        {
                            "id": str(id),
                            "version": body.expectedVersion,
                            "preview_digest": body.preview_digest,
                            "files": json.dumps(manifest, separators=(",", ":")),
                        },
                        lambda db, actor: drafts.confirm(
                            db, actor, id, body, manifest, reservation, auth.clock
                        ),
                        lambda db, result: drafts.outcome(
                            db,
                            authorize(db, request),
                            id,
                            read_utc(auth.clock),
                            result.id,
                        ),
                        status=201,
                        admin=False,
                    )
                finally:
                    if reservation is not None:
                        try:
                            attachments.reconcile(
                                auth.database, reservation[0], now, batch=reservation[1]
                            )
                        except SQLAlchemyError:
                            # Unbound reservations are recoverable by the existing sweep.
                            pass

            return await run_in_threadpool(run)
        except Rejected as exc:
            return error_response(exc.status, exc.code)
        except (InvalidAttachment, ValueError):
            return error_response(422, "INVALID_INPUT")
        except SQLAlchemyError:
            return error_response(503, "UNAVAILABLE")

    @router.post(
        "/tickets/{id}/attachments",
        operation_id="uploadTicketAttachment",
        response_model=attachments.AttachmentBatch,
        status_code=201,
        dependencies=[session_cookie_dependency(settings)],
        responses={
            code: {"model": Error} for code in (401, 403, 404, 409, 413, 422, 503)
        },
        openapi_extra={
            "parameters": COMMAND_HEADERS,
            "requestBody": {
                "required": True,
                "content": {"application/json": {"schema": attachment_upload_schema()}},
            },
        },
    )
    async def upload_attachments(
        request: Request, id: UUID, comment_id: UUID | None = None
    ) -> Response:
        def preflight() -> None:
            with configured().database.transaction() as db:
                actor = authorize(db, request, write=True)
                attachments.audience(db, actor, id, comment_id)
            keys = request.headers.getlist("idempotency-key")
            if len(keys) != 1 or not keys[0].strip() or len(keys[0]) > 128:
                raise Rejected(422, "INVALID_IDEMPOTENCY_KEY")

        try:
            await run_in_threadpool(preflight)
            storage = private_storage()
            if (
                request.headers.get("content-type", "").split(";")[0].strip().lower()
                != "application/json"
            ):
                return error_response(422, "INVALID_INPUT")
            payload = bytearray()
            limit = MAX_FILES * (4 * ((MAX_BYTES + 2) // 3) + 4096)
            async for chunk in request.stream():
                if len(payload) + len(chunk) > limit:
                    return error_response(413, "INVALID_INPUT")
                payload.extend(chunk)
            body = AttachmentUploadBatch.model_validate_json(bytes(payload))
            files: list[tuple[str, str, bytes]] = []
            for item in body.files:
                data = b64decode(item.content_base64, validate=True)
                validated = validate(
                    Upload(item.filename, item.media_type, BytesIO(data))
                )
                files.append((item.filename, item.media_type.lower(), validated))
        except (Rejected, TicketCommandRejected) as exc:
            return error_response(exc.status, exc.code)
        except (ValidationError, InvalidAttachment, ValueError):
            return error_response(422, "INVALID_INPUT")
        except SQLAlchemyError:
            return error_response(503, "UNAVAILABLE")

        def run_upload() -> Response:
            database = configured().database
            now = read_utc(configured().clock)
            try:
                batch, objects = attachments.reserve(database, files, now)
            except SQLAlchemyError:
                return error_response(503, "UNAVAILABLE")

            def project(
                db: Session, result: CommandResult
            ) -> attachments.AttachmentBatch:
                actor = authorize(db, request, write=True)
                rows = db.scalars(
                    select(attachments.Attachment)
                    .where(attachments.Attachment.batch_id == result.id)
                    .order_by(attachments.Attachment.id),
                )
                return attachments.AttachmentBatch(
                    items=[attachments.view(db, actor, row) for row in rows]
                )

            try:
                return change(
                    request,
                    "ticket.attachments",
                    {
                        "ticket_id": str(id),
                        "comment_id": str(comment_id) if comment_id else None,
                        "files": [
                            [name, media, sha256(data).hexdigest()]
                            for name, media, data in files
                        ],
                    },
                    lambda db, actor: attachments.bind(
                        db, actor, storage, batch, id, comment_id, objects
                    ),
                    project,
                    status=201,
                    admin=False,
                )
            finally:
                try:
                    attachments.reconcile(database, storage, now, batch=batch)
                except SQLAlchemyError:
                    # The durable journal is available to the next sweep.
                    pass

        return await run_in_threadpool(run_upload)

    @router.get(
        "/tickets/{id}/attachments",
        operation_id="listTicketAttachments",
        response_model=attachments.AttachmentBatch,
        dependencies=[session_cookie_dependency(settings)],
    )
    def list_attachments(
        request: Request, id: UUID, comment_id: UUID | None = None
    ) -> Response:
        def list_visible(db: Session, actor: Account) -> attachments.AttachmentBatch:
            attachments.audience(db, actor, id, comment_id)
            rows = db.scalars(
                select(attachments.Attachment)
                .where(
                    attachments.Attachment.ticket_id == id,
                    attachments.Attachment.comment_id == comment_id,
                )
                .order_by(attachments.Attachment.created_at, attachments.Attachment.id),
            )
            return attachments.AttachmentBatch(
                items=[attachments.view(db, actor, row) for row in rows]
            )

        return query(request, list_visible, admin=False)

    @router.get(
        "/attachments/{id}/download",
        operation_id="downloadAttachment",
        dependencies=[session_cookie_dependency(settings)],
        response_class=Response,
        responses={
            200: {
                "content": {
                    "application/octet-stream": {
                        "schema": {"type": "string", "format": "binary"}
                    }
                }
            },
            **{code: {"model": Error} for code in (401, 404, 422, 503)},
        },
    )
    def download_attachment(request: Request, id: UUID) -> Response:
        try:
            with configured().database.transaction() as db:
                actor = authorize(db, request)
                row = db.get(attachments.Attachment, id)
                if row is None:
                    raise Rejected(404, "NOT_FOUND")
                item = attachments.view(db, actor, row)
                media = row.media_type
            storage = private_storage()
            try:
                with storage.open(id) as stream:
                    data = stream.read(item.size_bytes + 1)
            except Exception as exc:
                raise Rejected(503, "UNAVAILABLE") from exc
            if len(data) != item.size_bytes:
                raise Rejected(503, "UNAVAILABLE")
            return Response(
                data,
                media_type=media,
                headers={
                    "Content-Disposition": "attachment; filename*=UTF-8''"
                    + quote(item.filename, safe=""),
                    "X-Content-Type-Options": "nosniff",
                    "Cache-Control": "no-store",
                },
            )
        except (Rejected, TicketCommandRejected) as exc:
            return error_response(exc.status, exc.code)
        except SQLAlchemyError:
            return error_response(503, "UNAVAILABLE")

    @router.get(
        "/tickets/{id}/events",
        operation_id="listTicketEvents",
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 404, 422, 503)},
        response_model=TicketEventPage,
        tags=["Ticket content"],
    )
    def ticket_events(
        id: UUID,
        request: Request,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        return query(
            request,
            lambda db, actor: list_ticket_events(db, actor, id, page, page_size),
            admin=False,
        )

    @router.post(
        "/tickets/{id}/priority",
        operation_id="changeTicketPriority",
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
        response_model=TicketInternal,
        tags=["Tickets"],
    )
    def ticket_priority(id: UUID, request: Request, body: PriorityCommand) -> Response:
        def project(db: Session, result: CommandResult) -> TicketInternal:
            actor = authorize(db, request, write=True)
            if actor.role not in ("ADMIN", "IT_MANAGER"):
                raise Rejected(403, "FORBIDDEN")
            projection = project_ticket_command(request, db, result)
            assert isinstance(projection, TicketInternal)
            return projection

        return change(
            request,
            "ticket.priority_change",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: change_priority(db, actor, id, body, configured().clock),
            project,
            status=200,
            admin=False,
        )

    @router.get(
        "/tickets/{id}/assignment-options",
        operation_id="listTicketAssignmentOptions",
        response_model=AssignmentOptions,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 404, 422, 503)},
        tags=["Tickets"],
    )
    def ticket_assignment_options(request: Request, id: UUID) -> Response:
        def read(db: Session, actor: Account) -> AssignmentOptions:
            if actor.role not in ("ADMIN", "IT_MANAGER"):
                raise Rejected(403, "FORBIDDEN")
            if db.get(Ticket, id) is None:
                raise Rejected(404, "NOT_FOUND")
            teams = db.scalars(
                select(Team).where(Team.active.is_(True)).order_by(Team.name_key, Team.id)
            )
            members = db.execute(
                select(TeamMember.team_id, Account.id, Account.display_name)
                .join(Team, Team.id == TeamMember.team_id)
                .join(Account, Account.id == TeamMember.account_id)
                .where(
                    Team.active.is_(True),
                    TeamMember.active.is_(True),
                    Account.active.is_(True),
                    Account.role.in_(("ADMIN", "IT_MANAGER", "TECHNICIAN")),
                )
                .order_by(Account.display_name, Account.id)
            )
            return AssignmentOptions(
                teams=[AssignmentOption(id=team.id, name=team.name) for team in teams],
                members=[
                    AssignmentMemberOption(team_id=team_id, id=account_id, name=name)
                    for team_id, account_id, name in members
                ],
            )

        return query(request, read, admin=False, consistent_snapshot=True)

    @router.post(
        "/tickets/{id}/assignment",
        operation_id="assignTicket",
        response_model=TicketPublic | TicketInternal,
        tags=["Tickets"],
        dependencies=[session_cookie_dependency(settings)],
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def ticket_assignment(
        id: UUID, request: Request, body: TicketAssignment
    ) -> Response:
        return change(
            request,
            "ticket.assign",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, account: assign_ticket(
                db, account, id, body, configured().clock
            ),
            lambda db, result: project_ticket_command(request, db, result),
            status=200,
            admin=False,
        )

    @router.post(
        "/tickets/{id}/transitions",
        operation_id="transitionTicket",
        response_model=TicketPublic | TicketInternal,
        tags=["Tickets"],
    )
    def ticket_transition(
        id: UUID, request: Request, body: TicketTransition
    ) -> Response:
        return change(
            request,
            "ticket.transition",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, account: transition_ticket(
                db, account, id, body, configured().clock
            ),
            lambda db, result: project_ticket_command(
                request,
                db,
                result,
                internal_only=body.target_status
                in (TicketStatus.OPEN, TicketStatus.PENDING, TicketStatus.RESOLVED),
            ),
            status=200,
            admin=False,
        )

    @router.post(
        "/tickets",
        operation_id="createTicket",
        status_code=201,
        response_model=TicketPublic,
        tags=["Tickets"],
        openapi_extra={
            "requestBody": {
                "required": True,
                "content": {
                    "application/json": {"schema": ticket_create_schema()},
                },
            },
        },
    )
    async def create_ticket(request: Request) -> Response:
        def authenticate() -> None:
            with configured().database.transaction() as db:
                authorize(db, request, write=True)

        try:
            await run_in_threadpool(authenticate)
        except Rejected as exc:
            return error_response(exc.status, exc.code)
        except SQLAlchemyError:
            return error_response(503, "UNAVAILABLE")
        if (
            request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            != "application/json"
        ):
            return error_response(422, "INVALID_TICKET")
        payload = bytearray()
        async for chunk in request.stream():
            if len(payload) + len(chunk) > 65536:
                return error_response(422, "INVALID_TICKET")
            payload.extend(chunk)
        try:
            body = TicketCreate.model_validate_json(bytes(payload))
        except ValidationError:
            return error_response(422, "INVALID_TICKET")

        def execute(db: Session, actor: Account) -> CommandResult:
            return create_text_ticket(
                db, Actor("user", actor.id), body, configured().clock
            )

        def project(db: Session, result: CommandResult) -> TicketPublic:
            ticket = db.get(Ticket, result.id)
            current = authorize(db, request, write=True)
            if ticket is None or ticket.requester_id != current.id:
                raise Rejected(404, "NOT_FOUND")
            return public_ticket(ticket, read_utc(configured().clock))

        return await run_in_threadpool(
            change,
            request,
            "ticket.create",
            body.model_dump(mode="json", exclude_none=True),
            execute,
            project,
            status=201,
            admin=False,
        )

    def register_named_lifecycle(
        model: type[Department] | type[TicketCategory],
        path: str,
        entity: str,
        singular: str,
        plural: str,
    ) -> None:
        def find_record(
            db: Session, record_id: UUID, *, lock: bool = False
        ) -> Department | TicketCategory:
            row = db.get(model, record_id, with_for_update=lock)
            if row is None:
                raise Rejected(404, "NOT_FOUND")
            return cast(Department | TicketCategory, row)

        def view_result(db: Session, result: CommandResult) -> NamedView:
            row = find_record(db, result.id)
            if row.version != result.version:
                raise Rejected(409, "REPLAY_STALE")
            return NamedView.model_validate(row)

        def audit(
            db: Session,
            actor: Account,
            action: str,
            row: Department | TicketCategory,
            before: SafeFacts,
        ) -> None:
            write_audit(
                db,
                actor=Actor("user", actor.id),
                action=action,
                target=Target(entity, row.id),
                before=before,
                after=SafeFacts(active=row.active, version=row.version),
            )

        @router.get(path, operation_id="list" + plural, response_model=NamedPage)
        def list_records(
            request: Request,
            page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
            page_size: Annotated[int, Query(ge=1, le=100)] = 20,
            active: bool | None = None,
        ) -> Response:
            def read(db: Session, _: Account) -> NamedPage:
                rows = select(model)
                if active is not None:
                    rows = rows.where(model.active == active)
                total = (
                    db.scalar(select(func.count()).select_from(rows.subquery())) or 0
                )
                items = db.scalars(
                    rows.order_by(model.name_key, model.id)
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
                return NamedPage(
                    items=[NamedView.model_validate(row) for row in items],
                    page=page,
                    page_size=page_size,
                    total=total,
                )

            return query(request, read)

        @router.get(
            path + "/{id}", operation_id="get" + singular, response_model=NamedView
        )
        def get_record(id: UUID, request: Request) -> Response:
            return query(
                request, lambda db, _: NamedView.model_validate(find_record(db, id))
            )

        @router.post(
            path,
            operation_id="create" + singular,
            response_model=NamedView,
            status_code=201,
        )
        def create_record(request: Request, body: NamedCreate) -> Response:
            def execute(db: Session, actor: Account) -> CommandResult:
                identifier = uuid4()
                name, key = normalized_name(body.name)
                row = model(
                    id=identifier,
                    code=identifier.hex,
                    name=name,
                    name_key=key,
                    active=body.active,
                    version=1,
                )
                db.add(row)
                audit(db, actor, entity + ".create", row, SafeFacts())
                return CommandResult(identifier, 1)

            return change(
                request,
                entity + ".create",
                body.model_dump(),
                execute,
                view_result,
                status=201,
            )

        @router.patch(
            path + "/{id}", operation_id="update" + singular, response_model=NamedView
        )
        def update_record(id: UUID, request: Request, body: NamedUpdate) -> Response:
            def execute(db: Session, actor: Account) -> CommandResult:
                row = find_record(db, id, lock=True)
                if row.version != body.expectedVersion:
                    raise Rejected(409, "STALE_VERSION")
                if len(body.reason.strip()) < 10 or (
                    body.name is None and body.active is None
                ):
                    raise Rejected(422, "INVALID_CHANGE")
                before = SafeFacts(active=row.active, version=row.version)
                if body.name is not None:
                    row.name, row.name_key = normalized_name(body.name)
                if body.active is not None:
                    row.active = body.active
                row.version += 1
                audit(db, actor, entity + ".update", row, before)
                return CommandResult(row.id, row.version)

            payload: dict[str, Any] = body.model_dump(exclude_unset=True)
            return change(
                request,
                entity + ".update",
                {"id": str(id), **payload},
                execute,
                view_result,
                status=200,
            )

    register_named_lifecycle(
        Department, "/departments", "department", "Department", "Departments"
    )
    register_named_lifecycle(
        TicketCategory, "/categories", "ticket_category", "Category", "Categories"
    )

    def team(db: Session, record_id: UUID) -> Team:
        row = db.get(Team, record_id)
        if row is None:
            raise Rejected(404, "NOT_FOUND")
        return row

    def team_result(db: Session, result: CommandResult) -> TeamView:
        row = team(db, result.id)
        if row.version != result.version:
            raise Rejected(409, "REPLAY_STALE")
        return TeamView.model_validate(row)

    def audit_team(
        db: Session,
        actor: Account,
        action: str,
        row: Team,
        before: SafeFacts,
        reason_code: AuditReason | None = None,
        reason_provided: bool = False,
    ) -> None:
        write_audit(
            db,
            actor=Actor("user", actor.id),
            action=action,
            target=Target("team", row.id),
            before=before,
            after=SafeFacts(
                active=row.active,
                version=row.version,
                reason_provided=reason_provided,
                reason_code=reason_code,
            ),
        )

    @router.get("/teams", operation_id="listTeams", response_model=TeamPage)
    def teams(
        request: Request,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        def read(db: Session, _: Account) -> TeamPage:
            total = db.scalar(select(func.count()).select_from(Team)) or 0
            items = db.scalars(
                select(Team)
                .order_by(Team.name_key, Team.id)
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
            return TeamPage(
                items=[TeamView.model_validate(row) for row in items],
                page=page,
                page_size=page_size,
                total=total,
            )

        return query(request, read)

    @router.get("/teams/{id}", operation_id="getTeam", response_model=TeamView)
    def get_team(id: UUID, request: Request) -> Response:
        return query(request, lambda db, _: TeamView.model_validate(team(db, id)))

    @router.post(
        "/teams", operation_id="createTeam", response_model=TeamView, status_code=201
    )
    def create_team(request: Request, body: NamedCreate) -> Response:
        def execute(db: Session, actor: Account) -> CommandResult:
            lock_team_configuration(db)
            name, key = normalized_name(body.name)
            row = Team(
                id=uuid4(),
                name=name,
                name_key=key,
                active=body.active,
                intake=False,
                version=1,
            )
            db.add(row)
            audit_team(db, actor, "team.create", row, SafeFacts())
            return CommandResult(row.id, row.version)

        return change(
            request, "team.create", body.model_dump(), execute, team_result, status=201
        )

    @router.get(
        "/teams/{id}/handover",
        operation_id="previewTeamHandover",
        tags=["Administration"],
        response_model=TeamHandoverView,
        dependencies=[session_cookie_dependency(settings)],
        responses={status: {"model": Error} for status in (401, 403, 404, 422, 503)},
    )
    def preview_team_handover(id: UUID, request: Request) -> Response:
        def read(db: Session, _: Account) -> TeamHandoverView:
            row = team(db, id)
            tickets, tasks = affected_work(db, None, id)
            return TeamHandoverView(
                team_id=id, version=row.version, items=describe_work(db, tickets, tasks)
            )

        return query(request, read)

    def publish_team_scope(
        db: Session, actor: Account, row: Team, event_type: str
    ) -> None:
        enqueue_event(
            db,
            actor=Actor("user", actor.id),
            target=Target("team", row.id),
            event_type=event_type,
            schema_version=1,
            aggregate_version=row.version,
            correlation_id=row.id,
            handlers=("workforce.affected_work",),
            facts=SafeFacts(active=row.active, version=row.version),
            clock=configured().clock,
        )

    def retire_team(db: Session, actor: Account, row: Team, body: TeamUpdate) -> None:
        destination = None
        if body.handover_team_id is not None:
            destination = db.get(Team, body.handover_team_id)
            if (
                destination is None
                or not destination.active
                or destination.id == row.id
            ):
                raise Rejected(409, "INELIGIBLE_HANDOVER_TEAM")
            if destination.version != body.handover_team_expectedVersion:
                raise Rejected(409, "STALE_HANDOVER_TEAM")
        elif body.handover_team_expectedVersion is not None:
            raise Rejected(422, "INVALID_HANDOVER")
        if row.intake and destination is None:
            raise Rejected(409, "INTAKE_REPLACEMENT_REQUIRED")
        now = read_utc(configured().clock)
        apply_team_handover(
            db,
            actor,
            row.id,
            destination.id if destination else None,
            body.handover,
            body.reason.strip(),
            now,
            reason_code=body.reason_code,
        )
        if row.intake:
            assert destination is not None
            row.intake = False
            db.flush()
            previous = SafeFacts(active=destination.active, version=destination.version)
            destination.intake = True
            destination.version += 1
            audit_team(db, actor, "team.intake_set", destination, previous)
        members = db.scalars(
            select(TeamMember)
            .where(TeamMember.team_id == row.id, TeamMember.active.is_(True))
            .order_by(TeamMember.account_id)
            .with_for_update()
        ).all()
        for membership in members:
            membership.active = False
            revoke_account_sessions(db, membership.account_id, now)

    @router.patch(
        "/teams/{id}",
        operation_id="updateTeam",
        response_model=TeamView,
        tags=["Administration"],
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def update_team(id: UUID, request: Request, body: TeamUpdate) -> Response:
        def execute(db: Session, actor: Account) -> CommandResult:
            lock_team_configuration(db)
            row = team(db, id)
            if row.version != body.expectedVersion:
                raise Rejected(409, "STALE_VERSION")
            if (
                len(body.reason.strip()) < 10
                or chr(0) in body.reason
                or all(v is None for v in (body.name, body.active, body.intake))
            ):
                raise Rejected(422, "INVALID_CHANGE")
            retiring = body.active is False and row.active
            if retiring:
                if body.intake is True:
                    raise Rejected(409, "INACTIVE_INTAKE")
                retire_team(db, actor, row, body)
            elif (
                body.handover_team_id is not None
                or body.handover
                or body.handover_team_expectedVersion is not None
            ):
                raise Rejected(422, "INVALID_HANDOVER")
            elif body.intake is False and row.intake:
                raise Rejected(409, "INTAKE_REPLACEMENT_REQUIRED")

            before = SafeFacts(active=row.active, version=row.version)
            if body.name is not None:
                row.name, row.name_key = normalized_name(body.name)
            if body.active is not None:
                row.active = body.active
            if body.intake is True:
                if not row.active:
                    raise Rejected(409, "INACTIVE_INTAKE")
                previous = db.scalar(
                    select(Team).where(Team.intake.is_(True), Team.id != id)
                )
                if previous is not None:
                    previous_before = SafeFacts(
                        active=previous.active, version=previous.version
                    )
                    previous.intake = False
                    previous.version += 1
                    audit_team(
                        db, actor, "team.intake_unset", previous, previous_before
                    )
                    db.flush()
                row.intake = True
            row.version += 1
            audit_team(
                db,
                actor,
                "team.intake_set" if body.intake is True else "team.update",
                row,
                before,
                reason_code=body.reason_code,
                reason_provided=True,
            )
            if retiring:
                publish_team_scope(db, actor, row, "membership.changed")
                publish_team_scope(db, actor, row, "load.changed")
            return CommandResult(row.id, row.version)

        payload: dict[str, Any] = body.model_dump(mode="json", exclude_unset=True)
        return change(
            request,
            "team.update",
            {"id": str(id), **payload},
            execute,
            team_result,
            status=200,
        )

    @router.get(
        "/teams/{id}/members", operation_id="listTeamMembers", response_model=MemberPage
    )
    def list_members(
        id: UUID,
        request: Request,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        def read(db: Session, _: Account) -> MemberPage:
            team(db, id)
            rows = (
                select(Account)
                .join(TeamMember, TeamMember.account_id == Account.id)
                .where(TeamMember.team_id == id, TeamMember.active.is_(True))
            )
            total = db.scalar(select(func.count()).select_from(rows.subquery())) or 0
            items = db.scalars(
                rows.order_by(Account.display_name, Account.id)
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
            return MemberPage(
                items=[user_view(row) for row in items],
                page=page,
                page_size=page_size,
                total=total,
            )

        return query(request, read)

    @router.post(
        "/teams/{id}/members",
        operation_id="setTeamMembership",
        dependencies=[session_cookie_dependency(settings)],
        responses={
            status: {"model": Error} for status in (401, 403, 404, 409, 422, 503)
        },
        openapi_extra={"parameters": COMMAND_HEADERS},
        response_model=TeamReference,
    )
    def set_member(id: UUID, request: Request, body: MemberCommand) -> Response:
        def execute(db: Session, actor: Account) -> CommandResult:
            lock_team_configuration(db)
            row = team(db, id)
            if row.version != body.expectedVersion:
                raise Rejected(409, "STALE_VERSION")
            if len(body.reason.strip()) < 10 or chr(0) in body.reason:
                raise Rejected(422, "INVALID_CHANGE")
            candidate = db.get(Account, body.user_id, with_for_update=True)
            if (
                not row.active
                or candidate is None
                or (
                    body.active
                    and (
                        not candidate.active
                        or candidate.role not in ("TECHNICIAN", "IT_MANAGER", "ADMIN")
                    )
                )
            ):
                raise Rejected(409, "INELIGIBLE_MEMBER")
            membership = db.get(TeamMember, (id, candidate.id))
            if not body.active:
                if membership is None or not membership.active:
                    raise Rejected(404, "NOT_FOUND")
                if open_holds(db, candidate.id):
                    raise Rejected(409, "HANDOVER_PENDING")
                apply_handover(
                    db,
                    actor,
                    candidate.id,
                    body.handover,
                    body.reason.strip(),
                    read_utc(configured().clock),
                    id,
                    reason_code=body.reason_code,
                )
                membership.active = False
            elif body.handover:
                raise Rejected(422, "INVALID_HANDOVER")
            elif membership is None:
                db.add(TeamMember(team_id=id, account_id=candidate.id, active=True))
            elif membership.active:
                raise Rejected(409, "MEMBER_EXISTS")
            else:
                membership.active = True
            revoke_account_sessions(db, candidate.id, read_utc(configured().clock))
            before = SafeFacts(active=row.active, version=row.version)
            row.version += 1
            write_audit(
                db,
                actor=Actor("user", actor.id),
                action="team.member_add" if body.active else "team.member_remove",
                target=Target("team", id),
                before=before,
                after=SafeFacts(
                    active=row.active,
                    version=row.version,
                    assignee_id=candidate.id,
                    reason_provided=True,
                    reason_code=body.reason_code,
                ),
            )
            publish_team_scope(db, actor, row, "membership.changed")
            if not body.active:
                publish_team_scope(db, actor, row, "load.changed")
            return CommandResult(id, row.version)

        def reference(_: Session, result: CommandResult) -> TeamReference:
            return TeamReference(
                id=result.id, version=result.version, request_id=str(uuid4())
            )

        payload: dict[str, Any] = body.model_dump(mode="json")
        return change(
            request,
            "team.member.set",
            {"id": str(id), **payload},
            execute,
            reference,
            status=200,
        )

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
        "/lookups", operation_id="listAllowedLookups", response_model=NamedPage,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 422, 503)},
    )
    def lookups(
        request: Request,
        kind: Literal[
            "own_department", "intake_teams", "ticket_categories", "automation_teams", "asset_recipients"
        ],
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        def read(db: Session, account: Account) -> NamedPage:
            if kind == "asset_recipients":
                if account.role not in ("ADMIN", "IT_MANAGER"):
                    raise TicketCommandRejected(403, "FORBIDDEN")
                recipient_statement = select(Account).where(Account.active.is_(True))
                total = db.scalar(select(func.count()).select_from(recipient_statement.subquery())) or 0
                rows = db.scalars(
                    recipient_statement.order_by(Account.display_name, Account.id)
                    .offset((page - 1) * page_size).limit(page_size)
                )
                return NamedPage(
                    items=[NamedView(id=row.id, name=row.display_name, active=row.active, version=row.version) for row in rows],
                    total=total, page=page, page_size=page_size,
                )
            if kind == "automation_teams":
                from app.modules.organization.team_scope import effective_team_ids

                if account.role not in ("ADMIN", "IT_MANAGER"):
                    raise TicketCommandRejected(403, "FORBIDDEN")
                statement = select(Team).where(Team.active.is_(True))
                if account.role != "ADMIN":
                    statement = statement.where(
                        Team.id.in_(effective_team_ids(db, account.id))
                    )
                total = (
                    db.scalar(select(func.count()).select_from(statement.subquery()))
                    or 0
                )
                items = db.scalars(
                    statement.order_by(Team.name_key, Team.id)
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
                return NamedPage(
                    items=[NamedView.model_validate(row) for row in items],
                    total=total,
                    page=page,
                    page_size=page_size,
                )
            if kind == "intake_teams":
                intake = db.scalar(
                    select(Team).where(Team.intake.is_(True), Team.active.is_(True))
                )
                return NamedPage(
                    items=[NamedView.model_validate(intake)]
                    if intake is not None and page == 1
                    else [],
                    page=page,
                    page_size=page_size,
                    total=int(intake is not None),
                )
            if kind == "ticket_categories":
                active_categories = select(TicketCategory).where(
                    TicketCategory.active.is_(True)
                )
                total = (
                    db.scalar(
                        select(func.count()).select_from(active_categories.subquery())
                    )
                    or 0
                )
                items = db.scalars(
                    active_categories.order_by(
                        TicketCategory.name_key, TicketCategory.id
                    )
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
                return NamedPage(
                    items=[NamedView.model_validate(category) for category in items],
                    page=page,
                    page_size=page_size,
                    total=total,
                )
            row = (
                db.get(Department, account.department_id)
                if account.department_id
                else None
            )
            eligible = row is not None and row.active
            return NamedPage(
                items=[NamedView.model_validate(row)] if eligible and page == 1 else [],
                page=page,
                page_size=page_size,
                total=int(eligible),
            )

        return query(request, read, admin=False)

    return router
