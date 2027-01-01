from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy.orm import Session

from app.infrastructure.commands import (
    CommandResult,
)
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
from app.modules.auth.http import (
    COMMAND_HEADERS,
    Error,
    session_cookie_dependency,
)
from app.modules.organization.routing import Rejected, RouteContext
from app.modules.tickets.read import (
    TicketPage,
)


def register(router: APIRouter, context: RouteContext) -> None:
    settings = context.settings
    configured = context.configured
    authorize = context.authorize
    query = context.query
    change = context.change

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
            lambda db, actor: search_assets(
                db, actor, scope, q, page, page_size, state=state
            ),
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
        if (
            not isinstance(projection.asset, AssetRecord)
            or projection.asset.version != result.version
        ):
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
    def assignAsset_command(
        request: Request, asset_id: UUID, body: AssetIssue
    ) -> Response:
        return change(
            request,
            "asset.assignments",
            {"asset_id": str(asset_id), **body.model_dump(mode="json")},
            lambda db, actor: issue_asset(
                db, actor, asset_id, body, configured().clock
            ),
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
    def returnAsset_command(
        request: Request, asset_id: UUID, body: AssetReturn
    ) -> Response:
        return change(
            request,
            "asset.returns",
            {"asset_id": str(asset_id), **body.model_dump(mode="json")},
            lambda db, actor: return_asset(
                db, actor, asset_id, body, configured().clock
            ),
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
    def transitionAsset_command(
        request: Request, asset_id: UUID, body: AssetTransition
    ) -> Response:
        return change(
            request,
            "asset.transitions",
            {"asset_id": str(asset_id), **body.model_dump(mode="json")},
            lambda db, actor: transition_asset(
                db, actor, asset_id, body, configured().clock
            ),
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
