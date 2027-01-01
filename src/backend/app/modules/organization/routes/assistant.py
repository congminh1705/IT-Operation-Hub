import asyncio
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.infrastructure.clock import read_utc
from app.modules.assistant import management_forms, workspace
from app.modules.assistant import service as assistant
from app.modules.assistant import storage as chats
from app.modules.assistant import task_actions as task_cards
from app.modules.assistant import ticket_actions as card_actions
from app.modules.assistant.ticket_assistance import DraftHandoff, DraftInsertion
from app.modules.auth.http import (
    COMMAND_HEADERS,
    Error,
    session_cookie_dependency,
)
from app.modules.auth.models import Account
from app.modules.knowledge.vector_retrieval import KnowledgeAnswer
from app.modules.organization.routing import (
    Rejected,
    RouteContext,
    error_response,
)
from app.modules.tickets.assignment import (
    TicketCommandRejected,
)


def register(router: APIRouter, context: RouteContext) -> None:
    settings = context.settings
    configured = context.configured
    authorize = context.authorize
    query = context.query
    change = context.change
    assistant_profile = context.assistant_profile
    assistant_errors: dict[int | str, dict[str, Any]] = {
        code: {"model": Error} for code in (401, 403, 404, 409, 422, 503)
    }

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
        response_model=DraftHandoff,
        tags=["Assistant"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
        openapi_extra={
            "parameters": [
                header
                for header in COMMAND_HEADERS
                if header["name"] != "Idempotency-Key"
            ]
        },
    )
    def assistant_draft_handoff(
        request: Request, id: UUID, body: DraftInsertion
    ) -> Response:
        try:
            with configured().database.transaction() as db:
                actor = authorize(db, request, write=True)
                result = assistant.draft_handoff(
                    db, actor, id, body, read_utc(configured().clock)
                )
                return JSONResponse(
                    result.model_dump(mode="json"),
                    headers={"Cache-Control": "no-store"},
                )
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
            request,
            lambda _, actor: management_forms.resolve_form(actor, body),
            admin=False,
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
            lambda db, actor: workspace.workspace_activity(
                db, actor, page, page_size, ticket_id
            ),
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
            request,
            lambda db, actor: workspace.workspace_run(db, actor, id),
            admin=False,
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
            settings = assistant.settings_view(
                db, assistant_profile, read_utc(configured().clock)
            )
            return chats.AssistantAvailability(
                enabled=settings.enabled, available=settings.available
            )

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
