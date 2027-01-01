"""Trusted, data-free layouts bound to the enclosing authorized response."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

type Panel = Literal[
    "Message",
    "Clarify",
    "Knowledge",
    "Draft",
    "Sources",
    "Plan",
    "Candidate",
    "Proposal",
    "SlaOverview",
    "TaskQueue",
    "TicketList",
    "AssetList",
    "ApprovalList",
    "Workload",
    "Dispatch",
    "AdminSummary",
]


class SurfaceNode(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str
    component: Literal[
        "Column",
        "Message",
        "Clarify",
        "Knowledge",
        "Draft",
        "Sources",
        "Plan",
        "Candidate",
        "Proposal",
        "SlaOverview",
        "TaskQueue",
        "TicketList",
        "AssetList",
        "ApprovalList",
        "Workload",
        "Dispatch",
        "AdminSummary",
    ]
    children: list[str] | None = None


class SurfaceBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    surfaceId: str
    catalogId: str = Field(
        default="urn:itoh:a2ui:assistant:1", pattern="^urn:itoh:a2ui:assistant:1$"
    )
    components: list[SurfaceNode]


class AssistantSurface(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: str = Field(default="1.0", pattern=r"^1\.0$")
    createSurface: SurfaceBody


def layout(identifier: str, panels: list[tuple[str, Panel]]) -> AssistantSurface:
    keys = [key for key, _ in panels]
    if not keys or "root" in keys or len(set(keys)) != len(keys):
        raise ValueError("Invalid surface panel identifiers")
    root = SurfaceNode(id="root", component="Column", children=keys)
    return AssistantSurface(
        createSurface=SurfaceBody(
            surfaceId=identifier,
            components=[
                root,
                *[SurfaceNode(id=key, component=panel) for key, panel in panels],
            ],
        )
    )


def reply_layout(
    identifier: str, outcome: str, cited: bool, business: Panel | None = None
) -> AssistantSurface:
    panels: list[tuple[str, Panel]] = [("Message", "Message")]
    if business and outcome == "ANSWER":
        panels.append((business, business))
    if outcome == "DRAFT":
        panels.append(("Draft", "Draft"))
    elif outcome == "REFUSED":
        panels.append(("Knowledge", "Knowledge"))
    elif outcome == "NEEDS_INFORMATION":
        panels.append(("Clarify", "Clarify"))
    if cited and outcome in ("ANSWER", "DRAFT"):
        panels.append(("Sources", "Sources"))
    return layout(identifier, panels)
