export class TelegramApiError extends Error {
  constructor() {
    super('Telegram API request failed.');
    this.name = 'TelegramApiError';
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

export async function sendTelegramMessage(
  token: string,
  chatId: string,
  text: string,
  replyMarkup?: Record<string, unknown>,
): Promise<void> {
  let response: Response;
  try {
    response = await fetch(
      `https://api.telegram.org/bot${token}/sendMessage`,
      {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({
          chat_id: chatId,
          text,
          ...(replyMarkup ? { reply_markup: replyMarkup } : {}),
        }),
        signal: AbortSignal.timeout(15000),
      },
    );
  } catch {
    throw new TelegramApiError();
  }

  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    throw new TelegramApiError();
  }

  if (!response.ok || !isRecord(payload) || payload.ok !== true) {
    throw new TelegramApiError();
  }
}
