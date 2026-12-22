import { defineConfig, devices } from "@playwright/test";

// Tests the production build: run "npm run build" first.
export default defineConfig({
  testDir: "./tests/flows",
  fullyParallel: false,
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:3035",
    trace: "retain-on-failure",
    ...devices["Desktop Chrome"],
    channel: process.platform === "win32" ? "msedge" : undefined,
  },
  webServer: {
    command: "npm run start -- --port 3035",
    url: "http://127.0.0.1:3035/login",
    reuseExistingServer: process.env.PLAYWRIGHT_REUSE_SERVER === "1",
    timeout: 120000,
    env: {
      CONSOLE_PASSWORD: "local-browser-test-password",
      SESSION_SECRET: "local-browser-test-session-secret-32-characters",
      API_TOKEN: "server-only-operator-test-token",
      API_BASE_URL: "http://127.0.0.1:1",
      NEXT_TELEMETRY_DISABLED: "1",
    },
  },
});
