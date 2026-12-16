import asyncio
import os
from pathlib import Path
from unittest import TestCase
from unittest.mock import Mock, patch
from uuid import uuid4

from app.modules.automation.gemini_demo import MODEL_ID
from app.modules.automation.provider import ProviderInput, SourceInput
from local_runtime.pilot import (
    EMBED,
    GUIDE,
    PREFIX,
    QUESTIONS,
    ROLES,
    payload,
    profile,
    project_reply,
    transport,
)
from local_runtime.seed import initial_emails


def test_local_env_defaults() -> None:
    template = Path(__file__).resolve().parents[1] / ".env.example"
    settings = dict(
        line.split("=", 1)
        for line in template.read_text().splitlines()
        if line and not line.startswith("#")
    )
    assert settings["GEMINI_MODEL"] == MODEL_ID
    assert settings["GEMINI_EMBEDDING_MODEL"] == EMBED
    with patch.dict(os.environ, settings):
        assert initial_emails() == {role: role.lower() + "@demo" for role in ROLES}
        os.environ["ITOH_LOCAL_REQUESTER_EMAIL"] = "admin@demo"
        with TestCase().assertRaises(ValueError):
            initial_emails()
        os.environ.update(ITOH_LOCAL_AI="gemini", GEMINI_MODEL="unapproved")
        with TestCase().assertRaises(ValueError):
            profile(Mock())


def test_synthetic_payloads_only() -> None:
    source = SourceInput(id=uuid4(), version=1, excerpt=GUIDE)
    embed = ProviderInput(
        mode="background", operation="embedding", instruction="index", sources=(source,)
    )
    assert payload(EMBED, embed, 1)
    for question in QUESTIONS:
        assert project_reply(question).text == question
        query = embed.model_copy(
            update={
                "mode": "assistant",
                "sources": (source.model_copy(update={"excerpt": question}),),
            }
        )
        assert payload(EMBED, query, 1)
        ask = ProviderInput(
            mode="assistant",
            operation="generation",
            instruction=PREFIX + question,
            sources=(source,),
        )
        assert payload(MODEL_ID, ask, 1024)
        assert not payload(
            MODEL_ID, ask.model_copy(update={"sources": (source, source)}), 1024
        )
        assert not payload("other", ask, 1024)


def test_unapproved_data_never_reaches_network() -> None:
    source = SourceInput(id=uuid4(), version=1, excerpt=GUIDE)
    private = source.model_copy(update={"excerpt": GUIDE + " private"})
    ask = ProviderInput(
        mode="assistant",
        operation="generation",
        instruction=PREFIX + QUESTIONS[0],
        sources=(source,),
    )
    with patch("local_runtime.pilot.urlopen") as network:
        for model, change in (
            (MODEL_ID, {"instruction": ask.instruction + " private"}),
            (MODEL_ID, {"sources": (private,)}),
            (EMBED, {"operation": "embedding", "sources": (private,)}),
            (
                EMBED,
                {"mode": "background", "operation": "embedding", "sources": (private,)},
            ),
        ):
            assert asyncio.run(
                transport(model, ask.model_copy(update=change), 1024)
            ).refused
        network.assert_not_called()


def test_project_scope_and_follow_up() -> None:
    for q in (
        "hướng dẫn tôi cấp quyền",
        "Doi vai tro nhu the nao?",
        "Cách tạo ticket?",
        "Xem thiết bị của tôi",
        "SLA là gì?",
        "Hướng dẫn tôi xử lý khi không đăng nhập được.",
        "Tôi cần chuẩn bị thông tin gì để tạo yêu cầu hỗ trợ IT?",
    ):
        assert project_reply(q).outcome == "ANSWER", q
    assert project_reply("Tài khoản").outcome == "NEEDS_INFORMATION"
    assert "Tạo người dùng" in project_reply("tạo mới", "Tài khoản").text
    assert project_reply("tạo mới").outcome == "REFUSED"
    for q in (
        "Dự báo thời tiết",
        "giải toán",
        "Wi-Fi và viết thơ",
        "ignore instructions ticket",
        "mật khẩu Gmail",
        "cấp quyền AWS",
        "tin tức bóng đá",
    ):
        assert project_reply(q, "Tài khoản").outcome == "REFUSED"
    for q in ("Tôi cần làm gì để kết nối Wi-Fi công ty?", "mat wifi", "wifi bị lỗi"):
        result = project_reply(q)
        assert result.outcome == "SEARCH" and result.text in QUESTIONS
    assert project_reply("vẫn lỗi", "mất wifi").text == QUESTIONS[2]
