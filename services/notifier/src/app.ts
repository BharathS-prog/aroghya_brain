import cors from "cors";
import express, { type Express, type NextFunction, type Request, type Response } from "express";

import type { AppConfig } from "./config.js";
import { createNotificationRouter } from "./routes/notifications.js";

export function createApp(config: AppConfig): Express {
  const app = express();

  app.disable("x-powered-by");
  app.use(
    cors({
      origin: config.corsOrigins,
      methods: ["GET", "POST", "OPTIONS"],
      allowedHeaders: ["Content-Type", "Authorization"],
    }),
  );
  app.use(express.json({ limit: "1mb" }));

  app.get("/", (_request: Request, response: Response) => {
    response.json({
      service: "Arogya Brain Notifier",
      version: "0.1.0",
      status: "ok",
      health: "/health",
    });
  });

  app.get("/health", (_request: Request, response: Response) => {
    response.json({
      status: "ok",
      service: "notifier",
      version: "0.1.0",
      env: config.appEnv,
      channels: {
        telegram: Boolean(config.telegramBotToken && config.telegramChatId),
        email: Boolean(config.smtpHost && config.smtpUser && config.smtpPass && config.mailFrom && config.alertEmailTo),
      },
      timestamp: new Date().toISOString(),
    });
  });

  app.use("/api/v1", createNotificationRouter(config));

  app.use((_request: Request, response: Response) => {
    response.status(404).json({ detail: "Route not found" });
  });

  app.use((error: unknown, _request: Request, response: Response, _next: NextFunction) => {
    const message = error instanceof Error ? error.message : "Unknown error";
    response.status(500).json({ detail: "Internal server error", error: message });
  });

  return app;
}
