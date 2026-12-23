import { createHmac } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";

const password = "long enough password";
// Any script the policy blocks, or any crash, fails the test that saw it.
let problems: string[] = [];
test.beforeEach(({ page }) => {
  problems = [];
  page.on("pageerror", (error) => problems.push(error.message));
  page.on("console", (message) => {
    if (/Content Security Policy|hydrat/i.test(message.text()))
      problems.push(message.text());
  });
});
test.afterEach(() => expect(problems).toEqual([]));

async function signUp(page: Page) {
  const username = "user" + Date.now().toString(36);
  await page.goto("/signup");
  await page.getByLabel("Username").fill(username);
  await page.getByLabel(/^Password/).fill(password);
  await page.getByLabel("Workspace name").fill("Payments team");
  await page.getByRole("button", { name: "Create workspace" }).click();
  await expect(page).toHaveURL(/setup/, { timeout: 15000 });
  return username;
}

test("a visitor can read every public page without an account", async ({
  page,
}) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("cause");
  for (const path of ["/pricing", "/terms", "/privacy", "/refunds"]) {
    const reply = await page.goto(path);
    expect(reply?.status(), path).toBe(200);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  }
  await page.goto("/comparison");
  await expect(
    page.getByRole("heading", { name: "LLM analyst vs rules" }),
  ).toBeVisible();
});

test("with payments off, nothing on the site is for sale", async ({ page }) => {
  const site = "http://127.0.0.1:3037";
  for (const path of ["/pricing", "/refunds"]) {
    await page.goto(site + path);
    await expect(page.locator("body")).toContainText("could not be found");
    await expect(page.locator("body")).not.toContainText(/₹|Razorpay/);
  }
  for (const path of ["/", "/terms", "/privacy"]) {
    expect((await page.goto(site + path))?.status(), path).toBe(200);
    await expect(page.locator("body")).not.toContainText(/₹|Razorpay|Pricing/);
  }
});

test("an inline script without the nonce does not run", async ({ page }) => {
  await page.goto("/");
  const ran = await page.evaluate(() => {
    const div = document.createElement("div");
    div.innerHTML = `<img src="data:," onerror="window.pwned = 1">`;
    document.body.append(div);
    return new Promise((done) =>
      setTimeout(() => done("pwned" in window), 300),
    );
  });
  expect(ran).toBe(false);
  expect(problems.join()).toContain("Content Security Policy");
  problems = [];
});

test("the chosen theme survives a reload with no flash", async ({ page }) => {
  await page.goto("/");
  await page.getByRole("button", { name: "Colour theme" }).click();
  // The choice shows once the colour transition starts, a frame after the click.
  await page.getByRole("radio", { name: "Ember" }).click();
  await expect(page.getByRole("radio", { name: "Ember" })).toBeChecked();
  await expect(page.locator("html")).toHaveAttribute("data-theme", "ember");
  await page.keyboard.press("Escape");
  await expect(page.getByRole("radio", { name: "Ember" })).toHaveCount(0);
  // The server itself sends the theme, before any script runs.
  const html = await (await page.request.get("/pricing")).text();
  expect(html).toContain('data-theme="ember"');
});

