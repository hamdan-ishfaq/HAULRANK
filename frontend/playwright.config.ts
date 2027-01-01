import { defineConfig } from "@playwright/test";

// End to end: the real Django API (PostgreSQL and Redis from DATABASE_URL and
// REDIS_URL) and the built frontend. The run reseeds the demo data.
const API_PORT = process.env.E2E_API_PORT ?? "8000";
const WEB_PORT = process.env.E2E_WEB_PORT ?? "5173";
const PYTHON = process.env.E2E_PYTHON ?? "python";
const api = `http://127.0.0.1:${API_PORT}`;
const web = `http://127.0.0.1:${WEB_PORT}`;

const backendEnv = {
  DJANGO_DEBUG: "1",
  CORS_ALLOWED_ORIGINS: web,
  WEATHER_DEMO: "1",
  OPENROUTER_API_KEY: "",
  GROQ_API_KEY: "",
};
Object.assign(process.env, backendEnv);

export default defineConfig({
  testDir: "e2e",
  timeout: 120_000,
  workers: 1,
  reporter: "list",
  use: {
    baseURL: web,
    trace: "retain-on-failure",
    // Set E2E_CHROME to use an installed Chrome instead of Playwright's own.
    launchOptions: { executablePath: process.env.E2E_CHROME || undefined },
  },
  webServer: [
    {
      command: `${PYTHON} manage.py migrate --noinput && ${PYTHON} manage.py seed_demo --flush && ${PYTHON} manage.py runserver 127.0.0.1:${API_PORT} --noreload`,
      cwd: "../backend",
      url: `${api}/api/health/`,
      timeout: 120_000,
    },
    {
      command: `npx vite build && npx vite preview --host 127.0.0.1 --port ${WEB_PORT} --strictPort`,
      env: { VITE_API_BASE: api },
      url: web,
      timeout: 120_000,
    },
  ],
});
