import { createApp } from "./app.js";
import { loadConfig } from "./config.js";

const config = loadConfig();
const app = createApp(config);

const server = app.listen(config.port, "0.0.0.0", () => {
  console.log(
    `[notifier] listening on http://0.0.0.0:${config.port} (env=${config.appEnv})`,
  );
});

function shutdown(signal: string): void {
  console.log(`[notifier] received ${signal}, shutting down`);
  server.close(() => {
    process.exit(0);
  });
  setTimeout(() => process.exit(1), 10_000).unref();
}

process.on("SIGTERM", () => shutdown("SIGTERM"));
process.on("SIGINT", () => shutdown("SIGINT"));
