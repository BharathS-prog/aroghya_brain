import { Router, type Request, type Response } from "express";
import { z } from "zod";

import { sendEmail } from "../channels/email.js";
import { sendTelegramMessage } from "../channels/telegram.js";
import type { AppConfig } from "../config.js";
import { ChannelDeliveryError, ChannelNotConfiguredError } from "../errors.js";

const notifySchema = z
  .object({
    channel: z.enum(["telegram", "email"]),
    title: z.string().trim().min(1).max(200),
    body: z.string().trim().min(1).max(4000),
    to: z.string().trim().email().optional(),
    chatId: z.string().trim().min(1).max(64).optional(),
  })
  .strict();

const DISCLAIMER = "Arogya Brain is not a doctor. This is a health reminder only.";

export function createNotificationRouter(config: AppConfig): Router {
  const router = Router();

  router.get("/channels", (_request: Request, response: Response) => {
    response.json({
      channels: {
        telegram: {
          configured: Boolean(config.telegramBotToken && config.telegramChatId),
        },
        email: {
          configured: Boolean(config.smtpHost && config.smtpUser && config.smtpPass && config.mailFrom && config.alertEmailTo),
        },
      },
    });
  });

  router.post("/notify", async (request: Request, response: Response) => {
    const parsed = notifySchema.safeParse(request.body);
    if (!parsed.success) {
      response.status(400).json({
        detail: "Invalid request body",
        issues: parsed.error.issues.map((issue) => ({
          path: issue.path.join("."),
          message: issue.message,
        })),
      });
      return;
    }

    const input = parsed.data;
    const text = `${input.title}\n\n${input.body}\n\n${DISCLAIMER}`;

    try {
      if (input.channel === "telegram") {
        const delivery = await sendTelegramMessage(config, text, input.chatId);
        response.json({
          status: "sent",
          channel: "telegram",
          message_id: delivery.messageId,
        });
        return;
      }

      const delivery = await sendEmail(config, {
        to: input.to,
        subject: input.title,
        text,
      });
      response.json({
        status: "sent",
        channel: "email",
        message_id: delivery.messageId,
        accepted: delivery.accepted,
      });
    } catch (error) {
      if (error instanceof ChannelNotConfiguredError) {
        response.status(503).json({ status: "not_configured", channel: input.channel, detail: error.message });
        return;
      }
      if (error instanceof ChannelDeliveryError) {
        response.status(502).json({ status: "failed", channel: input.channel, detail: error.message });
        return;
      }
      throw error;
    }
  });

  return router;
}
