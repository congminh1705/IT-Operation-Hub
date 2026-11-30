import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_organization import ORIGIN, SETTINGS, actor
from test_planning_inventory import CREATE
from test_ticket_intake import prepare_catalog, ticket_payload
from test_ticket_lifecycle import command
from test_workflow_templates import URL, draft_body

from app.infrastructure.database import Database
from app.infrastructure.models import DomainEvent
from app.main import create_app
from app.modules.auth.models import Account
from app.modules.auth.service import AuthService
from app.modules.automation.budget import ProviderReservation, QuotaWindow
from app.modules.automation.gemini_demo import MODEL_ID, generate_demo_proposal
from app.modules.automation.intake import (
    evaluate_ticket_event,
    publish_onboarding_clarification,
    validate_onboarding,
)
from app.modules.automation.planning import (
    generate_and_persist_sourced_plan,
    generate_sourced_plan,
    persist_sourced_plan,
)
from app.modules.automation.provider import Proposal, ProviderInput, ProviderResult
from app.modules.organization.models import TeamMember
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.tickets.conversation import (
    CommentCreate,
    create_comment,
    list_comments,
)
from app.modules.workforce.calendar import Interval


def test_onboarding_requires_confirmed_ticket_fields_and_current_inventory(
    database: Database,
) -> None:
    category, team = prepare_catalog(database)
    instant = datetime(2026, 11, 25, tzinfo=UTC)

    def clock() -> datetime:
        return instant

    app = create_app(AuthService(database, clock), SETTINGS)
    with TestClient(app, base_url=ORIGIN) as client:
        requester, headers = actor(database, client, "REQUESTER")
        manager, _ = actor(database, TestClient(app, base_url=ORIGIN), "IT_MANAGER")
        with database.transaction() as db:
            db.add(TeamMember(team_id=UUID(team), account_id=manager, active=True))

        def create_ticket(context: dict[str, object]) -> UUID:
            result = client.post(
                "/api/v1/tickets",
                json={**ticket_payload(category), "workflow_context": context},
                headers={**headers, "Idempotency-Key": str(uuid4())},
            )
            assert result.status_code == 201
            return UUID(result.json()["id"])

        missing = create_ticket({})
        unverified_device = create_ticket(
            {
                "employees": ["Demo Employee"],
                "device_configuration": "UNKNOWN-DEVICE",
                "machine_count": 1,
                "deadline": "2026-11-26T00:00:00Z",
            }
        )

        admin = TestClient(app, base_url=ORIGIN)
        admin_id, admin_headers = actor(database, admin, "ADMIN")
        workflow = command(admin, URL, admin_headers, draft_body()).json()["id"]
        assert (
            command(
                admin,
                f"{URL}/versions/{workflow}/publish",
                admin_headers,
                {"expectedVersion": 1},
            ).status_code
            == 200
        )
        policy_url = "/api/v1/automation/policies"
        policy = command(
            admin,
            policy_url,
            admin_headers,
            {
                "workflow_version_id": workflow,
                "team_ids": [team],
                "priorities": ["P2"],
                "actions": ["assign"],
                "publish_onboarding_clarification": True,
                "activate_onboarding_plan": True,
                "starts_at": "2026-11-24T00:00:00Z",
                "expires_at": "2026-12-01T00:00:00Z",
            },
        ).json()
        ctx = {"workflow_type": "onboarding", "workflow_version_id": workflow}
        incomplete = create_ticket(ctx)

        def run_event(ticket_id: UUID) -> object:
            with database.transaction() as db:
                event = db.scalars(
                    select(DomainEvent).where(
                        DomainEvent.aggregate_id == ticket_id,
                        DomainEvent.event_type == "ticket.created",
                    )
                ).one()
                return evaluate_ticket_event(db, event, clock)["status"]

        assert run_event(incomplete) == "no_grant"
        assert (
            admin.patch(
                f"{policy_url}/{policy['id']}",
                headers={**admin_headers, "Idempotency-Key": "enable-intake"},
                json={"expectedVersion": 1, "enabled": True},
            ).status_code
            == 200
        )
        assert run_event(incomplete) == "clarification"
        assert run_event(incomplete) == "stale"
        assert (
            command(
                admin,
                CREATE,
                admin_headers,
                {
                    "team_id": team,
                    "code": "demo-1",
                    "serial": "demo-1",
                    "asset_type": "LAPTOP",
                    "state": "In Stock",
                    "source_ref": "DEMO",
                    "source_version": 1,
                },
            ).status_code
            == 201
        )
        complete = create_ticket(
            {
                **ctx,
                "employees": ["Confirmed Demo Employee"],
                "machine_count": 1,
                "device_configuration": "LAPTOP",
                "deadline": "2026-11-26T00:00:00Z",
            }
        )
        assert run_event(complete) == "eligible"

        async def generate(request: ProviderInput) -> ProviderResult:
            assert "Confirmed Demo Employee" not in request.model_dump_json()
            return ProviderResult(
                "succeeded",
                "mock",
                1,
                output=Proposal.model_validate(
                    {
                        "kind": "proposal",
                        "summary": "Synthetic workflow",
                        "source_ids": [source.id for source in request.sources],
                        "plan": {"step_indices": [0], "dependencies": []},
                    }
                ),
            )

        proposal = asyncio.run(
            generate_sourced_plan(database, admin_id, complete, clock, generate)
        )
        with database.transaction() as db:
            staff = db.get_one(Account, admin_id)
            slot = Interval(
                starts_at=instant,
                ends_at=instant.replace(hour=2),
            )
            policy_id = UUID(policy["id"])
            from app.modules.work_management.models import PlanVersion
            from app.modules.work_management.service import PlanDependencyInput

            for edge, code in [
                (
                    PlanDependencyInput(task_index=0, predecessor_index=1),
                    "UNKNOWN_PLAN_NODE",
                ),
                (
                    PlanDependencyInput(task_index=0, predecessor_index=0),
                    "INVALID_PLAN_DEPENDENCY",
                ),
            ]:
                invalid = proposal.model_copy(update={"dependencies": [edge]})
                with pytest.raises(TicketCommandRejected, match=code):
                    persist_sourced_plan(
                        db,
                        staff,
                        complete,
                        invalid,
                        policy_version=2,
                        policy_id=policy_id,
                        slots=[slot],
                        clock=clock,
                    )
            assert (
                db.scalar(
                    select(PlanVersion.id).where(PlanVersion.ticket_id == complete)
                )
                is None
            )
            draft = persist_sourced_plan(
                db,
                staff,
                complete,
                proposal,
                policy_version=1,
                policy_id=policy_id,
                slots=[slot],
                clock=clock,
            )
            assert draft.state == "Draft"
        live = os.getenv("ITOH_AI08_LIVE_SMOKE") == "1"
        window_id, intent_id = uuid4(), uuid4()
        if live:
            with database.transaction() as db:
                db.add(
                    QuotaWindow(
                        id=window_id,
                        account_scope=uuid4(),
                        starts_at=instant - timedelta(minutes=1),
                        expires_at=instant + timedelta(minutes=1),
                        verified_until=instant + timedelta(minutes=1),
                        enabled=True,
                        verified_free=True,
                        model_ids={"generation": [MODEL_ID]},
                        request_limit=3,
                        token_limit=51200,
                    )
                )

        async def generate_effective(request: ProviderInput) -> ProviderResult:
            if not live:
                return await generate(request)
            result = await generate_demo_proposal(
                database,
                window_id,
                intent_id,
                request,
                api_key=os.environ["GEMINI_API_KEY"],
                clock=clock,
            )
            with database.session() as db:
                receipt = db.scalars(
                    select(ProviderReservation).where(
                        ProviderReservation.intent_id == intent_id,
                    )
                ).one()
                print(
                    f"AI08 model={receipt.observed_model} outcome={receipt.outcome} "
                    f"elapsed_ms={receipt.latency_ms} reserved={receipt.reserved_tokens} "
                    f"input={receipt.measured_input} output={receipt.measured_output} "
                    f"cost_microusd={receipt.cost_microusd}"
                )
            return result

        identifier = asyncio.run(
            generate_and_persist_sourced_plan(
                database,
                admin_id,
                complete,
                policy_id=policy_id,
                policy_version=2,
                slots=[slot],
                clock=clock,
                generate=generate_effective,
            )
        )
        with database.transaction() as db:
            assert db.get_one(PlanVersion, identifier).state == "Effective"
            staff = db.get_one(Account, admin_id)
            with pytest.raises(TicketCommandRejected, match="STALE_PLAN_SOURCE"):
                persist_sourced_plan(
                    db,
                    staff,
                    complete,
                    proposal,
                    policy_version=2,
                    policy_id=policy_id,
                    slots=[slot],
                    clock=clock,
                )

    with database.session() as db:
        staff = db.get_one(Account, manager)
        assert validate_onboarding(db, staff, missing, clock).issues == (
            "employees",
            "quantity",
            "deadline",
            "configuration",
        )
        result = validate_onboarding(db, staff, unverified_device, clock)
        assert result.issues == ("inventory",)
        assert result.inventory_snapshot is None and not result.eligible
        with pytest.raises(TicketCommandRejected, match="FORBIDDEN"):
            validate_onboarding(db, db.get_one(Account, requester), missing, clock)

    with database.transaction() as db:
        staff = db.get_one(Account, manager)
        create_comment(
            db,
            staff,
            missing,
            CommentCreate(content="Private model draft", visibility="INTERNAL"),
            clock,
        )

    def publish(_: int) -> UUID | None:
        with database.transaction() as db:
            staff = db.get_one(Account, manager)
            current = validate_onboarding(db, staff, missing, clock)
            return publish_onboarding_clarification(
                db, staff, missing, clock, expected_version=current.ticket_version
            )

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(publish, range(2)))
    assert results[0] is not None and results[0] == results[1]

    with database.transaction() as db:
        staff = db.get_one(Account, manager)
        owner = db.get_one(Account, requester)
        current = validate_onboarding(db, staff, missing, clock)
        with pytest.raises(TicketCommandRejected, match="STALE_TICKET_VERSION"):
            publish_onboarding_clarification(
                db, staff, unverified_device, clock, expected_version=0
            )
        with pytest.raises(TicketCommandRejected, match="FORBIDDEN"):
            publish_onboarding_clarification(
                db, owner, missing, clock, expected_version=current.ticket_version
            )
        comments = list_comments(db, owner, missing, page=1, page_size=10)
        assert comments.total == 1
        assert comments.items[0].visibility == "PUBLIC"
        assert "Private model draft" not in comments.items[0].content
        assert "Provide the employee list." in comments.items[0].content
