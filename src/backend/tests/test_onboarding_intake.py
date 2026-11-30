from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog, ticket_payload

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.auth.models import Account
from app.modules.auth.service import AuthService
from app.modules.automation.intake import (
    publish_onboarding_clarification,
    validate_onboarding,
)
from app.modules.organization.models import TeamMember
from app.modules.tickets.assignment import TicketCommandRejected
from app.modules.tickets.conversation import list_comments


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
        clarification = publish_onboarding_clarification(db, staff, missing, clock)
        assert clarification is not None

    with database.transaction() as db:
        staff = db.get_one(Account, manager)
        owner = db.get_one(Account, requester)
        assert (
            publish_onboarding_clarification(db, staff, missing, clock) == clarification
        )
        with pytest.raises(TicketCommandRejected, match="FORBIDDEN"):
            publish_onboarding_clarification(db, owner, missing, clock)
        comments = list_comments(db, owner, missing, page=1, page_size=10)
        assert comments.total == 1
        assert comments.items[0].visibility == "PUBLIC"
        assert "Provide the employee list." in comments.items[0].content
