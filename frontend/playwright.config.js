import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  timeout: 60000,
  use: {
    baseURL: "http://127.0.0.1:5173",
    channel: "msedge",
    headless: true,
    launchOptions: { args: ["--no-proxy-server"] },
    viewport: { width: 1440, height: 960 },
  },
  reporter: "list",
  webServer: [
    {
      command:
        "..\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --app-dir ../backend --host 127.0.0.1 --port 8000 --no-proxy-headers",
      url: "http://127.0.0.1:8000/healthz",
      reuseExistingServer: !process.env.CI,
      timeout: 60000,
      env: {
        PAIS_DATABASE_URL: "sqlite:///./test-results/runtime/pais.db",
        PAIS_STORAGE_DIR: "./test-results/runtime/storage",
        PAIS_WORKSPACE_DIR: "./test-results/runtime/workspace",
        PAIS_ENABLE_SCHEDULER: "false",
      },
    },
    {
      command: "npm run dev",
      url: "http://127.0.0.1:5173",
      reuseExistingServer: !process.env.CI,
      timeout: 30000,
    },
  ],
});
