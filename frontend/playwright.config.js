import { defineConfig } from "@playwright/test";
import { fileURLToPath } from "node:url";
const apiTarget = "http://127.0.0.1:8011";
const runtime = fileURLToPath(new URL("./test-results/runtime/", import.meta.url));
export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  timeout: 60000,
  use: {
    baseURL: "http://127.0.0.1:5174",
    channel: "msedge",
    headless: true,
    launchOptions: { args: ["--no-proxy-server"] },
    viewport: { width: 1440, height: 960 },
  },
  reporter: "list",
  webServer: [
    {
      command:
        "..\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --app-dir ../backend --host 127.0.0.1 --port 8011 --no-proxy-headers",
      url: apiTarget + "/healthz",
      reuseExistingServer: !process.env.CI,
      timeout: 60000,
      env: {
        PAIS_DATABASE_URL: "sqlite:///" + (runtime + "pais.db").replaceAll("\\", "/"),
        PAIS_STORAGE_DIR: runtime + "storage",
        PAIS_WORKSPACE_DIR: runtime + "workspace",
        PAIS_ENABLE_SCHEDULER: "false",
        PAIS_CORS_ORIGINS: JSON.stringify(["http://127.0.0.1:5174"]),
      },
    },
    {
      command: "npm run dev -- --port 5174 --strictPort",
      url: "http://127.0.0.1:5174",
      reuseExistingServer: !process.env.CI,
      timeout: 30000,
      env: { PAIS_API_TARGET: apiTarget },
    },
  ],
});
