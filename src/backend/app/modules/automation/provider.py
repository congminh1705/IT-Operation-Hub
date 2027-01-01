"""Provider-neutral structured boundary. No database or domain command access."""

import asyncio
import math
from dataclasses import dataclass
from time import monotonic
from typing import Annotated, Literal, Protocol
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    TypeAdapter,
    ValidationError,
)

from app.infrastructure.observability import emit

type Mode = Literal["assistant", "background"]
type Operation = Literal["generation", "embedding"]
type Outcome = Literal[
    "succeeded", "refused", "invalid", "timeout", "cancelled", "unavailable"
]
type Text = Annotated[str, StringConstraints(min_length=1, max_length=4000)]


class SourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    id: UUID
    version: int = Field(ge=1)
    excerpt: Text


class ProviderInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    mode: Mode
    operation: Operation
    instruction: Text
    sources: tuple[SourceInput, ...] = Field(max_length=12)
    response_profile: Literal["plan", "candidate_ranking"] | None = None


class Proposal(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    kind: Literal["proposal", "clarification"]
    summary: Text
    source_ids: tuple[UUID, ...] = Field(max_length=12)
    plan: "ProviderPlan | None" = None
    candidate_order: tuple[UUID, ...] | None = Field(default=None, max_length=12)


class ProviderPlan(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    step_indices: tuple[Annotated[int, Field(ge=0, strict=True)], ...] = Field(
        min_length=1, max_length=50
    )
    dependencies: tuple[
        tuple[
            Annotated[int, Field(ge=0, strict=True)],
            Annotated[int, Field(ge=0, strict=True)],
        ],
        ...,
    ] = Field(max_length=1225)


class Embedding(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    values: tuple[float, ...] = Field(min_length=1, max_length=4096)


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int


@dataclass(frozen=True)
class TransportReply:
    model_id: str
    output: str | None
    usage: Usage | None = None
    refused: bool = False


class ProviderTransport(Protocol):
    async def __call__(
        self, model_id: str, request: ProviderInput, max_output_tokens: int, /
    ) -> TransportReply: ...


@dataclass(frozen=True)
class ProviderLimits:
    model_id: str
    max_input_bytes: int
    max_output_tokens: int
    timeout_seconds: float
    embedding_dimensions: int | None = None

    def __post_init__(self) -> None:
        if (
            not self.model_id.strip()
            or not 1 <= self.max_input_bytes <= 64_000
            or not 1 <= self.max_output_tokens <= 8192
            or not math.isfinite(self.timeout_seconds)
            or not 0 < self.timeout_seconds <= 120
            or (
                self.embedding_dimensions is not None
                and not 1 <= self.embedding_dimensions <= 4096
            )
        ):
            raise ValueError("Invalid provider limits.")


@dataclass(frozen=True)
class ProviderResult:
    status: Outcome
    model_id: str | None
    latency_ms: int
    usage: Usage | None = None
    output: Proposal | Embedding | None = None


def input_size(request: ProviderInput, limits: ProviderLimits) -> int:
    size = len(request.model_dump_json().encode("utf-8"))
    if size > limits.max_input_bytes:
        raise ValueError("Provider request exceeds allowed input.")
    if request.operation == "embedding" and limits.embedding_dimensions is None:
        raise ValueError("Embedding dimensions are not configured.")
    return size


async def call_provider(
    transport: ProviderTransport, request: ProviderInput, limits: ProviderLimits
) -> ProviderResult:
    result = await _invoke_provider(transport, request, limits)
    emit(
        "provider_result",
        operation=request.operation,
        mode=request.mode,
        status=result.status,
        latency_ms=result.latency_ms,
        input_tokens=result.usage.input_tokens if result.usage else None,
        output_tokens=result.usage.output_tokens if result.usage else None,
    )
    return result


async def _invoke_provider(
    transport: ProviderTransport, request: ProviderInput, limits: ProviderLimits
) -> ProviderResult:
    input_size(request, limits)
    started = monotonic()

    def elapsed() -> int:
        return max(0, int((monotonic() - started) * 1000))

    try:
        async with asyncio.timeout(limits.timeout_seconds):
            reply = await transport(limits.model_id, request, limits.max_output_tokens)
    except TimeoutError:
        return ProviderResult("timeout", None, elapsed())
    except OSError:
        return ProviderResult("unavailable", None, elapsed())

    if reply.model_id != limits.model_id:
        return ProviderResult("invalid", None, elapsed())
    usage = reply.usage
    if usage is not None and (
        type(usage.input_tokens) is not int
        or type(usage.output_tokens) is not int
        or not 0 <= usage.input_tokens <= 2_147_483_647
        or not 0 <= usage.output_tokens <= 2_147_483_647
    ):
        usage = None
    if reply.refused:
        return ProviderResult("refused", reply.model_id, elapsed(), usage)
    if reply.output is None or len(reply.output.encode("utf-8")) > 128_000:
        return ProviderResult("invalid", reply.model_id, elapsed(), usage)
    try:
        if request.operation == "generation":
            proposal = TypeAdapter(Proposal).validate_json(reply.output)
            if not set(proposal.source_ids) <= {
                source.id for source in request.sources
            }:
                return ProviderResult("invalid", reply.model_id, elapsed(), usage)
            return ProviderResult(
                "succeeded", reply.model_id, elapsed(), usage, proposal
            )
        embedding = TypeAdapter(Embedding).validate_json(reply.output)
        if len(embedding.values) == limits.embedding_dimensions and all(
            map(math.isfinite, embedding.values)
        ):
            return ProviderResult(
                "succeeded", reply.model_id, elapsed(), usage, embedding
            )
    except ValidationError:
        pass
    return ProviderResult("invalid", reply.model_id, elapsed(), usage)
