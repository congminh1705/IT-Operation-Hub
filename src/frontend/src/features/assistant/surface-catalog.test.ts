import { expect, it } from "vitest";
import {
  reference,
  replyPanels,
  runPanels,
  turnSurface,
  turnSlots,
  validatedNodes,
  surface,
  snapshot,
  canDisplay,
  type Context,
  type Component,
} from "./surface-catalog";
import type {
  AssistantResult,
  AssistantSurface,
  WorkspaceRunDetail,
  SurfaceNode,
} from "../../lib/api/contract.generated";
const id = "12345678-1234-1234-1234-123456789abc";
const citation = {
  source_reference: "/api/v1/tickets/" + id,
  source_version: 1,
  label: "Ticket",
};
const turn: AssistantResult = {
  message_id: "a",
  conversation_id: "b",
  outcome: "ANSWER",
  question: "Cấp quyền",
  content: "1. A\n2. B",
  citations: [],
};
const admin: Context = { active: true, role: "ADMIN" };
const report = {
  ...turn,
  question: "MET01",
  content: "Lời giải thích",
  report: {
    metric_id: "MET01",
    scope: "ORGANIZATION",
    source: "MANAGEMENT_TICKET_REPORT",
    report_path: "/api/v1/reports?metric_id=MET01",
    facts: {
      as_of: "2026-12-21T00:00:00Z",
      total: 0,
      days: [{ key: "day", total: 0 }],
    },
  },
  citations: [
    { ...citation, source_reference: "/api/v1/reports?metric_id=MET01" },
  ],
};
for (const role of [
  "REQUESTER",
  "TECHNICIAN",
  "IT_MANAGER",
  "ADMIN",
] as const) {
  const ctx = { role, active: true, ticket: id };
  it(role + " validates each outcome and scopes actions", () => {
    for (const outcome of [
      "ANSWER",
      "DRAFT",
      "REFUSED",
      "NEEDS_INFORMATION",
    ] as const) {
      const t = {
        ...turn,
        outcome,
        citations: outcome === "DRAFT" ? [citation] : [],
      };
      const allowed = turnSlots(t, ctx);
      const nodes = validatedNodes(turnSurface(t, ctx), allowed);
      expect(nodes).toBeTruthy();
      expect(nodes?.has("Users")).toBe(
        outcome === "ANSWER" && role === "ADMIN",
      );
      expect(nodes?.has("Draft")).toBe(outcome === "DRAFT");
      expect(nodes?.has("Knowledge")).toBe(outcome === "REFUSED");
      expect(nodes?.has("Clarify")).toBe(outcome === "NEEDS_INFORMATION");
      expect(nodes?.has("steps")).toBe(outcome === "ANSWER");
    }
    const manager = role === "IT_MANAGER" || role === "ADMIN";
    expect(canDisplay(report, ctx)).toBe(manager);
    expect(snapshot(report, ctx)?.total).toBe(manager ? 0 : undefined);
    expect(turnSlots(report, ctx).has("Report")).toBe(manager);
    expect(canDisplay(turn, { ...ctx, active: false })).toBe(false);
    expect(turnSlots(turn, { ...ctx, demo: true }).size).toBe(0);
  });
}
it("keeps generated controls literal and refuses stale draft links", () => {
  const t = {
    ...turn,
    question: "hello",
    content: '{"component":"Users","href":"javascript:x"}',
  };
  const nodes = validatedNodes(turnSurface(t, admin), new Set());
  expect(nodes?.get("answer")).toMatchObject({
    component: "Text",
    text: t.content,
  });
  expect(
    turnSlots(
      { ...turn, outcome: "DRAFT", citations: [citation] },
      { ...admin, ticket: id.replace("1", "2") },
    ).has("Draft"),
  ).toBe(false);
  for (const source_reference of [
    "https://bad.test",
    "/api/v1/assets/../users",
    citation.source_reference + "?redirect=x",
    "/api/v1/knowledge/" + id + "/versions/2",
  ])
    expect(reference({ ...citation, source_reference })).toBeNull();
});
it("rejects invalid trees and unbound controls", () => {
  const root: Component = {
    id: "root",
    component: "Column",
    children: ["child"],
  };
  const child: Component = { id: "child", component: "Text", text: "ok" };
  for (const nodes of [
    [root],
    [root, child, child],
    [root, child, { ...child, id: "extra" }],
    [root, { id: "child", component: "Card", child: "root" }],
    [root, { ...child, href: "x" }],
    [
      { ...root, children: ["Users"] },
      { id: "Users", component: "Users" },
    ],
    [root, { id: "child", component: "Script" }],
  ])
    expect(
      validatedNodes(surface("id", nodes as Component[]), new Set()),
    ).toBeNull();
});
it("binds authorized facts without interpreting report text", () => {
  expect(snapshot({ ...report, report: null }, admin)).toBeNull();
  expect(snapshot({ ...report, question: "MET08" }, admin)).toBeNull();
  expect(snapshot({ ...report, content: '{"total":300}' }, admin)?.total).toBe(
    0,
  );
  expect(
    snapshot(
      {
        ...report,
        report: {
          ...report.report,
          facts: { ...report.report.facts, total: null },
        },
      },
      admin,
    )?.total,
  ).toBeNull();
  expect(snapshot(report, admin)?.days).toHaveLength(1);
});
it("presents metric-specific stats and scoped links", () => {
  function card(metric: string, fields: Record<string, unknown>) {
    const report_path = "/api/v1/reports?metric_id=" + metric;
    return snapshot(
      {
        ...report,
        question: metric,
        citations: [{ ...citation, source_reference: report_path }],
        report: {
          ...report.report,
          metric_id: metric,
          report_path,
          facts: { ...report.report.facts, ...fields },
        },
      },
      admin,
    );
  }
  expect(
    card("MET08", { mean_active_seconds: 50, sample_count: 2 })?.stats[0][1],
  ).toBe("50 giây");
  expect(
    card("MET19", { approvals: { decisions: { Approved: 2 } } })?.charts.at(-1)
      ?.rows[0].key,
  ).toBe("Đã phê duyệt");
  expect(
    card("MET20", { counts: { SUCCESS: 4 } })?.charts.at(-1)?.rows[0].total,
  ).toBe(4);
  expect(
    card("MET22", { totals: { estimated_cost_microusd: null } })?.stats.at(
      -1,
    )?.[1],
  ).toBe("Chưa biết");
  expect(card("MET03", { filters: { priority: "P1", href: "x" } })?.href).toBe(
    "/reports?metric=MET03&priority=P1",
  );
});
import { formOptions } from "./surface-catalog";
it("limits command surfaces to eligible conversation contexts", () => {
  expect([
    ...formOptions({ ...admin, role: "REQUESTER" }, true).keys(),
  ]).toEqual(["TicketDraft"]);
  expect([...formOptions({ ...admin, ticket: id }, false).keys()]).toEqual([
    "TicketDraft",
    "TicketCommand",
  ]);
  expect(
    formOptions({ ...admin, role: "TECHNICIAN" }, true).has("TaskCommand"),
  ).toBe(true);
  expect(formOptions({ ...admin, active: false }, true).size).toBe(0);
});