test("sign up, investigate, upgrade, change password and leave", async ({
  page,
  browser,
  request,
}) => {
  test.setTimeout(90000);
  const username = await signUp(page);

  await page.getByRole("button", { name: "Send a test alert" }).click();
  await expect(page).toHaveURL(/investigations\//);
  await expect(
    page.getByRole("heading", { name: "database pool exhaustion" }),
  ).toBeVisible({ timeout: 20000 });
  // Without a reload: events recorded just before the run finished are shown too.
  await page.getByRole("tab", { name: "Tool timeline" }).click();
  await expect(page.getByText("tool.success").first()).toBeVisible();
  await page.getByRole("tab", { name: "Overview", exact: true }).click();
  await page.getByRole("button", { name: "Approve this fix" }).click();
  await expect(page.getByText(`Approved by ${username}`)).toBeVisible();
  await page.goto("/overview");
  await expect(page.getByText("approved", { exact: true })).toBeVisible();

  await page.goto("/account");
  await expect(
    page.getByText("Investigations this month: 1 of 30"),
  ).toBeVisible();
  await page.route("https://rzp.io/**", (route) =>
    route.fulfill({ body: "Razorpay's payment page" }),
  );
  await page.getByRole("button", { name: "Choose Pro" }).click();
  await expect(page.getByText("Razorpay's payment page")).toBeVisible();
  const subscription = "sub_" + new URL(page.url()).pathname.split("/").pop();

  await page.goto("/account");
  await expect(
    page.getByText("Investigations this month: 1 of 30"),
  ).toBeVisible();
  const now = Math.floor(Date.now() / 1000);
  const body = JSON.stringify({
    event: "subscription.charged",
    created_at: now,
    payload: {
      subscription: {
        entity: {
          id: subscription,
          status: "active",
          current_end: now + 30 * 86400,
        },
      },
    },
  });
  const paid = await request.post("http://127.0.0.1:8019/webhooks/razorpay", {
    data: body,
    headers: {
      "Content-Type": "application/json",
      "X-Razorpay-Signature": createHmac("sha256", "webhook-test-secret")
        .update(body)
        .digest("hex"),
    },
  });
  expect(await paid.json()).toEqual({ status: "recorded" });
  await page.reload();
  await expect(
    page.getByText("Investigations this month: 1 of 300"),
  ).toBeVisible();
  page.on("dialog", (dialog) => void dialog.accept());
  await page.getByRole("button", { name: "Cancel plan" }).click();
  await expect(page.getByText("This plan will not renew.")).toBeVisible();

  // A second browser is signed out when the password changes; this one is not.
  const other = await (await browser.newContext()).newPage();
  await other.goto("/login");
  await other.getByLabel("Username").fill(username);
  await other.getByLabel("Password").fill(password);
  await other.getByRole("button", { name: "Open workspace" }).click();
  await expect(other).toHaveURL(/overview/);
  await page.getByLabel("Current password").fill(password);
  await page.getByLabel(/^New password/).fill("a different password");
  await page.getByRole("button", { name: "Change password" }).click();
  await expect(page.getByText("Other browsers are signed out")).toBeVisible();
  await other.goto("/account");
  await expect(other.getByText("Your session ended")).toBeVisible();
  await other.context().close();

  await page.getByLabel("Your password").fill("a different password");
  await page.getByRole("button", { name: "Delete workspace" }).click();
  await expect(page).toHaveURL("http://127.0.0.1:3036/");
  await expect(page.getByRole("link", { name: "Sign in" })).toBeVisible();
  const back = await request.post("/api/session", {
    data: { username, password: "a different password" },
    headers: { origin: "http://127.0.0.1:3036" },
  });
  expect(back.status()).toBe(401);
});

test("the console works on a phone and without motion", async ({ browser }) => {
  const context = await browser.newContext({
    viewport: { width: 375, height: 812 },
    reducedMotion: "reduce",
    // Its own visitor, so the tests above do not use up this one's request limit.
    extraHTTPHeaders: { "x-forwarded-for": "203.0.113.20" },
  });
  const page = await context.newPage();
  for (const path of ["/", "/pricing", "/comparison", "/login"]) {
    await page.goto(path);
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    const overflow = await page.evaluate(
      () => document.documentElement.scrollWidth - innerWidth,
    );
    expect(overflow, path).toBeLessThanOrEqual(0);
  }
  await signUp(page);
  await page.goto("/account");
  await expect(page.getByRole("heading", { name: "Your plan" })).toBeVisible();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth - innerWidth,
    ),
  ).toBeLessThanOrEqual(0);
  await context.close();
});
