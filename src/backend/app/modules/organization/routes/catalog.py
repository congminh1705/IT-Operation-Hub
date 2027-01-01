from typing import Annotated, Any, cast
from uuid import UUID, uuid4

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.infrastructure.clock import read_utc
from app.infrastructure.commands import (
    CommandResult,
)
from app.infrastructure.events import (
    Actor,
    AuditReason,
    SafeFacts,
    Target,
    enqueue_event,
    write_audit,
)
from app.infrastructure.observability import request_identifier
from app.modules.auth.http import (
    COMMAND_HEADERS,
    Error,
    session_cookie_dependency,
    user_view,
)
from app.modules.auth.models import Account
from app.modules.auth.service import (
    revoke_account_sessions,
)
from app.modules.organization.containment import open_holds
from app.modules.organization.handover import (
    TeamHandoverView,
    affected_work,
    apply_handover,
    apply_team_handover,
    describe_work,
)
from app.modules.organization.models import Department, Team, TeamMember
from app.modules.organization.routing import Rejected, RouteContext, normalized_name
from app.modules.organization.schemas import (
    MemberCommand,
    MemberPage,
    NamedCreate,
    NamedPage,
    NamedUpdate,
    NamedView,
    TeamPage,
    TeamReference,
    TeamUpdate,
    TeamView,
)
from app.modules.organization.team_scope import lock_team_configuration
from app.modules.tickets.categories import TicketCategory


def register(router: APIRouter, context: RouteContext) -> None:
    settings = context.settings
    configured = context.configured
    query = context.query
    change = context.change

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
                id=result.id, version=result.version, request_id=request_identifier()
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