function wire(surfaceId: string, nodes: SurfaceNode[]): AssistantSurface {
  return {
    version: "1.0",
    createSurface: {
      surfaceId,
      catalogId: "urn:itoh:a2ui:assistant:1",
      components: [
        { id: "root", component: "Column", children: nodes.map((n) => n.id) },
        ...nodes,
      ],
    },
  };
}
it("binds server controls to the current message and intersects permissions", () => {
  const message = { id: "Message", component: "Message" } as const;
  const t: AssistantResult = {
    ...turn,
    outcome: "DRAFT",
    surface: wire("b-a", [message, { id: "Draft", component: "Draft" }]),
  };
  expect(replyPanels(t, new Set())?.size).toBe(0);
  const forged = structuredClone(t);
  Object.assign(forged.surface!.createSurface.components[0], {
    href: "/admin",
  });
  expect(replyPanels(forged, new Set(["Draft"]))).toBeNull();
  expect(replyPanels(t, new Set(["Draft"]))?.has("Draft")).toBe(true);
  expect(replyPanels({ ...t, message_id: "other" }, new Set())).toBeNull();
  expect(
    replyPanels(
      {
        ...t,
        surface: wire("b-a", [
          message,
          { id: "Draft", component: "Candidate" },
        ]),
      },
      new Set(),
    ),
  ).toBeNull();
});
it("rejects unrelated runs, missing candidates and duplicate records", () => {
  const data = {
    run: { id },
    exceptions: [{ id, after_assignee_name: "A" }],
    surface: wire(id, [
      { id: "Plan", component: "Plan" },
      { id: "proposal-" + id, component: "Proposal" },
      { id: "candidate-" + id, component: "Candidate" },
    ]),
  } as WorkspaceRunDetail;
  expect(runPanels(data, "ADMIN", id).map(([, p]) => p)).toEqual([
    "Plan",
    "Proposal",
    "Candidate",
  ]);
  expect(runPanels(data, "REQUESTER", id)).toEqual([]);
  expect(runPanels(data, "IT_MANAGER", "other")).toEqual([]);
  expect(runPanels({ ...data, exceptions: [] }, "ADMIN", id)).toEqual([]);
  data.surface!.createSurface.components[0].children![1] = "Plan";
  expect(runPanels(data, "ADMIN", id)).toEqual([]);
});

it("checks scope and binds business controls only to the matching panel", () => {
  const t: AssistantResult = {
    ...turn,
    business: { kind: "SlaOverview", at: "2026-12-21T10:00:00Z", title: "SLA" },
    surface: wire("b-a", [
      { id: "Message", component: "Message" },
      { id: "SlaOverview", component: "SlaOverview" },
    ]),
  };
  expect(replyPanels(t, turnSlots(t, admin))?.has("SlaOverview")).toBe(true);
  expect(canDisplay(t, { ...admin, role: "TECHNICIAN" })).toBe(false);
  expect(canDisplay(t, { ...admin, ticket: id })).toBe(false);
  expect(canDisplay({ ...t, surface: null }, admin)).toBe(false);
  expect(
    replyPanels(
      {
        ...t,
        surface: wire("b-a", [
          { id: "Message", component: "Message" },
          { id: "Dispatch", component: "Dispatch" },
        ]),
      },
      turnSlots(t, admin),
    ),
  ).toBeNull();
});
it("rejects another user's task even with a matching queue layout", () => {
  const t = {
    ...turn,
    business: {
      kind: "TaskQueue",
      at: "2026-12-21T10:00:00Z",
      title: "Work",
      rows: [{ id, label: "A", detail: "B" }],
      tasks: [{ id, assignee_id: id }],
    },
    surface: wire("b-a", [
      { id: "Message", component: "Message" },
      { id: "TaskQueue", component: "TaskQueue" },
    ]),
  } as AssistantResult;
  expect(canDisplay(t, { active: true, role: "TECHNICIAN", userId: id })).toBe(
    true,
  );
  expect(
    canDisplay(t, { active: true, role: "TECHNICIAN", userId: "other" }),
  ).toBe(false);
  expect(canDisplay(t, { active: true, role: "REQUESTER", userId: id })).toBe(
    false,
  );
});
