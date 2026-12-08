"use client";

import { useEffect, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import type { WorkflowVersionView } from "@/lib/api/contract.generated";
import {
  AutomationCommandFooter,
  automationGateway,
  useAutomationCommand,
} from "./real-automation-shared";

type Step = {
  id: string;
  title: string;
  minutes: number;
  evidence: string;
  evidenceVersion: number;
  skills: string[];
  predecessors: string[];
};
const blank = (): Step => ({
  id: crypto.randomUUID(),
  title: "",
  minutes: 1,
  evidence: "",
  evidenceVersion: 1,
  skills: [],
  predecessors: [],
});
export function RealWorkflowEditor({
  base,
  refresh,
}: {
  base?: WorkflowVersionView;
  refresh: () => Promise<void>;
}) {
  const command = useAutomationCommand();
  const [title, setTitle] = useState(base?.content.title ?? "");
  const [steps, setSteps] = useState<Step[]>(() => {
    if (!base) return [blank()];
    const ids = base.content.steps.map(() => crypto.randomUUID());
    return base.content.steps.map((step, index) => ({
      id: ids[index],
      title: step.title,
      minutes: step.estimated_minutes,
      evidence: step.effort_evidence_ref,
      evidenceVersion: step.effort_evidence_version,
      skills: step.required_skill_ids,
      predecessors:
        base.content.dependencies
          ?.filter((edge) => edge.task_index === index)
          .map((edge) => ids[edge.predecessor_index]) ?? [],
    }));
  });
  const [skills, setSkills] = useState<{ id: string; name: string }[]>([]);
  useEffect(() => {
    const controller = new AbortController();
    void automationGateway
      .readTicket<{ items: typeof skills }>(
        "/api/v1/workforce/skills",
        controller.signal,
      )
      .then((result) => {
        if (!controller.signal.aborted && result.kind === "success")
          setSkills(result.data.items);
      });
    return () => controller.abort();
  }, []);
  const update = (id: string, patch: Partial<Step>) =>
    setSteps((current) =>
      current.map((step) => (step.id === id ? { ...step, ...patch } : step)),
    );
  function submit(event: FormEvent) {
    event.preventDefault();
    void command.submit(
      {
        path: "/api/v1/automation/workflows",
        method: "POST",
        body: {
          template_id: base?.template_id ?? null,
          expectedVersion: base?.version ?? 0,
          title,
          steps: steps.map((step) => ({
            title: step.title,
            estimated_minutes: step.minutes,
            effort_evidence_ref: step.evidence,
            effort_evidence_version: step.evidenceVersion,
            required_skill_ids: step.skills,
          })),
          dependencies: steps.flatMap((step, task_index) =>
            step.predecessors.map((id) => ({
              task_index,
              predecessor_index: steps.findIndex((item) => item.id === id),
            })),
          ),
        },
      },
      refresh,
    );
  }
  return (
    <form
      className="automation-form"
      onSubmit={submit}
      aria-label="Bản nháp quy trình"
    >
      <h3>{base ? `Phiên bản mới từ v${base.version}` : "Tạo quy trình"}</h3>
      <fieldset disabled={command.locked}>
        <label>
          Tên quy trình
          <input
            required
            maxLength={180}
            value={title}
            onChange={(event) => setTitle(event.target.value)}
          />
        </label>
        {steps.map((step, index) => (
          <fieldset key={step.id}>
            <legend>Bước {index + 1}</legend>
            <label>
              Tên bước
              <input
                required
                maxLength={180}
                value={step.title}
                onChange={(event) =>
                  update(step.id, { title: event.target.value })
                }
              />
            </label>
            <label>
              Ước tính phút
              <input
                required
                type="number"
                min={1}
                max={2147483647}
                value={step.minutes}
                onChange={(event) =>
                  update(step.id, { minutes: Number(event.target.value) })
                }
              />
            </label>
            <label>
              Nguồn ước tính
              <input
                required
                maxLength={120}
                value={step.evidence}
                onChange={(event) =>
                  update(step.id, { evidence: event.target.value })
                }
              />
            </label>
            <label>
              Phiên bản nguồn
              <input
                required
                type="number"
                min={1}
                value={step.evidenceVersion}
                onChange={(event) =>
                  update(step.id, {
                    evidenceVersion: Number(event.target.value),
                  })
                }
              />
            </label>
            <label>
              Kỹ năng yêu cầu
              <select
                multiple
                value={step.skills}
                onChange={(event) =>
                  update(step.id, {
                    skills: Array.from(
                      event.target.selectedOptions,
                      (option) => option.value,
                    ),
                  })
                }
              >
                {skills.map((skill) => (
                  <option key={skill.id} value={skill.id}>
                    {skill.name}
                  </option>
                ))}
              </select>
            </label>
            <label>
              Bước tiên quyết
              <select
                multiple
                value={step.predecessors}
                onChange={(event) =>
                  update(step.id, {
                    predecessors: Array.from(
                      event.target.selectedOptions,
                      (option) => option.value,
                    ),
                  })
                }
              >
                {steps
                  .filter((item) => item.id !== step.id)
                  .map((item) => (
                    <option key={item.id} value={item.id}>
                      {item.title || "Chưa đặt tên"}
                    </option>
                  ))}
              </select>
            </label>
            {steps.length > 1 && (
              <Button
                type="button"
                onClick={() =>
                  setSteps((current) =>
                    current
                      .filter((item) => item.id !== step.id)
                      .map((item) => ({
                        ...item,
                        predecessors: item.predecessors.filter(
                          (id) => id !== step.id,
                        ),
                      })),
                  )
                }
              >
                Bỏ bước {index + 1}
              </Button>
            )}
          </fieldset>
        ))}
        <Button
          type="button"
          disabled={steps.length >= 50}
          onClick={() => setSteps((current) => [...current, blank()])}
        >
          Thêm bước
        </Button>
      </fieldset>
      <AutomationCommandFooter
        command={command}
        label="Lưu bản nháp quy trình"
      />
    </form>
  );
}
