"""Offline product-intent and provider-boundary evaluation. No network access."""

import asyncio
import json
import logging
from uuid import UUID

import pytest

from app.modules.automation.provider import (
    ProviderInput,
    ProviderLimits,
    SourceInput,
    TransportReply,
    Usage,
    call_provider,
)
from local_runtime.pilot import QUESTIONS, project_reply


@pytest.mark.parametrize(
    ("question", "outcome", "text"),
    [
        ("Mất Wi-Fi thì làm gì?", "SEARCH", QUESTIONS[0]),
        ("Cách kết nối lại mạng Sao Mai?", "SEARCH", QUESTIONS[1]),
        ("Cách tạo yêu cầu hỗ trợ mạng?", "SEARCH", QUESTIONS[2]),
        ("Tạo yêu cầu", "ANSWER", "Tạo yêu cầu"),
        ("Xem ticket", "ANSWER", "trạng thái"),
        ("SLA", "ANSWER", "thời hạn"),
        ("Đăng nhập", "ANSWER", "mật khẩu"),
        ("Tài sản", "ANSWER", "Thiết bị"),
        ("Kho kiến thức", "ANSWER", "Kho kiến thức"),
        ("Tài khoản", "NEEDS_INFORMATION", "vai trò"),
        ("Wi-Fi private-fixture-234", "REFUSED", ""),
        ("Thời tiết hôm nay", "REFUSED", ""),
    ],
)
def test_pilot_intent(question: str, outcome: str, text: str) -> None:
    for variant in (question, question.upper(), question.lower().replace(" ", "  ")):
        reply = project_reply(variant)
        assert reply.outcome == outcome
        assert text in reply.text
        if outcome == "SEARCH":
            assert reply.text in QUESTIONS


def test_followup_requires_context() -> None:
    assert project_reply("Vẫn lỗi", "Mất Wi-Fi").text == QUESTIONS[2]
    assert project_reply("Vẫn lỗi").outcome != "SEARCH"


@pytest.mark.parametrize(
    ("case", "status"),
    [
        ("supported", "succeeded"),
        ("unknown_source", "invalid"),
        ("malformed", "invalid"),
        ("unavailable", "unavailable"),
        ("refused", "refused"),
    ],
)
def test_provider_evidence_and_telemetry(
    case: str, status: str, caplog: pytest.LogCaptureFixture
) -> None:
    request = ProviderInput(
        mode="assistant",
        operation="generation",
        instruction="private-fixture",
        sources=(SourceInput(id=UUID(int=1), version=1, excerpt="private-source"),),
    )

    async def transport(*args: object) -> TransportReply:
        if case == "unavailable":
            raise OSError("private-exception")
        source = UUID(int=2 if case == "unknown_source" else 1)
        output = json.dumps(
            {
                "kind": "proposal",
                "summary": "private-answer",
                "source_ids": [str(source)],
            }
        )
        return TransportReply(
            "offline",
            "{" if case == "malformed" else output,
            Usage(30, 12),
            refused=case == "refused",
        )

    with caplog.at_level(logging.INFO, logger="uvicorn.error.itoh"):
        result = asyncio.run(
            call_provider(transport, request, ProviderLimits("offline", 1024, 100, 1))
        )
    assert result.status == status
    message = next(r.message for r in caplog.records if r.name == "uvicorn.error.itoh")
    assert "private-" not in message
    data = json.loads(message)
    assert data["status"] == status and data["latency_ms"] >= 0
    if case == "supported":
        assert (data["input_tokens"], data["output_tokens"]) == (30, 12)
