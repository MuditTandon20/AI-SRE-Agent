import { expect, test } from "@playwright/test";

test("named login, real worker report, review and benchmark views", async ({
  page,
}) => {
  test.setTimeout(90000);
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
  await page.getByRole("button", { name: "Run fixture sample" }).click();
  await expect(page).toHaveURL(/investigations\//);
  await expect(
    page.getByText("database pool exhaustion", { exact: true }),
  ).toBeVisible({ timeout: 45000 });
  await page.getByRole("tab", { name: "Human review" }).click();
  await page.getByLabel("Need more evidence").check();
  await page
    .getByLabel("Review note")
    .fill("Local acceptance: request independent pool measurements.");
  await page.getByRole("button", { name: "Submit review" }).click();
  await expect(
    page.getByText("Review saved and recorded in the audit log."),
  ).toBeVisible();
  await page.getByRole("link", { name: "Benchmarks", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Model comparisons" }),
  ).toBeVisible();
  await expect(
    page.getByRole("cell", { name: "30", exact: true }),
  ).toBeVisible();
  await page.getByRole("link", { name: "Dependencies", exact: true }).click();
  await expect(
    page.getByRole("heading", { name: "Observed dependencies" }),
  ).toBeVisible();
  await expect(
    page.getByText(/No cross-service parent\/child spans/),
  ).toBeVisible();
  await page.screenshot({
    path: "../artifacts/free-stack-browser.png",
    fullPage: true,
  });
  expect(errors).toEqual([]);
});
