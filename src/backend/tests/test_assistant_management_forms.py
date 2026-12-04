from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_organization import ORIGIN, SETTINGS, actor

from app.infrastructure.database import Database
from app.infrastructure.models import AuditLog, DomainEvent
from app.main import create_app
from app.modules.assistant.management_forms import FORMS, ManagementIntent
from app.modules.assistant.storage import ChatTurn
from app.modules.auth.service import AuthService

FORMS_URL = "/api/v1/assistant/management-forms"


def test_form_inventory_rejects_inputs_and_is_read_only(database: Database) -> None:
    app = create_app(AuthService(database), SETTINGS)
    admin, manager, tech, requester, anonymous = (
        TestClient(app, base_url=ORIGIN) for _ in range(5)
    )
    for client, role in [
        (admin, "ADMIN"),
        (manager, "IT_MANAGER"),
        (tech, "TECHNICIAN"),
        (requester, "REQUESTER"),
    ]:
        actor(database, client, role)

    assert set(FORMS) == set(ManagementIntent)
    for client, status in [(anonymous, 401), (requester, 403), (tech, 403)]:
        assert (
            client.post(FORMS_URL, json={"intent": "ticket.assign"}).status_code
            == status
        )
    assert (
        manager.post(FORMS_URL, json={"intent": "admin.user_create"}).status_code == 403
    )

    for intent in ManagementIntent:
        response = admin.post(FORMS_URL, json={"intent": intent})
        assert response.status_code == 200, response.text
        card = response.json()
        assert card["form_key"] == intent
        assert card["confirmation_required"] is True
        assert response.headers["cache-control"] == "no-store"
        assert set(card) == {
            "form_key",
            "destination",
            "render_mode",
            "operation_id",
            "confirmation_required",
        }
    handoff = manager.post(FORMS_URL, json={"intent": "policy.edit"}).json()
    assert handoff["render_mode"] == "UNSUPPORTED_HANDOFF"
    assert handoff["operation_id"] is None

    for field in (
        "prefill",
        "endpoint",
        "actor",
        "role",
        "confirmed",
        "initial_password",
        "verification_id",
        "email",
        "department_id",
        "payload",
    ):
        response = admin.post(
            FORMS_URL,
            json={
                "intent": "admin.user_create",
                field: "synthetic-private-field",
            },
        )
        assert response.status_code == 422
        assert "synthetic-private-field" not in response.text
    assert admin.post(FORMS_URL, json={"intent": "execute_shell"}).status_code == 422

    with database.session() as db:
        assert db.scalar(select(func.count()).select_from(ChatTurn)) == 0
        assert db.scalar(select(func.count()).select_from(DomainEvent)) == 0
        assert not any(
            "synthetic-private-field" in str(row)
            for row in db.scalars(select(AuditLog))
        )
