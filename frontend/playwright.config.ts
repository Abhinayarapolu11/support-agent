import { defineConfig, devices } from "@playwright/test";

// Hermetic run: a fresh backend (fake LLM, fresh demo data) on :8010 that also
// serves the operator console at /console, and the customer site on :3010 pointed at it.
// Build the console first (cd ../console && npm run build) so /console exists.
const API = "http://localhost:8010";
const WEB = "http://localhost:3010";

export default defineConfig({
  testDir: "./e2e",
  use: { baseURL: WEB },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: "..\\backend\\.venv\\Scripts\\python.exe -m uvicorn app.main:create_app --factory --app-dir ..\\backend --port 8010",
      url: `${API}/api/health`,
      reuseExistingServer: false,
      timeout: 180_000,
      // Real embeddings (cached locally) so policy questions retrieve like production.
      env: { LLM_MODE: "fake", ADMIN_TOKEN: "", DATABASE_URL: "", GROQ_API_KEY: "", EMBEDDER: "fastembed", CORS_ORIGINS: JSON.stringify([WEB]) },
    },
    {
      command: "npm run dev -- -p 3010",
      url: `${WEB}/support`,
      reuseExistingServer: false,
      timeout: 180_000,
      env: { NEXT_PUBLIC_API_URL: API },
    },
  ],
});
