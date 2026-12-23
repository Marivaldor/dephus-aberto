import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  timeout: 240_000,
  workers: 1,
  outputDir: "/tmp/dephus-e2e",
  reporter: "list",
  use: {
    baseURL: process.env.E2E_URL ?? "http://localhost:8080",
    channel: "chrome",
    locale: "pt-BR",
    screenshot: "only-on-failure",
    launchOptions: { executablePath: process.env.E2E_CHROME },
  },
});
