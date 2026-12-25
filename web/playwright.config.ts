import { resolve } from "node:path";

import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "e2e",
  timeout: 600_000,
  workers: 1,
  outputDir: "/tmp/dephus-e2e",
  reporter: "list",
  use: {
    baseURL: process.env.E2E_URL ?? "http://localhost:8080",
    channel: "chrome",
    locale: "pt-BR",
    screenshot: "only-on-failure",
    launchOptions: {
      executablePath: process.env.E2E_CHROME,
      // O microfone toca uma fala gravada, feita com uma voz sintética de licença CC0.
      args: [
        "--use-fake-device-for-media-stream",
        `--use-file-for-fake-audio-capture=${resolve("e2e/fala.wav")}%noloop`,
      ],
    },
  },
});
