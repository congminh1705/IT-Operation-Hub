import { useEffect, useState } from "react";
import { useOptionalRealSession } from "@/features/auth/real-session";
import type { AdminPath, AdminOutcome } from "@/lib/api/http-account";
export function useAdminRead<T>(path?: AdminPath) {
  const admin = useOptionalRealSession()!.admin;
  const [result, setResult] = useState<{
    path: AdminPath;
    outcome: AdminOutcome<T>;
  }>();
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (!path) return;
    const controller = new AbortController();
    void admin<T>(path, { signal: controller.signal }).then((result) => {
      if (!controller.signal.aborted) setResult({ path, outcome: result });
    });
    return () => controller.abort();
  }, [admin, path, revision]);
  return {
    state: result && result.path === path ? result.outcome : undefined,
    reload: () => setRevision((previous) => previous + 1),
  };
}
