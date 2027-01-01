from typing import Any

from fastapi.testclient import TestClient
from test_organization import ORIGIN, actor
from test_private_assistant import CHATS
from test_ticket_lifecycle import command

from app.infrastructure.database import Database

pytest_plugins = ["test_assistant_task_actions"]


def test_business_chat_without_provider(
    database: Database, work: dict[str, Any]
) -> None:
    manager = TestClient(work["app"], base_url=ORIGIN)
    _, mh = actor(database, manager, "IT_MANAGER")

    def thread(
        client: TestClient, headers: dict[str, str], questions: list[str]
    ) -> list[dict[str, Any]]:
        chat = command(client, CHATS, headers, {"visibility": "PUBLIC"}).json()
        url = f"{CHATS}/{chat['id']}/messages"
        for version, question in enumerate(questions, 1):
            result = command(
                client, url, headers, {"expectedVersion": version, "content": question}
            )
            assert result.status_code == 200, (version, result.text)
        history = client.get(url)
        assert history.status_code == 200, history.text
        return list(history.json()["items"])

    sla, network, dispatch, load, approvals, metric = thread(
        manager,
        mh,
        [
            "Hôm nay có bao nhiêu ticket quá hạn?",
            "Chỉ xem nhóm Network",
            "Ai có thể xử lý?",
            "Ai đang quá tải?",
            "Có đề xuất nào đang chờ duyệt?",
            "Thời gian xử lý trung bình",
        ],
    )
    assert sla["business"]["kind"] == "SlaOverview"
    assert sum(sla["business"]["counts"].values()) == 1
    assert network["business"]["scope"] == "Network"
    admin_summary = thread(work["admin"], work["ah"], ["Tổng quan hệ thống"])[0]
    assert admin_summary["business"]["counts"]["active"] >= 4
    assert thread(manager, mh, ["Tổng quan hệ thống"])[0]["outcome"] == "REFUSED"
    assert dispatch["business"]["kind"] == "Dispatch"
    assert load["business"]["kind"] == "Workload"
    assert load["business"]["rows"] == []  # manager is not assigned to any team
    admin_load = thread(work["admin"], work["ah"], ["Ai đang quá tải?"])[0]
    assert any(
        row["id"] == str(work["tech_id"]) for row in admin_load["business"]["rows"]
    )
    assert approvals["business"]["kind"] == "ApprovalList"
    assert metric["report"]["metric_id"] == "MET08"
    denied, tickets, assets = thread(
        work["requester"],
        work["rh"],
        [
            "Tổng quan SLA",
            "Tôi đang có những ticket nào?",
            "Máy tính của tôi còn bảo hành không?",
        ],
    )
    assert denied["outcome"] == "REFUSED" and denied["business"] is None
    assert tickets["business"]["rows"][0]["id"] == str(work["tid"])
    assert assets["business"]["kind"] == "AssetList"
    assert work["ready"](2).status_code == 200
    result, ongoing, ready, reset = thread(
        work["tech"],
        work["th"],
        ["Công việc tiếp theo của tôi là gì?", "Đang làm", "Sẵn sàng", "Bỏ lọc"],
    )
    prior = thread(
        work["tech"],
        work["th"],
        ["Việc tiếp theo", "Đang làm", "Thiết bị của tôi", "Quay lại công việc"],
    )
    assert prior[-1]["business"]["kind"] == "TaskQueue"
    assert not prior[-1]["business"]["tasks"]
    assert not ongoing["business"]["tasks"]
    assert ready["business"]["tasks"] == reset["business"]["tasks"]
    assert isinstance(
        result["business"]["rows"][0]["resolution_remaining_seconds"], int
    )
    assert result["business"]["tasks"][0]["id"] == str(work["task_id"])
    assert result["surface"]["createSurface"]["components"][0]["children"] == [
        "Message",
        "TaskQueue",
    ]


def test_followup_intents() -> None:
    from app.modules.assistant.intents import intent_for

    assert intent_for("Bạn cho mình xem ticket trễ hạn nhé", []) == ["sla", ""]
    assert intent_for("Tôi nên làm việc gì trước?", []) == ["next", ""]
    assert intent_for("Chỉ P1", ["tickets", ""]) == ["tickets", "P1"]
    assert intent_for("Chỉ người còn trống", ["load", ""]) == ["load", "free"]
    assert intent_for("Chỉ xem nhóm Mạng", []) == []
    assert intent_for("Chỉ P1", ["assets", ""]) == []
    assert intent_for("Còn bảo hành", ["assets", ""]) == ["assets", "valid"]
    assert intent_for("Còn phần mềm thì sao?", ["sla", "mang"]) == ["sla", "phan mem"]


def test_warranty_rechecks_holder(database: Database) -> None:
    from datetime import date
    from uuid import UUID

    from test_organization import SETTINGS
    from test_planning_inventory import CREATE
    from test_ticket_intake import prepare_catalog

    from app.main import create_app
    from app.modules.assets.inventory import InventoryAsset
    from app.modules.auth.service import AuthService

    _, team = prepare_catalog(database)
    app = create_app(AuthService(database), SETTINGS)
    admin, holder, other = [TestClient(app, base_url=ORIGIN) for _ in range(3)]
    _, ah = actor(database, admin, "ADMIN")
    uid, rh = actor(database, holder, "REQUESTER")
    _, oh = actor(database, other, "REQUESTER")
    asset = command(
        admin,
        CREATE,
        ah,
        {
            "team_id": team,
            "code": "asset-f2",
            "asset_type": "laptop",
            "state": "In Stock",
            "source_ref": "demo",
            "source_version": 1,
        },
    ).json()["id"]
    url = f"/api/v1/assets/{asset}"
    assert (
        command(
            admin,
            url + "/assignments",
            ah,
            {"expected_version": 1, "user_id": str(uid), "notes": "DEMO"},
        ).status_code
        == 200
    )
    with database.transaction() as db:
        db.get_one(InventoryAsset, UUID(asset)).warranty_expiry = date(2099, 1, 1)

    def ask(client: TestClient, h: dict[str, str]) -> str:
        chat = command(client, CHATS, h, {"visibility": "PUBLIC"}).json()["id"]
        path = f"{CHATS}/{chat}/messages"
        for i, q in enumerate(
            ["Laptop của mình còn bảo hành không?", "Còn bảo hành", "Hết bảo hành"], 1
        ):
            assert (
                command(
                    client, path, h, {"expectedVersion": i, "content": q}
                ).status_code
                == 200
            )
        return path

    path = ask(holder, rh)
    data = holder.get(path).json()["items"]
    assert [r["business"]["total"] for r in data] == [1, 1, 0]
    assert data[0]["business"]["rows"][0]["detail"] == "Còn bảo hành"
    assert "2099" not in str(data)
    assert other.get(ask(other, oh)).json()["items"][0]["business"]["total"] == 0
    assert (
        command(
            admin, url + "/returns", ah, {"expected_version": 2, "state": "In Stock"}
        ).status_code
        == 200
    )
    assert holder.get(path).json()["items"][0]["business"]["rows"] == []
