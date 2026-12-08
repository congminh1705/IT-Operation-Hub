"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { Button } from "@/components/ui/button";
import { createHttpAccountGateway } from "@/lib/api/http-account";

const gateway = createHttpAccountGateway();
type Profile = { version: number; verified_skill_ids: string[] };
type Skills = { items: { id: string; name: string }[] };

export function RealWorkforceEditor({
  id,
  refresh,
  canVerify = true,
}: {
  id: string;
  refresh: () => Promise<void>;
  canVerify?: boolean;
}) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [skills, setSkills] = useState<Skills | null>(null);
  const [mode, setMode] = useState<"calendar" | "absence" | "skill">(
    "calendar",
  );
  const [busy, setBusy] = useState(false);
  const [unknown, setUnknown] = useState(false);
  const [preview, setPreview] = useState(false);
  const [message, setMessage] = useState("");
  const [verify, setVerify] = useState(true);
  const [holiday, setHoliday] = useState(false);
  const request = useRef<{
    path: `/api/v1/workforce/${string}`;
    method: "PATCH" | "POST";
    key: string;
    body: Record<string, unknown>;
  } | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    void Promise.all([
      gateway.readTicket<Profile>(
        `/api/v1/workforce/${encodeURIComponent(id)}`,
        controller.signal,
      ),
      gateway.readTicket<Skills>("/api/v1/workforce/skills", controller.signal),
    ]).then(([person, catalog]) => {
      if (controller.signal.aborted) return;
      if (person.kind === "success") setProfile(person.data);
      if (catalog.kind === "success") setSkills(catalog.data);
    });
    return () => controller.abort();
  }, [id]);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (busy || !profile) return;
    const values = new FormData(event.currentTarget);
    const reason = String(values.get("reason"));
    const start = String(values.get("start"));
    const end = String(values.get("end"));
    const path = `/api/v1/workforce/${encodeURIComponent(id)}` as const;
    const body: Record<string, unknown> = {
      expectedVersion: profile.version,
      reason,
    };
    if (mode === "calendar") {
      const date = String(values.get("date"));
      body.days = [
        {
          local_date: date,
          holiday,
          budget_minutes: holiday ? 0 : Number(values.get("budget")),
          working_intervals: holiday
            ? []
            : [
                {
                  starts_at: `${date}T${start}:00+07:00`,
                  ends_at: `${date}T${end}:00+07:00`,
                },
              ],
        },
      ];
    } else if (mode === "absence") {
      body.starts_at = `${start}:00+07:00`;
      body.ends_at = `${end}:00+07:00`;
    } else {
      const verified = values.get("verified") === "yes";
      body.skills = [
        {
          skill_id: String(values.get("skill")),
          verified,
          evidence_ref: verified ? String(values.get("evidence")) : null,
          evidence_version: verified
            ? Number(values.get("evidenceVersion"))
            : null,
          expires_at:
            verified && values.get("expiry")
              ? `${values.get("expiry")}:00+07:00`
              : null,
        },
      ];
    }
    const intent = request.current ?? {
      path: mode === "absence" ? (`${path}/absences` as const) : path,
      method: mode === "absence" ? ("POST" as const) : ("PATCH" as const),
      body,
      key: crypto.randomUUID(),
    };
    request.current = intent;
    if (!preview) {
      setPreview(true);
      return;
    }
    setBusy(true);
    const outcome = await gateway.ticket<{ version: number }>(
      intent.path,
      intent,
    );
    if (outcome.kind === "success") {
      request.current = null;
      setPreview(false);
      setUnknown(false);
      const current = await gateway.readTicket<Profile>(path);
      if (current.kind === "success") setProfile(current.data);
      else setProfile(null);
      setMessage("Đã lưu cấu hình nhân sự.");
      await refresh();
    } else if (
      outcome.kind === "unknown" ||
      outcome.kind === "pending" ||
      outcome.kind === "unavailable"
    ) {
      setUnknown(true);
      setMessage("Chưa xác nhận thay đổi. Kiểm tra lại cùng nội dung.");
    } else {
      request.current = null;
      setPreview(false);
      setUnknown(false);
      setMessage(`Không thể lưu cấu hình (${outcome.error.code}).`);
      const current = await gateway.readTicket<Profile>(path);
      if (current.kind === "success") setProfile(current.data);
      await refresh();
    }
    setBusy(false);
  }

  return (
    <details>
      <summary>Chỉnh lịch và kỹ năng</summary>
      {!profile && <p role="status">Chưa tải được hồ sơ nhân sự.</p>}
      <form
        className="workforce-editor"
        onSubmit={(event) => void submit(event)}
      >
        <fieldset disabled={!profile || busy || unknown || preview}>
          <label>
            Loại cập nhật
            <select
              aria-label="Loại cập nhật"
              value={mode}
              onChange={(event) => setMode(event.target.value as typeof mode)}
            >
              <option value="calendar">Lịch làm việc</option>
              <option value="absence">Vắng mặt</option>
              {canVerify && <option value="skill">Xác minh kỹ năng</option>}
            </select>
          </label>
          {mode === "calendar" && (
            <>
              <label>
                Loại ngày
                <select
                  aria-label="Loại ngày"
                  value={holiday ? "holiday" : "working"}
                  onChange={(event) =>
                    setHoliday(event.target.value === "holiday")
                  }
                >
                  <option value="working">Ngày làm việc</option>
                  <option value="holiday">Ngày nghỉ</option>
                </select>
              </label>
              <label>
                Ngày làm việc
                <input name="date" type="date" required />
              </label>
              <label>
                Ngân sách phút
                <input
                  name="budget"
                  disabled={holiday}
                  type="number"
                  min={0}
                  max={1440}
                  required
                />
              </label>
            </>
          )}
          {mode !== "skill" && !(mode === "calendar" && holiday) ? (
            <>
              <label>
                Bắt đầu
                <input
                  name="start"
                  type={mode === "absence" ? "datetime-local" : "time"}
                  required
                />
              </label>
              <label>
                Kết thúc
                <input
                  name="end"
                  type={mode === "absence" ? "datetime-local" : "time"}
                  required
                />
              </label>
            </>
          ) : mode === "skill" ? (
            <>
              <label>
                Kỹ năng
                <select aria-label="Kỹ năng" name="skill" required>
                  {skills?.items.map((skill) => (
                    <option key={skill.id} value={skill.id}>
                      {skill.name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Xác minh
                <select
                  name="verified"
                  aria-label="Xác minh"
                  value={verify ? "yes" : "no"}
                  onChange={(event) => setVerify(event.target.value === "yes")}
                >
                  <option value="yes">Đã xác minh</option>
                  <option value="no">Thu hồi xác minh</option>
                </select>
              </label>
              <label>
                Nguồn bằng chứng
                <input
                  name="evidence"
                  maxLength={120}
                  required={verify}
                  disabled={!verify}
                />
              </label>
              <label>
                Phiên bản bằng chứng
                <input
                  name="evidenceVersion"
                  type="number"
                  min={1}
                  required={verify}
                  disabled={!verify}
                />
              </label>
              <label>
                Hết hạn xác minh (tùy chọn, GMT+7)
                <input name="expiry" type="datetime-local" disabled={!verify} />
              </label>
            </>
          ) : null}
          <label>
            Lý do
            <input name="reason" required minLength={10} maxLength={10000} />
          </label>
        </fieldset>
        {preview && (
          <div role="region" aria-label="Xem trước cấu hình nhân sự">
            <p>
              Đối chiếu nội dung phía trên trước khi xác nhận. Phiên bản hồ sơ:{" "}
              {profile?.version}.{" "}
              {mode === "calendar"
                ? "Lịch mới thay toàn bộ khung và ngân sách của ngày đã chọn."
                : mode === "absence"
                  ? "Công việc bị ảnh hưởng sẽ được đánh giá riêng; lưu lịch vắng chưa xác nhận việc điều phối."
                  : "Chỉ kỹ năng đã xác minh và còn hạn mới được dùng khi phân công."}
            </p>
            {!unknown && (
              <Button
                type="button"
                disabled={busy}
                onClick={() => {
                  request.current = null;
                  setPreview(false);
                }}
              >
                Quay lại chỉnh sửa
              </Button>
            )}
          </div>
        )}
        <Button type="submit" disabled={!profile || busy}>
          {unknown
            ? "Kiểm tra lại kết quả"
            : preview
              ? "Xác nhận lưu cấu hình"
              : "Lưu cấu hình nhân sự"}
        </Button>
      </form>
      <p role="status">{message}</p>
    </details>
  );
}
