// Playwright's webServer: build, then serve the production build on :3000.
//
// The port is HELD for the whole build. Before this, `npm run build && npm run
// start` could rewrite .next while another `next start` (one that came up after
// Playwright's readiness probe) was serving it: that server answered HTTP 500,
// landing/auth/status tests failed intermittently, and Playwright still ran the
// suite because the URL it polls was answered by the other server. Holding the
// port makes a second server fail to bind instead of serving a half-built app.
import { spawn, spawnSync } from "node:child_process";
import net from "node:net";

const PORT = 3000;
const shell = process.platform === "win32";

const hold = net.createServer((socket) => socket.destroy()); // never "ready" to the probe
try {
  await new Promise((resolve, reject) => hold.once("error", reject).listen(PORT, resolve));
} catch {
  console.error(
    `Port ${PORT} is already in use. Stop that server, or let it finish starting ` +
      "before the run so Playwright reuses it.",
  );
  process.exit(1);
}

const build = spawnSync("npm", ["run", "build"], { stdio: "inherit", shell });
await new Promise((resolve) => hold.close(resolve));
if (build.status !== 0) process.exit(build.status ?? 1);

const server = spawn("npm", ["run", "start"], { stdio: "inherit", shell });
server.on("exit", (code) => process.exit(code ?? 0));
for (const signal of ["SIGINT", "SIGTERM"]) process.on(signal, () => server.kill(signal));
