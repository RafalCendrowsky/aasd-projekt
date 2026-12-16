import { defineConfig } from "@playwright/test";
import { fileURLToPath } from "node:url";

const frontend = fileURLToPath(new URL(".", import.meta.url));
const root = fileURLToPath(new URL("..", import.meta.url));

export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  retries: 0,
  use: {
    baseURL: "http://127.0.0.1:15174",
    browserName: "chromium",
    ...(process.env.SKILLPATH_PLAYWRIGHT_CHANNEL
      ? { channel: process.env.SKILLPATH_PLAYWRIGHT_CHANNEL }
      : {}),
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command: "python -m uvicorn tests.gui_e2e_server:app --host 127.0.0.1 --port 18373",
      cwd: root,
      url: "http://127.0.0.1:18373/health",
      reuseExistingServer: false,
      env: { SKILLPATH_DATABASE_PATH: ":memory:", SKILLPATH_LLM_PROVIDER: "fake" },
      timeout: 30000,
    },
    {
      command: "node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 15174 --strictPort",
      cwd: frontend,
      url: "http://127.0.0.1:15174/",
      reuseExistingServer: false,
      env: { SKILLPATH_API_TARGET: "http://127.0.0.1:18373" },
      timeout: 30000,
    },
  ],
});
