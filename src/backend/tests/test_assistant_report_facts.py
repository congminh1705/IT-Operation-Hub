from datetime import UTC, date, datetime

import pytest
from fastapi.testclient import TestClient
from test_organization import ORIGIN, SETTINGS, actor
from test_private_assistant import CHATS
from test_ticket_lifecycle import command

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.assistant.report_facts import read_report_facts, resolve_metric
from app.modules.auth.models import Account
from app.modules.auth.service import AuthService
from app.modules.reports.tickets import ReportPeriodFilters
from app.modules.tickets.assignment import TicketCommandRejected

NOW = datetime(2026, 12, 4, 5, tzinfo=UTC)


@pytest.mark.parametrize("question", ["MET99", "MET11", "MET04 and MET08", "SELECT *"])
def test_unsupported_or_ambiguous_intent(question: str) -> None:
    with pytest.raises(TicketCommandRejected) as error:
        resolve_metric(question)
    assert error.value.status == 422


def test_allowlisted_report_facts_use_native_filters_and_access(
    database: Database,
) -> None:
    app = create_app(AuthService(database, clock=lambda: NOW), SETTINGS)
    filters = ReportPeriodFilters(
        from_date=date(2026, 12, 4), to_date=date(2026, 12, 4)
    )
    for role in ("ADMIN", "IT_MANAGER", "REQUESTER", "TECHNICIAN"):
        client = TestClient(app, base_url=ORIGIN)
        identifier, _ = actor(database, client, role)
        with database.session() as db:
            account = db.get_one(Account, identifier)
            if role in {"REQUESTER", "TECHNICIAN"}:
                with pytest.raises(TicketCommandRejected) as error:
                    read_report_facts(db, account, "MET08", filters, NOW)
                assert error.value.status == 403
                continue
            questions: tuple[str, ...] = ("mean resolution", "MET10", "MET16")
            if role == "ADMIN":
                questions += ("AI usage",)
            else:
                with pytest.raises(TicketCommandRejected) as error:
                    read_report_facts(db, account, "AI usage", filters, NOW)
                assert error.value.status == 403
            for question in questions:
                facts = read_report_facts(db, account, question, filters, NOW)
                expected_scope = {
                    "MET22": "SHARED_PROVIDER_LEDGER",
                    "MET16": "VISIBLE_TEAMS"
                    if role == "IT_MANAGER"
                    else "ORGANIZATION",
                }
                assert facts.scope == expected_scope.get(
                    facts.metric_id, "ORGANIZATION"
                )
                response = client.get(facts.report_path)
                assert response.status_code == 200, response.text
                native = response.json()
                native.pop("items")
                assert facts.facts == native


def test_report_chat_preserves_unknowns_and_rechecks_history(
    database: Database,
) -> None:
    app = create_app(AuthService(database, clock=lambda: NOW), SETTINGS)
    admin, other = [TestClient(app, base_url=ORIGIN) for _ in range(2)]
    identifier, headers = actor(database, admin, "ADMIN")
    actor(database, other, "IT_MANAGER")
    created = command(admin, CHATS, headers, {"visibility": "PUBLIC"})
    assert created.status_code == 201, created.text
    url = f"{CHATS}/{created.json()['id']}/messages"
    response = command(
        admin,
        url,
        headers,
        {
            "content": "What is the AI usage?",
            "expectedVersion": 1,
            "report_filters": {"from_date": "2026-12-04", "to_date": "2026-12-04"},
        },
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert response.headers["cache-control"] == "no-store"
    assert "No data" in result["content"]
    assert result["report"]["facts"]["totals"]["estimated_cost_microusd"] is None
    assert "{" not in result["content"]
    assert result["report"]["report_path"] == result["citations"][0]["source_reference"]
    native = admin.get(result["citations"][0]["source_reference"])
    assert native.status_code == 200
    assert native.json()["totals"]["estimated_cost_microusd"] is None
    assert other.get(url).status_code == 404
    with database.transaction() as db:
        db.get_one(Account, identifier).role = "REQUESTER"
    history = admin.get(url)
    assert history.status_code == 200, history.text
    assert history.json()["items"][0]["citations"] == []
    assert history.json()["items"][0]["question"] is None
    assert "MET22" not in history.text
