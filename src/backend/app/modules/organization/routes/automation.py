from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.infrastructure.clock import read_utc
from app.infrastructure.commands import (
    CommandResult,
)
from app.infrastructure.observability import request_identifier
from app.modules.assistant import service as assistant
from app.modules.auth.http import (
    COMMAND_HEADERS,
    Error,
    session_cookie_dependency,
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
from app.modules.organization.routing import (
    RouteContext,
    error_response,
)


def register(router: APIRouter, context: RouteContext) -> None:
    settings = context.settings
    configured = context.configured
    authorize = context.authorize
    query = context.query
    change = context.change
    assistant_readiness = context.assistant_readiness
    assistant_profile = context.assistant_profile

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
            return RunAccepted(run_id=result.id, request_id=request_identifier())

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
