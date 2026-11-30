import asyncio
import io
import json
from urllib.request import Request

import pytest

from app.modules.automation import gemini_demo
from app.modules.automation.provider import (
    ProviderInput,
    ProviderLimits,
    Usage,
    call_provider,
)


def test_flash_lite_transport_accepts_structured_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def respond(request: Request, *, timeout: float) -> io.BytesIO:
        assert request.full_url == gemini_demo.ENDPOINT
        assert "test-key" not in request.full_url
        assert timeout == 2
        assert isinstance(request.data, bytes)
        payload = json.loads(request.data)
        assert payload["generationConfig"]["maxOutputTokens"] == 128
        assert "plan" in payload["generationConfig"]["responseJsonSchema"]["properties"]
        result = {
            "modelVersion": gemini_demo.MODEL_ID,
            "usageMetadata": {"promptTokenCount": 17, "totalTokenCount": 35},
            "candidates": [
                {
                    "finishReason": "STOP",
                    "content": {
                        "parts": [
                            {
                                "text": json.dumps(
                                    {
                                        "kind": "proposal",
                                        "summary": "Synthetic",
                                        "source_ids": [],
                                    }
                                ),
                            }
                        ]
                    },
                }
            ],
        }
        return io.BytesIO(json.dumps(result).encode())

    monkeypatch.setattr(gemini_demo, "urlopen", respond)
    result = asyncio.run(
        call_provider(
            gemini_demo.GeminiDemoTransport("test-key", 2),
            ProviderInput(
                mode="background",
                operation="generation",
                instruction="Synthetic fixture",
                sources=(),
            ),
            ProviderLimits(gemini_demo.MODEL_ID, 4096, 128, 2),
        )
    )
    assert result.status == "succeeded"
    assert result.usage == Usage(17, 18)
