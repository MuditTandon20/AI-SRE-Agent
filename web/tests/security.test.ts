import { describe, expect, it, vi } from "vitest";
import {
  makeSession,
  sameOrigin,
  sessionSubject,
  validSession,
} from "../lib/auth";
import { verifyPassword } from "../lib/accounts";
import { scryptSync } from "node:crypto";
import { allowed } from "../lib/proxy-policy";
import { runLabel, safeSource } from "../lib/schemas";
describe("console access boundary", () => {
  vi.stubEnv("SESSION_SECRET", "test-only-session-secret-at-least-32-chars");
  it("rejects forged, absent and expired sessions", () => {
    const now = Date.now();
    const session = makeSession(now);
    expect(validSession(session, now)).toBe(true);
    expect(validSession(session, now + 9 * 3600_000)).toBe(false);
    expect(validSession(session + "forged", now)).toBe(false);
    expect(validSession(session + ".extra", now)).toBe(false);
    expect(validSession()).toBe(false);
  });
  it("requires a matching origin for mutations", () => {
    expect(
      sameOrigin(
        new Request("http://localhost:3000/api/session", {
          headers: { origin: "https://evil.example" },
        }),
      ),
    ).toBe(false);
    expect(
      sameOrigin(
        new Request("http://localhost:3000/api/session", {
          headers: { origin: "http://localhost:3000" },
        }),
      ),
    ).toBe(true);
    expect(
      sameOrigin(
        new Request("http://localhost:3000/api/session", {
          headers: { host: "127.0.0.1:3000", origin: "http://127.0.0.1:3000" },
        }),
      ),
    ).toBe(true);
  });
  it("binds named identities to signed sessions", () => {
    const session = makeSession(Date.now(), "oncall");
    expect(sessionSubject(session)).toBe("oncall");
    const parts = session.split(".");
    parts[1] = Buffer.from("admin").toString("base64url");
    expect(sessionSubject(parts.join("."))).toBeNull();
  });
  it("validates scrypt password hashes and rejects unknown users", () => {
    const salt = "ab".repeat(16);
    const hash = scryptSync(
      "correct-password",
      Buffer.from(salt, "hex"),
      64,
    ).toString("hex");
    expect(verifyPassword("correct-password", `scrypt$${salt}$${hash}`)).toBe(
      true,
    );
    expect(verifyPassword("wrong-password", `scrypt$${salt}$${hash}`)).toBe(
      false,
    );
    expect(verifyPassword("correct-password")).toBe(false);
  });
  it("denies remediation, webhook roles, traversal and unlisted operations", () => {
    for (const path of [
      "remediation/id/approve",
      "webhooks/alertmanager",
      "../metrics",
      "settings/ai/../../remediation",
      "console/connectors/arbitrary/test",
    ])
      expect(allowed("POST", path)).toBe(false);
    expect(allowed("POST", "console/sample")).toBe(true);
    expect(allowed("GET", "settings/ai")).toBe(true);
    expect(allowed("DELETE", "settings/ai")).toBe(false);
  });
  it("does not turn untrusted evidence links into executable URLs", () => {
    expect(safeSource("javascript:alert(1)")).toBeUndefined();
    expect(safeSource("https://secret:password@example.com")).toBeUndefined();
    expect(safeSource("https://example.com/trace/1")).toBe(
      "https://example.com/trace/1",
    );
  });
  it("keeps lifecycle outcomes distinct", () => {
    const run = {
      id: "1",
      status: "completed",
      mode: "fixture",
      created_at: "2026-10-30",
      outcome: "insufficient_evidence",
    };
    expect(runLabel(run)).toBe("abstained");
    expect(runLabel({ ...run, status: "cancelled" })).toBe("cancelled");
  });
});
