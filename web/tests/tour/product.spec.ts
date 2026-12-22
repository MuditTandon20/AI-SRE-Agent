import { expect, test, type Page } from "@playwright/test";

// The pauses give a viewer time to read; this records a video and is not part of CI.
async function caption(page: Page, title: string, text: string, seconds = 6) {
  await page.evaluate(
    ([title, text]) => {
      document.getElementById("tour-caption")?.remove();
      const box = document.createElement("aside");
      box.id = "tour-caption";
      box.style.cssText =
        "position:fixed;bottom:20px;left:50%;transform:translateX(-50%);width:760px;" +
        "z-index:99999;background:#0b1220f2;color:#fff;border:1px solid #5b9dff;" +
        "border-radius:12px;padding:14px 20px;box-shadow:0 8px 32px #0008;" +
        "pointer-events:none;font:16px/1.5 system-ui";
      const heading = document.createElement("strong");
      heading.textContent = title;
      const body = document.createElement("div");
      body.textContent = text;
      box.append(heading, body);
      document.body.append(box);
    },
    [title, text],
  );
  await page.waitForTimeout(seconds * 1000);
}
const clear = (page: Page) =>
  page.evaluate(() => document.getElementById("tour-caption")?.remove());
const scroll = (page: Page, top: number) =>
  page.evaluate((top) => window.scrollTo({ top, behavior: "smooth" }), top);

test("product tour", async ({ page }) => {
  test.setTimeout(300000);
  // Load each page once, so that the recording does not show a cold start.
  for (const path of ["/signup", "/terms", "/"]) await page.request.get(path);
  await page.goto("/");
  await page.waitForTimeout(4000);
  await page.screenshot({ path: "../artifacts/tour-home.png" });
  await caption(
    page,
    "AI SRE Agent",
    "Send an alert with its logs and metrics. Get a short report of likely causes, with the evidence for each.",
  );
  await clear(page);
  await scroll(page, 620);
  await page.waitForTimeout(3500);
  await scroll(page, 0);

  await page.getByRole("button", { name: "Colour theme" }).click();
  for (const name of ["Aurora", "Ember", "Daylight", "Midnight"]) {
    await page.getByRole("radio", { name }).click();
    await page.waitForTimeout(1300);
  }
  await page.keyboard.press("Escape");

  await page.goto("/signup");
  await caption(
    page,
    "A private workspace",
    "PostgreSQL row-level security keeps each team's data apart, even if the code has a bug.",
    1,
  );
  await page.getByLabel("Username").pressSequentially("asha", { delay: 70 });
  await page.getByLabel(/^Password/).fill("long enough password");
  await page
    .getByLabel("Workspace name")
    .pressSequentially("Payments team", { delay: 60 });
  await page.waitForTimeout(3000);
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page).toHaveURL(/setup/, { timeout: 15000 });
  const send = page.getByRole("button", { name: "Send a test alert" });
  await expect(page.getByRole("button", { name: "Create key" })).toBeVisible();
  await caption(
    page,
    "Connect Alertmanager, or send one HTTP call",
    "This tour sends the built-in sample alert: a checkout service returning 503s.",
  );
  await clear(page);
  await send.click();
  await page.mouse.move(640, 5);
  await expect(page).toHaveURL(/investigations\//);
  await expect(
    page.getByRole("heading", { name: "database pool exhaustion" }),
  ).toBeVisible({ timeout: 20000 });
  await page.waitForTimeout(1500);
  await page.setViewportSize({ width: 1280, height: 1000 });
  await page.waitForTimeout(500);
  await page.screenshot({ path: "../artifacts/tour-report.png" });
  await page.setViewportSize({ width: 1280, height: 800 });
  await caption(
    page,
    "The report",
    "A queued job analysed the evidence. This sample uses the rules baseline, not a language model; with your own Groq key, a model does this step.",
    8,
  );
  await scroll(page, 480);
  await caption(
    page,
    "A likely cause, not a verdict",
    "It shows its confidence, what supports it, and what is still missing.",
    7,
  );
  await scroll(page, 0);
  await page.getByRole("tab", { name: "Evidence", exact: true }).click();
  await scroll(page, 420);
  await caption(
    page,
    "Every claim cites its source",
    "References to evidence that does not exist are rejected. Common secrets are masked before storage.",
    7,
  );
  await scroll(page, 0);
  await page.getByRole("tab", { name: "Tool timeline", exact: true }).click();
  await expect(page.getByText("tool.success").first()).toBeVisible();
  await scroll(page, 420);
  await caption(
    page,
    "Bounded work",
    "Each run has a stored budget. Leases stop a crashed worker from overwriting a newer result.",
    7,
  );
  await page.goto("/overview");
  await expect(page.getByText("Checkout API returning 503s")).toBeVisible();
  await caption(
    page,
    "One place for every incident",
    "Open incidents, running investigations and finished reports.",
    5,
  );
  await page.goto("/account");
  await expect(page.getByText("Investigations this month")).toBeVisible();
  await caption(
    page,
    "Free to use",
    "Usage limits, password change and full deletion are on one page.",
    5,
  );
  await caption(
    page,
    "Tested, with honest limits",
    "On 215 public benchmark faults the rules baseline named no cause, and the model is not yet measured. See docs/testing.md.",
    7,
  );
  const video = page.video();
  await page.context().close();
  await video?.saveAs("../artifacts/product-tour.webm");
});
