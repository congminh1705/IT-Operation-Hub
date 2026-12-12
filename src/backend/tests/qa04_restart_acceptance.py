"""Explicit local-only AC-X08 restart rehearsal; no restore/deployment claim."""

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import make_url
from test_attachment_api import FILE, PDF
from test_organization import ORIGIN, SETTINGS, actor
from test_ticket_intake import prepare_catalog
from test_ticket_lifecycle import command
from test_ticket_reads import create_ticket

from app.infrastructure.database import Database
from app.main import create_app
from app.modules.attachments.storage import LocalStorage
from app.modules.auth.service import AuthService

PROBE = """
import json,os
from datetime import datetime
from pathlib import Path
from fastapi.testclient import TestClient
from test_organization import ORIGIN, SETTINGS
from app.infrastructure.database import Database,create_database_engine
from app.modules.attachments.storage import LocalStorage
from app.main import create_app
from app.modules.auth.service import AuthService
db=Database(create_database_engine(os.environ['QA04_SCHEMA_URL']))
app=create_app(AuthService(db,clock=lambda:datetime.fromisoformat(os.environ['QA04_COMPARISON_CLOCK'])),SETTINGS,attachment_storage=LocalStorage(Path(os.environ['QA04_PRIVATE_FILES'])))
client=TestClient(app,base_url=ORIGIN,cookies=json.loads(os.environ['QA04_COOKIES']))
result={}
for name,url in json.loads(os.environ['QA04_PROBE_URLS']).items():
 response=client.get(url)
 assert response.status_code==200,(name,response.status_code)
 result[name]=response.content.hex() if name=='download' else response.json()
print(json.dumps(result))
db.engine.dispose()
"""


def test_app_and_postgres_restart_preserve_native_facts(
    database: Database, tmp_path: Path
) -> None:
    if os.getenv("ITOH_QA04_RESTART") != "1":
        pytest.skip("Explicit isolated local PostgreSQL restart required")
    url = make_url(os.environ["ITOH_TEST_DATABASE_URL"])
    assert url.host == "127.0.0.1" and url.port == 55433 and url.database == "itoh"
    docker = ["wsl.exe", "-d", "Ubuntu", "--", "docker"]
    container = "itoh-ops07-pgvector"
    inspected = subprocess.run(
        docker + ["inspect", container], capture_output=True, text=True, check=True
    )
    info = json.loads(inspected.stdout)[0]
    assert "pgvector" in info["Config"]["Image"]
    assert info["NetworkSettings"]["Ports"]["5432/tcp"][0]["HostPort"] == "55433"
    category, team = prepare_catalog(database)
    now = datetime.now(UTC)
    app = create_app(
        AuthService(database, clock=lambda: now),
        SETTINGS,
        attachment_storage=LocalStorage(tmp_path),
    )
    admin, owner = [TestClient(app, base_url=ORIGIN) for _ in range(2)]
    _, admin_headers = actor(database, admin, "ADMIN")
    owner_id, owner_headers = actor(database, owner, "REQUESTER")
    asset = command(
        admin,
        "/api/v1/assets/planning-inventory",
        admin_headers,
        {
            "team_id": team,
            "code": "QA04-RESTART-01",
            "asset_type": "LAPTOP",
            "state": "In Stock",
            "source_ref": "SYNTHETIC-QA04",
            "source_version": 1,
        },
    )
    assert asset.status_code == 201, asset.text
    asset_path = "/api/v1/assets/" + asset.json()["id"]
    issued = command(
        admin,
        asset_path + "/assignments",
        admin_headers,
        {
            "expected_version": 1,
            "user_id": str(owner_id),
            "notes": "Synthetic restart proof",
        },
    )
    assert issued.status_code == 200, issued.text
    ticket = create_ticket(
        owner, owner_headers, category, "Synthetic QA04 restart ticket"
    )
    ticket_path = "/api/v1/tickets/" + ticket["id"]
    comment = command(
        owner,
        ticket_path + "/comments",
        owner_headers,
        {
            "content": "Synthetic persisted comment",
            "visibility": "PUBLIC",
        },
    )
    assert comment.status_code == 201, comment.text
    uploaded = command(
        owner, ticket_path + "/attachments", owner_headers, {"files": [FILE]}
    )
    assert uploaded.status_code == 201, uploaded.text
    download = "/api/v1/attachments/" + uploaded.json()["items"][0]["id"] + "/download"
    assert owner.get(download).content == PDF
    with database.session() as db:
        schema = str(
            db.connection().exec_driver_sql("SELECT current_schema()").scalar_one()
        )
    assert schema.startswith("fnd02_") and UUID(schema.removeprefix("fnd02_"))
    probe_url = url.update_query_dict({"options": "-csearch_path=" + schema})
    urls = {
        "ticket": ticket_path,
        "comments": ticket_path + "/comments",
        "download": download,
        "asset": asset_path,
    }
    env = {
        **os.environ,
        "PYTHONPATH": str(Path(__file__).resolve().parent),
        "QA04_SCHEMA_URL": probe_url.render_as_string(hide_password=False),
        "QA04_PRIVATE_FILES": str(tmp_path),
        "QA04_COMPARISON_CLOCK": now.isoformat(),
        "QA04_COOKIES": json.dumps(dict(owner.cookies)),
        "QA04_PROBE_URLS": json.dumps(urls),
    }

    def probe() -> dict[str, object]:
        run = subprocess.run(
            [sys.executable, "-c", PROBE],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        )
        result: dict[str, object] = json.loads(run.stdout)
        return result

    before = probe()  # First independent application process exits here.
    database.engine.dispose()
    restart = subprocess.run(
        docker + ["restart", container], capture_output=True, text=True, check=True
    )
    assert restart.stdout.strip() == container
    ready = subprocess.run(
        docker + ["exec", container, "pg_isready", "-U", "itoh", "-d", "itoh"],
        capture_output=True,
        text=True,
        check=True,
    )
    after = probe()  # New application process and connection after actual PG restart.
    assert after == before
    evidence = (
        Path(__file__).resolve().parents[3] / "docs/implementation/evidence/QA-04.03"
    )
    evidence.mkdir(exist_ok=True)
    (evidence / "restart-result.json").write_text(
        json.dumps(
            {
                "status": "pass",
                "scope": "AC-X08 synthetic app-process and actual local PostgreSQL container restart; not backup/restore",
                "container_image": info["Config"]["Image"],
                "pg_ready": ready.returncode == 0,
                "native_post_restart_equal": list(urls),
                "ticket_id": ticket["id"],
                "comment_id": comment.json()["id"],
                "asset_id": asset.json()["id"],
                "private_file_equal": True,
                "session_persisted": True,
                "schema_dropped_by_fixture": True,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
