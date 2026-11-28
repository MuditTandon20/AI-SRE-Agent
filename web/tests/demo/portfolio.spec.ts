import { expect, test, type Page } from "@playwright/test";
import { writeFile } from "node:fs/promises";

// The deliberate pauses make a readable portfolio recording, not a fast CI test.
async function chapter(
  page: Page,
  title: string,
  explanation: string,
  seconds: number,
) {
  await page.evaluate(
    ({ title, explanation }) => {
      document.getElementById("demo-caption")?.remove();
      const box = document.createElement("aside");
      box.id = "demo-caption";
      box.style.cssText =
        "position:fixed;bottom:16px;left:270px;right:24px;z-index:99999;" +
        "background:#102b32;color:#fff;border:1px solid #64d8c5;border-radius:12px;" +
        "padding:18px 22px;box-shadow:0 8px 32px #0005;pointer-events:none;" +
        "font:17px/1.6 system-ui";
      const heading = document.createElement("strong");
      heading.textContent = title;
      const text = document.createElement("div");
      text.textContent = explanation;
      box.append(heading, text);
      document.body.append(box);
    },
    { title, explanation },
  );
  await page.waitForTimeout(seconds * 1000);
}

test("portfolio walkthrough against the real API, worker and database", async ({
  page,
}) => {
  test.setTimeout(330000);
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/login");
  await page
    .getByLabel("Username (for named accounts)")
    .fill(process.env.SRE_LIVE_USERNAME!);
  await page
    .getByLabel("Console password")
    .fill(process.env.SRE_LIVE_PASSWORD!);
  await page.getByRole("button", { name: "Open workspace" }).click();
  await expect(page).toHaveURL(/overview/);
  await chapter(
    page,
    "1 / 8 - Alert to evidence, in one workspace",
    "AI SRE Agent is a self-hosted incident investigator. This recording uses a synthetic fixture and the deterministic analyst. The browser, API, worker and PostgreSQL are real processes.",
    22,
  );

  await page.getByRole("button", { name: "Run fixture sample" }).click();
  await expect(page).toHaveURL(/investigations\//);
  await expect(
    page.getByText("database pool exhaustion", { exact: true }),
  ).toBeVisible({ timeout: 45000 });
  const runId = new URL(page.url()).pathname.split("/").pop()!;
  const response = await page.request.get(
    `/api/backend/investigations/${runId}/report`,
  );
  expect(response.ok()).toBeTruthy();
  const report = await response.json();
  expect(report.mode).toBe("fixture");
  expect(report.provider).toBe("deterministic");
  await writeFile(
    "../artifacts/portfolio-demo-report.json",
    JSON.stringify(report, null, 2),
  );
  await chapter(
    page,
    "2 / 8 - Durable investigation, inspectable result",
    "The API queued work in PostgreSQL. A separate worker collected evidence and saved this report. Database pool exhaustion is a candidate hypothesis; the incident remains open until an engineer decides its operational state.",
    24,
  );
  await page.screenshot({
    path: "../artifacts/portfolio-demo-report.png",
    fullPage: true,
  });

  await page.getByRole("tab", { name: "Evidence", exact: true }).click();
  await chapter(
    page,
    "3 / 8 - Every claim needs a source",
    "Evidence carries source, query, time and an ID. Synthetic evidence is labeled. Citation validation checks that an ID exists and uses operational evidence; an engineer must still judge whether it supports the causal claim.",
    24,
  );

  await page.getByRole("tab", { name: "Tool timeline", exact: true }).click();
  await chapter(
    page,
    "4 / 8 - Bounded collection and durable checkpoints",
    "Tool activity records duration, status and evidence IDs. Calls are reserved against a persisted budget. Worker leases and fencing stop an expired worker from overwriting a newer attempt. Completed stages can be reused after restart.",
    24,
  );

  await page.getByRole("tab", { name: "Human review", exact: true }).click();
  await page.getByLabel("Need more evidence").check();
  await page
    .getByLabel("Review note")
    .fill(
      "Candidate only: verify pool utilization and acquisition wait time before changing capacity.",
    );
  await page.getByRole("button", { name: "Submit review" }).click();
  await expect(
    page.getByText("Review saved and recorded in the audit log."),
  ).toBeVisible();
  await chapter(
    page,
    "5 / 8 - Human judgment is part of the workflow",
    "This review asks for independent pool measurements. The assessment is retained alongside the report and audit history. This demo does not execute remediation or silently resolve an incident.",
    22,
  );

  await page.getByRole("tab", { name: "Audit", exact: true }).click();
  await chapter(
    page,
    "6 / 8 - Trace what happened",
    "The timeline ties accepted work, tool calls, analysis and review to the investigation. This is application audit history, not a cryptographically tamper-proof ledger. Operational access is controlled separately from model output.",
    22,
  );

  await page.getByRole("link", { name: "Benchmarks", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Model comparisons" }),
  ).toBeVisible();
  await expect(
    page.getByRole("cell", { name: "30", exact: true }),
  ).toBeVisible();
  await chapter(
    page,
    "7 / 8 - Measure before making claims",
    "These 30 synthetic cases test known signatures and abstention. They do not establish real-world diagnostic accuracy. Unknown inference cost stays unknown. The separate local-model run records actual model and telemetry results.",
    24,
  );

  await page.getByRole("link", { name: "Dependencies", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Observed dependencies" }),
  ).toBeVisible();
  await chapter(
    page,
    "8 / 8 - Honest boundaries and next steps",
    "No trace relationships exist in this fixture, so no dependency map is invented. Real traces can populate this view. Next: validate held-out incidents, repeat fault/recovery tests and run deployment acceptance. The local application is working; production readiness remains a separate gate.",
    24,
  );
  expect(errors).toEqual([]);
  const video = page.video();
  await page.context().close();
  await video?.saveAs("../artifacts/portfolio-demo.webm");
});
