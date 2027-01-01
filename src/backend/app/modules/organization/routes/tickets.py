import json
import os
from base64 import b64decode
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.infrastructure.clock import read_utc
from app.infrastructure.commands import (
    CommandResult,
)
from app.infrastructure.events import (
    Actor,
)
from app.modules.assistant import ticket_drafts as drafts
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
from app.modules.auth.http import (
    COMMAND_HEADERS,
    Error,
    session_cookie_dependency,
)
from app.modules.auth.models import Account
from app.modules.organization.models import Team, TeamMember
from app.modules.organization.routing import Rejected, RouteContext, error_response
from app.modules.organization.schemas import (
    AssignmentMemberOption,
    AssignmentOption,
    AssignmentOptions,
)
from app.modules.sla.policy import (
    Priority,
)
from app.modules.tickets.assignment import (
    TicketAssignment,
    TicketCommandRejected,
    assign_ticket,
)
from app.modules.tickets.conversation import (
    CommentCreate,
    CommentPage,
    CommentView,
    comment_result,
    create_comment,
    list_comments,
)
from app.modules.tickets.intake import (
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


def register(router: APIRouter, context: RouteContext) -> None:
    settings = context.settings
    configured = context.configured
    authorize = context.authorize
    query = context.query
    change = context.change
    attachment_storage = context.attachment_storage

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
                select(Team)
                .where(Team.active.is_(True))
                .order_by(Team.name_key, Team.id)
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
