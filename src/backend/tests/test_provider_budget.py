import asyncio

from app.modules.automation.provider import (
    ProviderInput,
    ProviderLimits,
    TransportReply,
    call_provider,
)


def test_provider_rejects_invalid_refusal_and_timeout() -> None:
    request = ProviderInput(
        mode="assistant",
        operation="generation",
        instruction="Synthetic case",
        sources=(),
    )
    limits = ProviderLimits("fixture-gemini", 1000, 100, 0.01)

    async def invalid(*args):
        return TransportReply(
            "fixture-gemini", '{"kind":"proposal","summary":"x","source_ids":["123"]}'
        )

    async def refused(*args):
        return TransportReply("fixture-gemini", None, refused=True)

    async def timeout(*args):
        await asyncio.sleep(1)
        return TransportReply("fixture-gemini", None)

    assert asyncio.run(call_provider(invalid, request, limits)).status == "invalid"
    assert asyncio.run(call_provider(refused, request, limits)).status == "refused"
    assert asyncio.run(call_provider(timeout, request, limits)).status == "timeout"
