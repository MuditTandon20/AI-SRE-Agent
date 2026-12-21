import { describe, expect, it, vi } from "vitest";
import {
  makeSession,
  memberSubject,
  sameOrigin,
  sessionMember,
  sessionSubject,
  validSession,
} from "../lib/auth";
import { verifyPassword } from "../lib/accounts";
import { scryptSync } from "node:crypto";
import { allowed, allowedMember, allowedPublic } from "../lib/proxy-policy";
import { admit, clientKey, overall, perClient } from "../lib/rate-limit";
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
  it("limits the public demo to a short list of reads", () => {
    const run = "11111111-1111-4111-8111-111111111111";
    for (const path of [
      "console/comparison",
      "incidents/7/investigations",
      `investigations/${run}/report`,
    ]) {
      expect(allowedPublic("GET", path)).toBe(true);
      for (const method of ["POST", "PUT", "PATCH", "DELETE"])
        expect(allowedPublic(method, path)).toBe(false);
    }
    for (const path of [
      "settings/ai",
      "metrics",
      "auth/me",
      "console/connectors",
      "notifications",
      "history",
      `investigations/${run}/reviews`,
      "console/status/../../settings/ai",
    ])
      expect(allowedPublic("GET", path)).toBe(false);
  });
  it("rate limits each client and the whole demo, then resets", () => {
    const now = Date.now() + 3600_000;
    for (let i = 0; i < perClient; i++) expect(admit("a", now)).toBe(true);
    expect(admit("a", now)).toBe(false);
    expect(admit("b", now)).toBe(true);
    for (let i = 0; i < overall; i++) admit(`c${i}`, now);
    expect(admit("new", now)).toBe(false);
    expect(admit("a", now + 60_000)).toBe(true);
    // A visitor-supplied prefix must not change the bucket.
    expect(
      clientKey(new Headers({ "x-forwarded-for": "1.1.1.1, 203.0.113.9" })),
    ).toBe("203.0.113.9");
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
describe("hosted workspace members", () => {
  vi.stubEnv("SESSION_SECRET", "test-only-session-secret-at-least-32-chars");
  it("reads a member only from a signed member session", () => {
    const member = { workspace: 7, username: "asha" };
    expect(
      sessionMember(makeSession(Date.now(), memberSubject(member))),
    ).toEqual(member);
    expect(sessionMember(makeSession(Date.now(), "legacy"))).toBeNull();
    expect(sessionMember(makeSession(Date.now(), "m:7:Bad Name"))).toBeNull();
    const forged = makeSession(Date.now(), memberSubject(member)).replace(
      /.$/,
      (c) => (c === "0" ? "1" : "0"),
    );
    expect(sessionMember(forged)).toBeNull();
  });
  it("lets members use their workspace but no operator controls", () => {
    const run = "123e4567-e89b-12d3-a456-426614174000";
    for (const [method, path] of [
      ["GET", "workspace"],
      ["GET", "console/overview"],
      ["GET", `investigations/${run}/report`],
      ["POST", "workspace/test-alert"],
      ["POST", "workspace/incidents/4/investigate"],
      ["POST", `investigations/${run}/cancel`],
      ["PUT", "workspace/groq-key"],
      ["DELETE", "workspace/groq-key"],
      ["PATCH", "incidents/4/status"],
    ])
      expect(allowedMember(method, path), path).toBe(true);
    for (const [method, path] of [
      ["PUT", "settings/ai"],
      ["POST", "incidents/4/investigations"],
      ["POST", "console/sample"],
      ["GET", "notifications"],
      ["GET", "history"],
      ["POST", "v1/incidents"],
      ["DELETE", "workspace"],
    ])
      expect(allowedMember(method, path), path).toBe(false);
  });
});
