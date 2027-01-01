from typing import Annotated, Any

from fastapi import APIRouter, Query, Request, Response
from sqlalchemy.orm import Session

from app.infrastructure.clock import read_utc
from app.modules.assistant.report_facts import (
    ReportFacts,
    ReportFactsQuery,
    read_report_facts,
)
from app.modules.auth.http import (
    Error,
    session_cookie_dependency,
)
from app.modules.auth.models import Account
from app.modules.organization.routing import Rejected, RouteContext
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
from app.modules.tickets.dashboard import RequesterDashboard, requester_dashboard
from app.modules.work_management.dashboard import (
    TechnicianDashboard,
    technician_dashboard,
)


def register(router: APIRouter, context: RouteContext) -> None:
    settings = context.settings
    configured = context.configured
    query = context.query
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
    def assistant_report_facts(
        request: Request, filters: Annotated[ReportFactsQuery, Query()]
    ) -> Response:
        from app.modules.reports.tickets import ReportPeriodFilters

        period = ReportPeriodFilters.model_validate(
            filters.model_dump(include=set(ReportPeriodFilters.model_fields))
        )
        details = (
            ReportFilters.model_validate(filters.model_dump())
            if filters.metric_id in {metric.value for metric in ReportMetric}
            else None
        )

        def read(db: Session, actor: Account) -> ReportFacts:
            if details is None and any(
                getattr(filters, key) is not None
                for key in ("day", "state", "priority", "assignee", "warranty_bucket")
            ):
                raise Rejected(422, "INVALID_REPORT_FILTER")
            return read_report_facts(
                db,
                actor,
                filters.metric_id,
                period,
                read_utc(configured().clock),
                detailed_filters=details,
            )

        return query(
            request,
            read,
            admin=False,
            consistent_snapshot=True,
        )

    @router.get(
        "/reports",
        operation_id="getReports",
        response_model=TicketMetricReport | WarrantyMetricReport,
        tags=["Operations"],
        dependencies=[session_cookie_dependency(settings)],
        responses=assistant_errors,
    )
    def read_report(
        request: Request, filters: Annotated[ReportFilters, Query()]
    ) -> Response:
        report = (
            warranty_report
            if filters.metric_id == ReportMetric.WARRANTY
            else ticket_report
        )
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
            lambda db, actor: coordination_report(
                db, actor, filters, read_utc(configured().clock)
            ),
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
            lambda db, actor: usage_report(
                db, actor, filters, read_utc(configured().clock)
            ),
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
                db,
                actor,
                read_utc(configured().clock),
                request_page,
                asset_page,
                page_size,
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
                db,
                actor,
                read_utc(configured().clock),
                assigned_page,
                unclaimed_page,
                risk_page,
                breach_page,
                task_page,
                page_size,
            ),
            admin=False,
            consistent_snapshot=True,
        )
