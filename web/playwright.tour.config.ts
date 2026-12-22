import { defineConfig } from "@playwright/test";
import hosted from "./playwright.hosted.config";

// Records the captioned product tour in docs/demo: "npm run record:tour".
// Same setup as the hosted tests, with payments off as on the live site.
const size = { width: 1280, height: 800 };
const servers = [hosted.webServer!].flat().slice(0, 2);
export default defineConfig({
  ...hosted,
  testDir: "./tests/tour",
  outputDir: "../artifacts/tour",
  use: {
    ...hosted.use,
    viewport: size,
    colorScheme: "dark",
    trace: "off",
    video: { mode: "on", size },
  },
  webServer: servers.map((server) => ({
    ...server,
    env: { ...server.env, HOSTED_PAYMENTS: "off" },
  })),
});
