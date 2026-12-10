import { defineConfig, devices } from "@playwright/test";
import os from "node:os";
import path from "node:path";

// The smoke test runs the real Server.py on spare ports (so a dev server on
// 5550/5551 can keep running) and serves the built client (npm run build first).
const ports = { tcp: 15550, ws: 15551, web: 18080 };
const python = process.env.PYTHON ?? "python3";
const logDir = path.join(os.tmpdir(), "cards-e2e");

export default defineConfig({
  testDir: "tests/e2e",
  timeout: 60_000,
  retries: 0,
  use: {
    baseURL: `http://127.0.0.1:${ports.web}/`,
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: `mkdir -p ${logDir} && ${python} -u Server.py`,
    cwd: "..",
    url: `http://127.0.0.1:${ports.web}/`,
    reuseExistingServer: false,
    timeout: 20_000,
    env: {
      SDL_VIDEODRIVER: "dummy",
      SERVE_WEB: "1",
      TCP_PORT: String(ports.tcp),
      WS_PORT: String(ports.ws),
      WEB_PORT: String(ports.web),
      BOT_DELAY: "0.1",
      LOG_PATH: path.join(logDir, "server.log"),
      LOG_DIR: logDir,
    },
  },
});

export const WS_OVERRIDE = `?ws=ws://127.0.0.1:${ports.ws}`;
