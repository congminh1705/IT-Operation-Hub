from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_organization import ORIGIN, SETTINGS, actor
from test_private_assistant import CHATS
from test_ticket_lifecycle import command

from app.infrastructure.database import Database
from app.infrastructure.models import AuditLog, DomainEvent
from app.main import create_app
from app.modules.assistant.management_forms import FORMS, ManagementIntent
from app.modules.assistant.storage import ChatTurn
from app.modules.auth.http import AuthSettings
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


def test_assignment_lock_and_approval_cards_resolve_native_commands(
    database: Database,
) -> None:
    app = create_app(AuthService(database), SETTINGS)
    manager = TestClient(app, base_url=ORIGIN)
    actor(database, manager, "IT_MANAGER")
    paths = app.openapi()["paths"]
    for intent, path, operation in [
        ("ticket.assign", "/api/v1/tickets/{id}/assignment", "assignTicket"),
        ("task.assign", "/api/v1/tasks/{id}/assignment", "assignTask"),
        ("task.lock", "/api/v1/tasks/{id}/assignment-lock", "lockTaskAssignment"),
        ("approval.decide", "/api/v1/approvals/{id}/decisions", "decideApproval"),
    ]:
        response = manager.post(FORMS_URL, json={"intent": intent})
        assert response.status_code == 200, response.text
        native = paths[path]["post"]
        assert response.json()["operation_id"] == native["operationId"] == operation
        assert response.json()["render_mode"] == "NATIVE_FORM"
        required = {
            parameter["name"].lower()
            for parameter in native["parameters"]
            if parameter["in"] == "header" and parameter["required"]
        }
        assert {"idempotency-key", "x-csrf-token"} <= required

    with database.session() as db:
        assert db.scalar(select(func.count()).select_from(DomainEvent)) == 0


def test_assets_and_d29_route_to_native_forms_only(database: Database) -> None:
    settings = AuthSettings(
        frozenset({ORIGIN}), blocked_passwords=frozenset({"synthetic blocked value"})
    )
    app = create_app(AuthService(database), settings)
    admin, manager = [TestClient(app, base_url=ORIGIN) for _ in range(2)]
    _, admin_headers = actor(database, admin, "ADMIN")
    _, manager_headers = actor(database, manager, "IT_MANAGER")
    paths = app.openapi()["paths"]
    for intent, method, path, op in [
        (
            "asset.create",
            "post",
            "/api/v1/assets/planning-inventory",
            "createPlanningInventoryAsset",
        ),
        ("asset.edit", "patch", "/api/v1/assets/{asset_id}", "updateAsset"),
        (
            "asset.assignment",
            "post",
            "/api/v1/assets/{asset_id}/assignments",
            "assignAsset",
        ),
        ("asset.return", "post", "/api/v1/assets/{asset_id}/returns", "returnAsset"),
        (
            "asset.transition",
            "post",
            "/api/v1/assets/{asset_id}/transitions",
            "transitionAsset",
        ),
        ("admin.user_create", "post", "/api/v1/users", "createUser"),
        ("admin.user_update", "patch", "/api/v1/users/{id}", "updateUser"),
    ]:
        secure = intent.startswith("admin.")
        client = admin if secure else manager
        card = client.post(FORMS_URL, json={"intent": intent})
        assert card.status_code == 200, card.text
        assert card.json()["operation_id"] == paths[path][method]["operationId"] == op
        assert card.json()["render_mode"] == (
            "SECURE_HANDOFF" if secure else "NATIVE_FORM"
        )
        if secure:
            assert manager.post(FORMS_URL, json={"intent": intent}).status_code == 403

    credential = "Synthetic initial password marker"
    missing_proof = {
        "email": "provisioning-fixture@demo.invalid",
        "display_name": "Provisioning fixture",
        "department_id": str(uuid4()),
        "verification_id": str(uuid4()),
        "initial_password": credential,
    }
    for client, headers in ((admin, admin_headers), (manager, manager_headers)):
        refused = command(client, "/api/v1/users", headers, missing_proof)
        assert refused.status_code == 403, refused.text
        assert credential not in refused.text

    chat = command(admin, CHATS, admin_headers, {"visibility": "PUBLIC"})
    assert chat.status_code == 201
    path = f"{CHATS}/{chat.json()['id']}/messages"
    rejected = command(
        admin,
        path,
        admin_headers,
        {
            "expectedVersion": 1,
            "content": "password: " + credential,
        },
    )
    assert rejected.status_code == 422, rejected.text
    assert credential not in rejected.text
    assert admin.get(path).json()["total"] == 0
