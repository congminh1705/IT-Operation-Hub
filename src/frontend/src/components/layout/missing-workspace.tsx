import { useRouter } from "next/navigation";
import type { WorkspaceIdentity } from "@/lib/workspace-identity";
import { WorkspaceShell } from "./workspace-shell";
import { Feedback } from "../feedback/feedback";

export function MissingWorkspace({
  persona,
  pathname,
}: {
  persona: WorkspaceIdentity;
  pathname: string;
}) {
  const router = useRouter();
  return (
    <WorkspaceShell persona={persona} pathname={pathname}>
      <div className="workspace-heading">
        <h1>Không tìm thấy trang</h1>
      </div>
      <div className="shell-pending workspace-recovery">
        <Feedback
          kind="empty"
          title="Không tìm thấy nội dung"
          description="Nội dung không tồn tại hoặc bạn không có quyền xem."
          action={{
            label: "Về tổng quan",
            onClick: () => router.replace("/dashboard"),
          }}
        />
      </div>
    </WorkspaceShell>
  );
}
