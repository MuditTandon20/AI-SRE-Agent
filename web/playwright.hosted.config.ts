import { defineConfig, devices } from "@playwright/test";

// The hosted product end to end: production build, real API and PostgreSQL, stand-in payments.
// Needs TEST_DATABASE_URL and "npm run build" first.
const env = {
  API_TOKEN: "hosted-browser-test-api-token",
  SESSION_SECRET: "hosted-browser-test-session-secret-32-chars",
  API_BASE_URL: "http://127.0.0.1:8019",
  PUBLIC_DEMO: "true",
  HOSTED_WORKSPACES: "true",
  COOKIE_SECURE: "false",
  NEXT_TELEMETRY_DISABLED: "1",
};
export default defineConfig({
  testDir: "./tests/hosted",
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:3036",
    trace: "retain-on-failure",
    ...devices["Desktop Chrome"],
    channel: process.platform === "win32" ? "msedge" : undefined,
  },
  webServer: [
    {
      command: `"${process.env.PYTHON || "python"}" ../tests/hosted_server.py`,
      url: "http://127.0.0.1:8019/health",
      reuseExistingServer: false,
      timeout: 60000,
      env,
    },
    {
      command: "npm run start -- --port 3036",
      url: "http://127.0.0.1:3036/login",
      reuseExistingServer: false,
      timeout: 60000,
      env,
    },
    {
      // Nothing on sale: the site falls back to this when the API offers no paid plan.
      command: "npm run start -- --port 3037",
      url: "http://127.0.0.1:3037/login",
      reuseExistingServer: false,
      timeout: 60000,
      env: { ...env, API_BASE_URL: "http://127.0.0.1:1" },
    },
  ],
});
