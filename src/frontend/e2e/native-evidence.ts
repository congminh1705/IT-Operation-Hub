import { resolve } from "node:path";

/** A new acceptance run retains fresh captures without replacing earlier INT proof. */
export function nativeEvidenceDir(task: string) {
  return resolve(
    process.env.ITOH_NATIVE_EVIDENCE ?? "../../docs/implementation/evidence",
    task,
  );
}
