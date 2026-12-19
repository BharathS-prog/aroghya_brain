import "dotenv/config";

export interface AppConfig {
  appEnv: string;
  port: number;
  corsOrigins: string[];
  telegramBotToken: string;
  telegramChatId: string;
  smtpHost: string;
  smtpPort: number;
  smtpUser: string;
  smtpPass: string;
  mailFrom: string;
  alertEmailTo: string;
}

function readInt(value: string | undefined, fallback: number): number {
  if (!value) {
    return fallback;
  }
  const parsed = Number.parseInt(value, 10);
  return Number.isFinite(parsed) && parsed > 0 ? parsed : fallback;
}

function readList(value: string | undefined, fallback: string): string[] {
  return (value ?? fallback)
    .split(",")
    .map((item) => item.trim())
    .filter((item) => item.length > 0);
}

export function loadConfig(env: NodeJS.ProcessEnv = process.env): AppConfig {
  return {
    appEnv: env.APP_ENV ?? "development",
    port: readInt(env.PORT, 4000),
    corsOrigins: readList(env.CORS_ORIGINS, "http://localhost:5173"),
    telegramBotToken: env.TELEGRAM_BOT_TOKEN ?? "",
    telegramChatId: env.TELEGRAM_CHAT_ID ?? "",
    smtpHost: env.SMTP_HOST ?? "smtp.gmail.com",
    smtpPort: readInt(env.SMTP_PORT, 587),
    smtpUser: env.SMTP_USER ?? "",
    smtpPass: env.SMTP_PASS ?? "",
    mailFrom: env.MAIL_FROM ?? env.SMTP_USER ?? "",
    alertEmailTo: env.ALERT_EMAIL_TO ?? "",
  };
}
