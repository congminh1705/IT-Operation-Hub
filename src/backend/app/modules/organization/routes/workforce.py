from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.infrastructure.commands import (
    CommandResult,
)
from app.modules.auth.http import (
    COMMAND_HEADERS,
    Error,
    session_cookie_dependency,
)
from app.modules.auth.models import Account
from app.modules.organization.routing import Rejected, RouteContext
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
    WorkforceUpdate,
    WorkforceView,
    catalog_scope,
    create_skill,
    get_workforce,
    list_workforce,
    update_workforce,
)


def register(router: APIRouter, context: RouteContext) -> None:
    settings = context.settings
    configured = context.configured
    authorize = context.authorize
    query = context.query
    change = context.change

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
