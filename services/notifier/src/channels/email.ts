import nodemailer from "nodemailer";

import type { AppConfig } from "../config.js";
import { ChannelDeliveryError, ChannelNotConfiguredError } from "../errors.js";

export interface EmailMessage {
  to?: string;
  subject: string;
  text: string;
}

export interface EmailDelivery {
  messageId: string;
  accepted: string[];
}

export async function sendEmail(config: AppConfig, message: EmailMessage): Promise<EmailDelivery> {
  const to = message.to ?? config.alertEmailTo;
  const missing: string[] = [];
  if (!config.smtpHost) {
    missing.push("SMTP_HOST");
  }
  if (!config.smtpUser) {
    missing.push("SMTP_USER");
  }
  if (!config.smtpPass) {
    missing.push("SMTP_PASS");
  }
  if (!config.mailFrom) {
    missing.push("MAIL_FROM");
  }
  if (!to) {
    missing.push("ALERT_EMAIL_TO");
  }
  if (missing.length > 0) {
    throw new ChannelNotConfiguredError("email", missing);
  }

  const transporter = nodemailer.createTransport({
    host: config.smtpHost,
    port: config.smtpPort,
    secure: config.smtpPort === 465,
    auth: {
      user: config.smtpUser,
      pass: config.smtpPass,
    },
  });

  try {
    const info = await transporter.sendMail({
      from: config.mailFrom,
      to,
      subject: message.subject,
      text: message.text,
    });
    return {
      messageId: info.messageId,
      accepted: (info.accepted ?? []).map((item) => String(item)),
    };
  } catch (error) {
    throw new ChannelDeliveryError("email", error instanceof Error ? error.message : "sendMail failed");
  } finally {
    transporter.close();
  }
}
