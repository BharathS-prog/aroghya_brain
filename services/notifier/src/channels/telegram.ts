import type { AppConfig } from "../config.js";
import { ChannelDeliveryError, ChannelNotConfiguredError } from "../errors.js";

const TELEGRAM_MAX_LENGTH = 4000;

export interface TelegramDelivery {
  messageId: number | null;
}

interface TelegramResponse {
  ok?: boolean;
  description?: string;
  result?: { message_id?: number };
}

export async function sendTelegramMessage(
  config: AppConfig,
  text: string,
  chatId?: string,
): Promise<TelegramDelivery> {
  const token = config.telegramBotToken;
  const targetChatId = chatId ?? config.telegramChatId;
  const missing: string[] = [];
  if (!token) {
    missing.push("TELEGRAM_BOT_TOKEN");
  }
  if (!targetChatId) {
    missing.push("TELEGRAM_CHAT_ID");
  }
  if (missing.length > 0) {
    throw new ChannelNotConfiguredError("telegram", missing);
  }

  const body = text.length > TELEGRAM_MAX_LENGTH ? `${text.slice(0, TELEGRAM_MAX_LENGTH - 1)}…` : text;

  let response: Response;
  try {
    response = await fetch(`https://api.telegram.org/bot${token}/sendMessage`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ chat_id: targetChatId, text: body }),
    });
  } catch (error) {
    throw new ChannelDeliveryError("telegram", error instanceof Error ? error.message : "network error");
  }

  let payload: TelegramResponse | null = null;
  try {
    payload = (await response.json()) as TelegramResponse;
  } catch {
    payload = null;
  }

  if (!response.ok || !payload?.ok) {
    const detail = payload?.description ?? `HTTP ${response.status}`;
    throw new ChannelDeliveryError("telegram", detail);
  }

  return { messageId: payload.result?.message_id ?? null };
}
