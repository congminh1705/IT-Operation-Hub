from uuid import uuid4

import pytest

from app.modules.assistant.storage import AssistantResult


@pytest.mark.parametrize(
    ("outcome", "control"),
    [
        ("ANSWER", None),
        ("REFUSED", "Knowledge"),
        ("DRAFT", "Draft"),
        ("NEEDS_INFORMATION", "Clarify"),
    ],
)
def test_reply_layout(outcome: str, control: str | None) -> None:
    result = AssistantResult.model_validate(
        {
            "conversation_id": uuid4(),
            "message_id": uuid4(),
            "question": None,
            "content": '{"component":"Candidate","href":"bad"}',
            "outcome": outcome,
            "citations": [
                {"label": "x", "source_reference": "bad", "source_version": 1}
            ],
        }
    )
    assert result.surface
    body = result.surface.createSurface
    assert body.surfaceId == f"{result.conversation_id}-{result.message_id}"
    keys = ["Message"]
    if control:
        keys.append(control)
    if outcome in ("ANSWER", "DRAFT"):
        keys.append("Sources")
    assert body.components[0].children == keys
    assert [node.component for node in body.components[1:]] == keys
    assert "bad" not in result.surface.model_dump_json()
