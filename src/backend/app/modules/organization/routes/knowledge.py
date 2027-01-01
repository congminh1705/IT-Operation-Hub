from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response

from app.modules.auth.http import (
    COMMAND_HEADERS,
    Error,
    session_cookie_dependency,
)
from app.modules.knowledge import retrieval
from app.modules.knowledge import sources as knowledge
from app.modules.organization.routing import RouteContext


def register(router: APIRouter, context: RouteContext) -> None:
    settings = context.settings
    configured = context.configured
    authorize = context.authorize
    query = context.query
    change = context.change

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
        tags=["Knowledge"],
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 422, 503)},
    )
    def knowledge_management(
        request: Request,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    ) -> Response:
        return query(
            request,
            lambda db, actor: knowledge.management_page(
                db, actor, configured().clock, page, page_size
            ),
            admin=False,
        )

    @router.get(
        "/knowledge/{id}/editorial",
        operation_id="getKnowledgeEditorial",
        tags=["Knowledge"],
        response_model=knowledge.EditorialView,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 404, 422, 503)},
    )
    def knowledge_editorial(
        request: Request,
        id: UUID,
        page: Annotated[int, Query(ge=1, le=1_000_000)] = 1,
        page_size: Annotated[int, Query(ge=1, le=20)] = 10,
    ) -> Response:
        return query(
            request,
            lambda db, actor: knowledge.editorial(
                db, actor, id, configured().clock, page, page_size
            ),
            admin=False,
        )

    @router.post(
        "/knowledge/{id}/retire",
        operation_id="retireKnowledge",
        tags=["Knowledge"],
        response_model=knowledge.KnowledgeView,
        dependencies=[session_cookie_dependency(settings)],
        responses={code: {"model": Error} for code in (401, 403, 404, 409, 422, 503)},
        openapi_extra={"parameters": COMMAND_HEADERS},
    )
    def knowledge_retire(
        id: UUID, request: Request, body: knowledge.KnowledgeRetire
    ) -> Response:
        clock = configured().clock
        return change(
            request,
            "knowledge_retire",
            {"id": str(id), **body.model_dump(mode="json")},
            lambda db, actor: knowledge.retire(db, actor, id, body, clock),
            lambda db, result: knowledge.project_write(
                db, authorize(db, request, write=True), result.id, "publish", clock
            ),
            status=200,
            admin=False,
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
