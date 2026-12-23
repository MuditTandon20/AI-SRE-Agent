import { expect, test } from "@playwright/test";
const runId = "11111111-1111-4111-8111-111111111111";
const now = "2026-10-30T10:00:00Z";
const evidence = {
  id: "evidence-1",
  source: "fixture:logs",
  kind: "logs",
  observed_at: now,
  retrieved_at: now,
  query: "synthetic replay",
  resource: "demo-service",
  content: "PoolAcquisitionTimeout <script>alert('unsafe')</script>",
  source_url: null,
  truncated: true,
  synthetic: true,
};
const report = {
  investigation_id: runId,
  incident_id: 1,
  mode: "fixture",
  service: "demo-service",
  environment: "local",
  generated_at: now,
  provider: "deterministic",
  model: null,
  analysis: {
    summary: "Database pool candidate requires independent verification.",
    outcome: "hypotheses",
    hypotheses: [
      {
        cause: "Database pool exhaustion",
        reasoning: "Fixture contains a matching signature.",
        confidence: "medium",
        supporting_evidence: ["evidence-1"],
        contradicting_evidence: [],
      },
    ],
    missing_evidence: ["Independent pool measurements"],
    recommendations: ["Inspect database pool metrics"],
  },
  evidence: [evidence],
  limitations: ["Telemetry unavailable for one optional source"],
  usage: { tool_calls: 2 },
  timeline: [],
};
async function login(page: import("@playwright/test").Page) {
  await page.goto("/login");
  await page.getByLabel("Console password").fill("local-browser-test-password");
  await page.getByRole("button", { name: "Open workspace" }).click();
  await expect(page).toHaveURL(/overview/, { timeout: 20000 });
}
test("session, CSRF and proxy allowlist protect backend credentials", async ({
  request,
}) => {
  expect((await request.get("/api/backend/console/status")).status()).toBe(401);
  expect(
    (
      await request.post("/api/session", {
        data: { password: "local-browser-test-password" },
        headers: { origin: "https://evil.example" },
      })
    ).status(),
  ).toBe(403);
  const login = await request.post("/api/session", {
    data: { password: "local-browser-test-password" },
    headers: { origin: "http://127.0.0.1:3035" },
  });
  expect(login.status()).toBe(200);
  expect(login.headers()["set-cookie"]).toContain("HttpOnly");
  expect(await login.text()).not.toContain("server-only");
  expect(
    (
      await request.post("/api/backend/remediation/anything/approve", {
        data: {},
        headers: { origin: "http://127.0.0.1:3035" },
      })
    ).status(),
  ).toBe(403);
  expect(
    (
      await request.put("/api/backend/settings/ai", {
        data: { provider: "deterministic" },
        headers: { origin: "https://evil.example" },
      })
    ).status(),
  ).toBe(403);
  const down = await request.get("/api/backend/console/status");
  expect(down.status()).toBe(503);
  expect(await down.text()).not.toContain("server-only-operator-test-token");
});
test("run states, abstention and unresolved citations stay explicit", async ({
  page,
}) => {
  let state = "queued";
  let outcome = "hypotheses";
  await page.route("**/api/backend/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    let body: unknown = { items: [] };
    if (path.endsWith("/console/status"))
      body = {
        api: "healthy",
        database: "healthy",
        worker: "healthy",
        mode: "fixture",
        ai: { provider: "deterministic", health: "healthy" },
      };
    if (path.endsWith("/console/overview"))
      body = {
        counts: {
          open_incidents: 0,
          active_runs: 0,
          failed_runs: 0,
          reports: 0,
        },
        recent_runs: [],
      };
    if (path.endsWith("/console/onboarding")) body = { completed: [] };
    if (path.endsWith("/report"))
      body = {
        ...report,
        analysis: {
          ...report.analysis,
          outcome,
          hypotheses:
            outcome === "insufficient_evidence"
              ? []
              : [
                  {
                    ...report.analysis.hypotheses[0],
                    supporting_evidence: ["missing-record"],
                  },
                ],
        },
      };
    else if (path.endsWith(`/investigations/${runId}`))
      body = { id: runId, status: state, mode: "fixture", created_at: now };
    await route.fulfill({ json: body });
  });
  await login(page);
  for (const value of ["queued", "running", "failed", "cancelled"]) {
    state = value;
    await page.goto(`/investigations/${runId}`);
    await expect(page.getByText(value, { exact: true })).toBeVisible();
    if (["queued", "running"].includes(value))
      await expect(
        page.getByRole("button", { name: "Cancel investigation" }),
      ).toBeVisible();
    else
      await expect(
        page.getByRole("button", { name: "Cancel investigation" }),
      ).toHaveCount(0);
  }
  state = "completed";
  outcome = "insufficient_evidence";
  await page.goto(`/investigations/${runId}`);
  await expect(page.getByText("abstained", { exact: true })).toBeVisible();
  await expect(
    page.getByText("Insufficient evidence", { exact: true }),
  ).toBeVisible();
  outcome = "hypotheses";
  await page.goto(`/investigations/${runId}`);
  await expect(
    page.getByText("Invalid citation: missing-record", { exact: true }),
  ).toBeVisible();
});

