export type TelegramApiErrorReason =
  | 'not_modified'
  | 'blocked'
  | 'rate_limited'
  | 'bad_request'
  | 'other';

export interface TelegramApiErrorDetails {
  status?: number;
  reason?: TelegramApiErrorReason;
  retryAfter?: number;
}

export class TelegramApiError extends Error {
  readonly status?: number;
  readonly reason: TelegramApiErrorReason;
  readonly retryAfter?: number;

  constructor(details: TelegramApiErrorDetails = {}) {
    super('Telegram API request failed.');
    this.name = 'TelegramApiError';
    this.status = details.status;
    this.reason = details.reason ?? 'other';
    this.retryAfter = details.retryAfter;
  }
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function classifyTelegramError(
  httpStatus: number,
  payload: unknown,
): TelegramApiErrorDetails {
  const errorCode = isRecord(payload) && typeof payload.error_code === 'number'
    ? payload.error_code
    : httpStatus;
  const description = isRecord(payload) && typeof payload.description === 'string'
    ? payload.description.toLowerCase()
    : '';

  if (description.includes('message is not modified')) {
    return { status: errorCode, reason: 'not_modified' };
  }
  if (httpStatus === 403 || errorCode === 403) {
    return { status: errorCode, reason: 'blocked' };
  }
  if (httpStatus === 429 || errorCode === 429) {
    const rawRetry = isRecord(payload) && isRecord(payload.parameters)
      ? payload.parameters.retry_after
      : undefined;
    const retryAfter = typeof rawRetry === 'number' && Number.isFinite(rawRetry) && rawRetry > 0
      ? rawRetry
      : undefined;
    return { status: errorCode, reason: 'rate_limited', retryAfter };
  }
  if (httpStatus === 400 || errorCode === 400) {
    return { status: errorCode, reason: 'bad_request' };
  }
  return { status: errorCode, reason: 'other' };
}

async function callTelegramApi(
  token: string,
  method: string,
  body: Record<string, unknown>,
): Promise<unknown> {
  let response: Response;
  try {
    response = await fetch(
      `https://api.telegram.org/bot${token}/${method}`,
      {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(15000),
      },
    );
  } catch {
    throw new TelegramApiError({ reason: 'other' });
  }

  let payload: unknown;
  try {
    payload = await response.json();
  } catch {
    throw new TelegramApiError({ status: response.status, reason: 'other' });
  }

  if (!response.ok || !isRecord(payload) || payload.ok !== true) {
    throw new TelegramApiError(classifyTelegramError(response.status, payload));
  }
  return payload.result;
}

export async function sendTelegramMessage(
  token: string,
  chatId: string,
  text: string,
  replyMarkup?: Record<string, unknown>,
  parseMode?: 'HTML',
): Promise<void> {
  await callTelegramApi(token, 'sendMessage', {
    chat_id: chatId,
    text,
    ...(replyMarkup ? { reply_markup: replyMarkup } : {}),
    ...(parseMode ? { parse_mode: parseMode } : {}),
  });
}

export async function answerCallbackQuery(
  token: string,
  callbackQueryId: string,
  text?: string,
  showAlert = false,
): Promise<void> {
  await callTelegramApi(token, 'answerCallbackQuery', {
    callback_query_id: callbackQueryId,
    ...(text !== undefined ? { text } : {}),
    ...(showAlert ? { show_alert: true } : {}),
  });
}

export async function editMessageText(
  token: string,
  chatId: string,
  messageId: number,
  text: string,
  replyMarkup?: Record<string, unknown>,
  parseMode?: 'HTML',
): Promise<void> {
  await callTelegramApi(token, 'editMessageText', {
    chat_id: chatId,
    message_id: messageId,
    text,
    ...(replyMarkup !== undefined ? { reply_markup: replyMarkup } : {}),
    ...(parseMode ? { parse_mode: parseMode } : {}),
  });
}

export async function getChatMember(
  token: string,
  chatId: string,
  userId: string,
): Promise<{ status: string }> {
  const result = await callTelegramApi(token, 'getChatMember', {
    chat_id: chatId,
    user_id: Number(userId),
  });
  if (!isRecord(result) || typeof result.status !== 'string') {
    throw new TelegramApiError({ reason: 'other' });
  }
  return { status: result.status };
}

export async function getMe(token: string): Promise<{ id: number }> {
  const result = await callTelegramApi(token, 'getMe', {});
  if (!isRecord(result) || typeof result.id !== 'number' || !Number.isSafeInteger(result.id)) {
    throw new TelegramApiError({ reason: 'other' });
  }
  return { id: result.id };
}
