import asyncio
from unittest.mock import patch
from uuid import uuid4

from app.modules.automation.gemini_demo import MODEL_ID
from app.modules.automation.provider import ProviderInput, SourceInput
from local_runtime.pilot import (
    EMBED,
    GUIDE,
    PREFIX,
    QUESTIONS,
    payload,
    transport,
)


def test_synthetic_payloads_only() -> None:
    source = SourceInput(id=uuid4(), version=1, excerpt=GUIDE)
    embed = ProviderInput(
        mode="background", operation="embedding", instruction="index", sources=(source,)
    )
    assert payload(EMBED, embed, 1)
    for question in QUESTIONS:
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
