import { afterEach, expect, it, vi } from "vitest";
import { authMode } from "./auth-mode";
afterEach(() => vi.unstubAllEnvs());
it("does not silently serve synthetic data when the mode is unconfigured", () => {
  vi.stubEnv("ITOH_AUTH_MODE", undefined);
  expect(authMode()).toBe("real");
  vi.stubEnv("ITOH_AUTH_MODE", "demo");
  expect(authMode()).toBe("demo");
  vi.stubEnv("ITOH_AUTH_MODE", "invalid");
  expect(() => authMode()).toThrow("ITOH_AUTH_MODE must be demo or real");
});
