import Link from "next/link";
import type { ReactNode } from "react";
import type { AssistantResult } from "@/lib/api/contract.generated";
import { Icon } from "@/components/layout/icon";

const resultTitles = {
  ANSWER: "Trợ lý AI",
  DRAFT: "Bản nháp phản hồi",
  REFUSED: "Không thể thực hiện",
  NEEDS_INFORMATION: "Cần thêm thông tin",
} satisfies Record<AssistantResult["outcome"], string>;

type Component =
  | { id: string; component: "Column"; children: string[] }
  | { id: string; component: "Card"; child: string }
  | { id: string; component: "Text"; text: string };

// A2UI 1.0 Basic Catalog subset. Only the adapter defines layout and IDs.
// Model output stays literal text, never a component, URL or action.
export function turnSurface(turn: AssistantResult) {
  const body = ["title"];
  const components: Component[] = [
    {
      id: "root",
      component: "Column",
      children: turn.question ? ["question", "reply"] : ["reply"],
    },
    { id: "reply", component: "Card", child: "body" },
    { id: "body", component: "Column", children: body },
    { id: "title", component: "Text", text: resultTitles[turn.outcome] },
  ];
  const lines = turn.content.trim().split(/\r?\n/);
  const start = lines.findIndex((line) => /^1[.)]\s+/.test(line));
  const steps: string[] = [];
  if (turn.outcome === "ANSWER" && start >= 0) {
    for (const line of lines.slice(start)) {
      const match = line.match(/^(\d+)[.)]\s+(.+)$/);
      if (!match || Number(match[1]) !== steps.length + 1) break;
      steps.push(match[2]);
    }
  }
  function addText(id: string, text: string) {
    if (!text.trim()) return;
    body.push(id);
    components.push({ id, component: "Text", text });
  }
  if (steps.length >= 2) {
    addText("intro", lines.slice(0, start).join("\n"));
    body.push("steps");
    const ids = steps.map((_, i) => "step-" + (i + 1));
    components.push({ id: "steps", component: "Column", children: ids });
    steps.forEach((text, i) => {
      const id = ids[i];
      components.push(
        { id, component: "Card", child: id + "-label" },
        { id: id + "-label", component: "Text", text },
      );
    });
    addText("note", lines.slice(start + steps.length).join("\n"));
  } else addText("answer", turn.content);

  if (turn.question)
    components.push({ id: "question", component: "Text", text: turn.question });
  return {
    version: "1.0",
    createSurface: {
      surfaceId: turn.conversation_id + "-" + turn.message_id,
      catalogId:
        "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json",
      components,
    },
  };
}

export function AssistantSurface({
  turn,
  canManageUsers,
  children,
}: {
  turn: AssistantResult;
  canManageUsers: boolean;
  children: ReactNode;
}) {
  const { createSurface } = turnSurface(turn);
  const nodes = new Map(
    createSurface.components.map((node) => [node.id, node]),
  );
  const accessGuide =
    canManageUsers &&
    turn.outcome === "ANSWER" &&
    !turn.citations.length &&
    turn.content.startsWith("Để cấp quyền trong IT Operation Hub,") &&
    nodes.has("steps");
  function renderNode(id: string): ReactNode {
    const node = nodes.get(id);
    if (!node) return null;
    switch (node.component) {
      case "Column":
        if (id === "steps")
          return (
            <ol key={id} className="chat-steps">
              {node.children.map(renderNode)}
            </ol>
          );
        return <div key={id}>{node.children.map(renderNode)}</div>;
      case "Card":
        if (id !== "reply") return <li key={id}>{renderNode(node.child)}</li>;
        return (
          <div key={id} className="chat-answer" data-outcome={turn.outcome}>
            {renderNode(node.child)}
            {accessGuide && (
              <nav aria-label="Quản lý quyền" className="chat-destinations">
                <Link href="/admin/users">
                  Mở danh sách người dùng <span aria-hidden="true">→</span>
                </Link>
                <Link href="/admin/users/new">
                  <span aria-hidden="true">＋</span> Tạo người dùng
                </Link>
              </nav>
            )}
            {children}
          </div>
        );
      case "Text":
        return id === "title" ? (
          <strong key={id}>
            <Icon name="ai" />
            {node.text}
          </strong>
        ) : (
          <p
            key={id}
            className={
              id === "question"
                ? "chat-question"
                : id === "note"
                  ? "chat-note"
                  : undefined
            }
          >
            {node.text}
          </p>
        );
    }
  }
  return renderNode("root");
}