test("a person approves or rejects a fix, and a missed decision is shown first", async ({
  page,
}) => {
  const fix = {
    id: "pool-stop-holder",
    title: "Stop the work that is holding connections",
    kind: "mitigate",
    action: "End the export job.",
    why: "It frees connections in minutes.",
    risk: "low",
    risk_note: "Its open transaction rolls back.",
    rollback: "Start the job again.",
    verify: "Connections fall below the limit.",
    evidence: ["evidence-1"],
  };
  const raise = {
    ...fix,
    id: "pool-raise-limit",
    title: "Raise the pool size",
  };
  const decisions: Record<string, unknown>[] = [];
  const sent: Record<string, unknown>[] = [];
  const record = (actor: string, body: Record<string, unknown>) =>
    decisions.unshift({
      note: "",
      option_id: null,
      ...body,
      id: decisions.length + 1,
      created_at: now,
      actor,
      title: body.option_id ? raise.title : null,
    });
  await page.route("**/api/backend/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path.endsWith("/decision")) {
      const body = route.request().postDataJSON();
      sent.push(body);
      if (body.replaces !== (decisions[0]?.id ?? null))
        return route.fulfill({
          status: 409,
          json: {
            detail: "Someone else has decided since you opened this report",
          },
        });
      record("asha", body);
      return route.fulfill({ status: 201, json: decisions[0] });
    }
    let body: unknown = { items: [], completed: [] };
    if (path.endsWith("/console/status"))
      body = {
        api: "healthy",
        database: "healthy",
        worker: "healthy",
        mode: "fixture",
        ai: { provider: "deterministic", health: "healthy" },
      };
    else if (path.endsWith("/console/overview"))
      body = {
        counts: {
          open_incidents: 1,
          active_runs: 0,
          failed_runs: 0,
          reports: 1,
          awaiting_decision: 1,
        },
        recent_runs: [],
      };
    else if (path.endsWith("/decisions")) body = { items: decisions };
    else if (path.endsWith("/report"))
      body = { ...report, fixes: [fix, raise], fix_note: "Safest first." };
    else if (path.endsWith(`/investigations/${runId}`))
      body = {
        id: runId,
        status: "completed",
        mode: "fixture",
        created_at: now,
      };
    await route.fulfill({ json: body });
  });
  await login(page);
  await expect(
    page.getByRole("heading", { name: "1 fix needs your decision" }),
  ).toBeVisible();
  await page.goto(`/investigations/${runId}`);
  await expect(page.getByText("Waiting for you")).toBeVisible();
  // The first option is chosen, and only its details can be reached.
  await expect(page.getByRole("radio", { name: fix.title })).toBeChecked();
  const reachable = (option: string) =>
    page.locator(`${option} .citation`).evaluate((button: HTMLElement) => {
      button.focus();
      return document.activeElement === button;
    });
  expect(await reachable(".fix.on")).toBe(true);
  expect(await reachable(".fix:not(.on)")).toBe(false);

  await page.getByRole("button", { name: "Reject all" }).click();
  await expect(page.getByText(/Say why you reject them/)).toBeVisible();
  await expect(page.getByLabel(/^Note/)).toBeFocused();
  expect(sent).toEqual([]);

  // Someone else decides while this report is open.
  record("ravi", { decision: "rejected", note: "Wrong service" });
  await page.getByRole("radio", { name: raise.title }).check();
  await page.getByRole("button", { name: "Approve this fix" }).click();
  await expect(
    page.getByRole("heading", { name: "All fixes rejected" }),
  ).toBeVisible();
  await expect(page.getByText("Rejected by ravi")).toBeVisible();
  await expect(page.getByText(/Your choice was not saved/)).toBeVisible();

  await page.getByRole("button", { name: "Change decision" }).click();
  await page.getByRole("button", { name: "Approve this fix" }).click();
  await expect(
    page.getByRole("heading", { name: "Approved: Raise the pool size" }),
  ).toBeVisible();
  await expect(page.getByText(/Nothing has been run/)).toBeVisible();
  await expect(page.getByText("Approved by asha")).toBeVisible();
  expect(sent.map((x) => [x.decision, x.option_id, x.replaces])).toEqual([
    ["approved", raise.id, null],
    ["approved", raise.id, 1],
  ]);
});

