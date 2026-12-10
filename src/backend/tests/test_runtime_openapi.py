import json
import subprocess
import sys
from pathlib import Path

from fastapi.testclient import TestClient

from app.main import create_app
from app.modules.auth.http import AuthSettings


def test_fastapi_openapi_matches_frontend_contract(tmp_path: Path) -> None:
    client = TestClient(create_app(settings=AuthSettings(frozenset())))
    response = client.get("/openapi.json")
    assert response.status_code == 200
    export = tmp_path / "runtime-openapi.json"
    export.write_text(json.dumps(response.json()), encoding="utf-8")

    script = (
        Path(__file__).resolve().parents[3] / "docs/api/generate_frontend_contract.py"
    )
    result = subprocess.run(
        [sys.executable, str(script), "--runtime", str(export)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    full_check = script.with_name("check_runtime_contract.py")
    result = subprocess.run(
        [sys.executable, str(full_check), str(export), "--prove-drift"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "Negative control rejected" in result.stdout


def test_selected_validation_errors_use_public_envelope() -> None:
    client = TestClient(create_app(settings=AuthSettings(frozenset())))
    for url in (
        "/api/v1/auth/csrf?purpose=invalid-value",
        "/api/v1/tickets?page_size=invalid-value",
        "/api/v1/tickets/invalid-value",
        "/api/v1/notifications?page_size=invalid-value",
        "/api/v1/knowledge/invalid-value/editorial",
    ):
        response = client.get(url)
        assert response.status_code == 422
        assert set(response.json()) == {"code", "message", "request_id"}
        assert "invalid-value" not in response.text
        assert response.headers.get("Cache-Control") == "no-store"


def test_dev_openapi_documents_the_dev_session_cookie() -> None:
    client = TestClient(
        create_app(settings=AuthSettings(frozenset(), secure_cookies=False))
    )
    schema = client.get("/openapi.json").json()
    assert (
        schema["components"]["securitySchemes"]["SessionCookie"]["name"]
        == "itoh_dev_session"
    )


def test_notification_read_validation_is_safe() -> None:
    client = TestClient(create_app(settings=AuthSettings(frozenset())))
    response = client.post("/api/v1/notifications/invalid-value/read")
    assert response.status_code == 422
    assert set(response.json()) == {"code", "message", "request_id"}
    assert "invalid-value" not in response.text
    assert response.headers["Cache-Control"] == "no-store"


def test_knowledge_validation_does_not_echo_draft_body() -> None:
    client = TestClient(create_app(settings=AuthSettings(frozenset())))
    private = "synthetic private text " * 5000
    response = client.post(
        "/api/v1/knowledge/00000000-0000-0000-0000-000000000001/versions",
        json={"content": private, "expectedVersion": 1},
    )
    assert response.status_code == 422
    assert "synthetic private text" not in response.text
    assert set(response.json()) == {"code", "message", "request_id"}


def test_ticket_preview_openapi_parity() -> None:
    published = json.loads(
        (Path(__file__).resolve().parents[3] / "docs/api/openapi.json").read_text(
            encoding="utf-8"
        )
    )
    runtime = create_app(settings=AuthSettings(frozenset())).openapi()
    for suffix in ("", "/{id}", "/{id}/confirm", "/{id}/outcome"):
        path = "/assistant/ticket-drafts" + suffix
        actual = runtime["paths"]["/api/v1" + path]
        expected = published["paths"][path]
        assert set(expected) == set(actual)
        for method, operation in actual.items():
            assert {
                key: value
                for key, value in expected[method].items()
                if not key.startswith("x-")
            } == operation
    for shape in ("DraftView", "FilePreview", "TicketCreate", "IntakeContext"):
        assert (
            published["components"]["schemas"][shape]
            == runtime["components"]["schemas"][shape]
        )
