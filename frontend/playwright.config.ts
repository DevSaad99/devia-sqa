import { defineConfig, devices } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  reporter: "list",
  use: {
    ...devices["Desktop Chrome"],
    baseURL: "http://127.0.0.1:3100",
    screenshot: "only-on-failure",
    video: "retain-on-failure",
    ...(process.env.DEVIA_CHROME_PATH
      ? { launchOptions: { executablePath: process.env.DEVIA_CHROME_PATH } }
      : {}),
    trace: "retain-on-failure",
  },
  webServer: [
    {
      command: "uv run uvicorn app.main:app --host 127.0.0.1 --port 8100",
      cwd: "../backend",
      url: "http://127.0.0.1:8100/api/v1/health",
      reuseExistingServer: false,
      timeout: 30_000,
      env: {
        DATABASE_URL: "sqlite+aiosqlite:///../data/devia-e2e.db",
        LANGGRAPH_CHECKPOINT_DB: "../data/devia-e2e-checkpoints.db",
        LANGGRAPH_STRICT_MSGPACK: "true",
      },
    },
    {
      command: "npm start -- --port 3100",
      url: "http://127.0.0.1:3100/api/health",
      reuseExistingServer: false,
      timeout: 30_000,
      env: { BACKEND_API_BASE_URL: "http://127.0.0.1:8100" },
    },
  ],
});
