import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir:
    process.env.SRE_RECORD_DEMO === "1" ? "./tests/demo" : "./tests/live",
  workers: 1,
  fullyParallel: false,
  expect: { timeout: 20000 },
  use: {
    baseURL: process.env.SRE_LIVE_BASE_URL,
    trace: "off",
    video:
      process.env.SRE_RECORD_DEMO === "1"
        ? { mode: "on", size: { width: 1440, height: 900 } }
        : "off",
    ...devices["Desktop Chrome"],
    viewport: { width: 1440, height: 900 },
    channel: process.platform === "win32" ? "msedge" : undefined,
  },
});