test("AI setup offers local inference and blocks failed activation", async ({
  page,
}) => {
  await page.route("**/api/backend/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    let body: unknown = { items: [] };
    if (path.endsWith("/console/status"))
      body = {
        api: "healthy",
        database: "healthy",
        worker: "healthy",
        mode: "fixture",
        ai: { provider: "deterministic", health: "healthy" },
      };
    if (path.endsWith("/console/overview"))
      body = {
        counts: {
          open_incidents: 0,
          active_runs: 0,
          failed_runs: 0,
          reports: 0,
        },
        recent_runs: [],
      };
    if (path.endsWith("/console/onboarding")) body = { completed: [] };
    if (path.endsWith("/settings/ai"))
      body = {
        provider: "deterministic",
        model: "sample-model",
        health: "healthy",
        runtime: "built-in",
        credential_configured: false,
        decision_provider: "disabled",
        unavailable: [],
      };
    if (path.endsWith("/diagnostics"))
      body = {
        valid: false,
        provider: "openai",
        model: "sample-model",
        checked_at: now,
        latency_ms: 10,
        checks: [
          {
            name: "Provider/schema/sample validation",
            status: "failed",
            detail: "Configure the deployment credential.",
          },
        ],
      };
    await route.fulfill({ json: body });
  });
  await login(page);
  await page.goto("/settings/ai");
  await page.getByRole("radio", { name: /Ollama \(local/ }).check();
  await expect(page.getByLabel("Model identifier")).toHaveValue("qwen2.5:0.5b");
  await expect(
    page.getByRole("button", { name: "Run diagnostics" }),
  ).toBeEnabled();
  await expect(page.getByRole("radio", { name: /vLLM/ })).toBeVisible();
  await page.getByRole("radio", { name: /OpenAI adapter/ }).check();
  await expect(
    page.getByRole("button", { name: "Run diagnostics" }),
  ).toBeDisabled();
  await page
    .getByRole("checkbox", { name: /I confirm synthetic diagnostics/ })
    .check();
  await page.getByRole("button", { name: "Run diagnostics" }).click();
  await expect(
    page.getByText("Configure the deployment credential.", { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByRole("button", { name: "Activate configuration" }),
  ).toBeDisabled();
});
test("report citations, uncertainty, tools and human review", async ({
  page,
}) => {
  const pageErrors: string[] = [];
  page.on("pageerror", (error) => pageErrors.push(error.message));
  await page.route("**/api/backend/**", async (route) => {
    const url = new URL(route.request().url());
    let body: unknown = { items: [] };
    if (url.pathname.endsWith("/console/onboarding")) body = { completed: [] };
    if (url.pathname.endsWith("/console/overview"))
      body = {
        counts: {
          open_incidents: 0,
          active_runs: 0,
          failed_runs: 0,
          reports: 0,
        },
        recent_runs: [],
      };
    if (url.pathname.endsWith("/console/status"))
      body = {
        api: "healthy",
        database: "healthy",
        worker: "healthy",
        worker_last_seen: now,
        mode: "fixture",
        ai: { provider: "deterministic", health: "healthy" },
      };
    else if (url.pathname.endsWith(`/investigations/${runId}`))
      body = {
        id: runId,
        status: "completed",
        mode: "fixture",
        created_at: now,
        finished_at: now,
        budget: { tool_calls: 2 },
      };
    else if (url.pathname.endsWith("/report")) body = report;
    else if (url.pathname.endsWith("/console/audit"))
      body = {
        items: [
          {
            id: 1,
            kind: "tool.failed",
            created_at: now,
            investigation_id: runId,
            details: {
              tool: "tempo",
              status: "failed",
              duration_ms: 123,
              error_class: "ConnectorError",
            },
          },
        ],
      };
    else if (url.pathname.endsWith("/review")) {
      expect(route.request().postDataJSON()).toEqual({
        disposition: "needs_evidence",
        note: "Need independent metrics",
      });
      body = { id: "review-1" };
    }
    await route.fulfill({ json: body });
  });
  await login(page);
  await page.goto(`/investigations/${runId}`);
  await expect(page.getByText("Independent pool measurements")).toBeVisible();
  await expect(page.getByText("partial", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /Open evidence evidence-1/ }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(
    page.getByRole("dialog").getByText(evidence.content, { exact: true }),
  ).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await page.getByRole("tab", { name: "Tool timeline" }).click();
  await page.getByText("tool.failed", { exact: true }).click();
  await expect(page.getByText(/"duration_ms": 123/)).toBeVisible();
  await page.getByRole("tab", { name: "Human review" }).click();
  await page.getByLabel("Need more evidence").check();
  await page.getByLabel("Review note").fill("Need independent metrics");
  await page.getByRole("button", { name: "Submit review" }).click();
  await expect(
    page.getByText("Review saved and recorded in the audit log."),
  ).toBeVisible();
  await page.getByRole("tab", { name: "Overview", exact: true }).click();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({
    path: "../artifacts/console-report-desktop.png",
    fullPage: true,
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("button", { name: "Toggle navigation" }).click();
  await expect(page.getByRole("navigation")).toBeVisible();
  await page.getByRole("link", { name: "Incidents", exact: true }).click();
  await expect(page).toHaveURL(/incidents/);
  await page.screenshot({
    path: "../artifacts/console-mobile.png",
    fullPage: true,
  });
  expect(pageErrors).toEqual([]);
});
