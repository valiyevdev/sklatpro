import { timingSafeEqual } from 'node:crypto';

import { currentTashkentDate, formatReminder, formatStatus, loadCustomerDebts, reminderKey } from '../src/debts.js';
import { getPool, inTransaction } from '../src/db.js';
import { getCronPath, requiredEnv } from '../src/env.js';
import { normalizeUzPhone } from '../src/phone.js';
import { sendTelegramMessage, TelegramApiError } from '../src/telegram-api.js';
import type { DbClient } from '../src/db.js';
import type { DebtItem } from '../src/debts.js';

interface TelegramUser {
  id: number;
  username?: string;
}

interface TelegramContact {
  phone_number: string;
  user_id?: number;
}

interface TelegramMessage {
  text?: string;
  from?: TelegramUser;
  chat?: {
    id: number;
    type: string;
  };
  contact?: TelegramContact;
}

interface TelegramUpdate {
  message?: TelegramMessage;
}

interface CompanyLink {
  company_id: string;
  company_name: string;
  customer_id: string;
  customer_name: string;
  chat_id: string;
  phone_number: string;
}

type EventOutcome = 'success' | 'rejected' | 'failed' | 'partial';
type EventMetadata = Record<string, string | number | boolean>;

const CONTACT_KEYBOARD = {
  keyboard: [[{
    text: 'Telefon raqamimni ulashish',
    request_contact: true,
  }]],
  resize_keyboard: true,
  one_time_keyboard: true,
};

const REMOVE_KEYBOARD = { remove_keyboard: true };

function jsonResponse(body: Record<string, unknown>, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'content-type': 'application/json; charset=utf-8' },
  });
}

function recordEvent(
  client: DbClient,
  companyId: string,
  eventType: string,
  outcome: EventOutcome,
  metadata: EventMetadata = {},
): Promise<unknown> {
  const allowedKeys = new Set([
    'reason',
    'matched_existing',
    'debt_source',
    'sent_count',
    'failed_count',
  ]);
  const safeMetadata = Object.fromEntries(
    Object.entries(metadata).filter(([key, value]) => (
      allowedKeys.has(key)
      && (typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean')
    )),
  );

  return client.query(
    `INSERT INTO telegram_bot_telegramboteventlog
       (company_id, connection_id, event_type, outcome, metadata, created_at)
     VALUES ($1, NULL, $2, $3, $4::jsonb, NOW())`,
    [companyId, eventType, outcome, JSON.stringify(safeMetadata)],
  );
}

function logRuntimeEvent(event: string, outcome: string): void {
  console.info(JSON.stringify({ event, outcome }));
}

function logRuntimeFailure(event: string, error: unknown): void {
  const errorType = error instanceof Error ? error.name.slice(0, 40) : 'UnknownError';
  console.error(JSON.stringify({ event, outcome: 'failed', errorType }));
}

function equalSecret(expected: string, received: string | null): boolean {
  if (!received) {
    return false;
  }
  const expectedBytes = Buffer.from(expected);
  const receivedBytes = Buffer.from(received);
  return expectedBytes.length === receivedBytes.length
    && timingSafeEqual(expectedBytes, receivedBytes);
}

function parseCommand(text: string): { name: string; args: string[] } | null {
  const parts = text.trim().split(/\s+/);
  const command = parts.shift();
  if (!command?.startsWith('/')) {
    return null;
  }
  return {
    name: command.slice(1).split('@')[0].toLowerCase(),
    args: parts,
  };
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

async function processContact(
  userId: string,
  chatId: string,
  username: string,
  contact: TelegramContact | undefined,
  phoneText?: string,
): Promise<void> {
  if (contact && String(contact.user_id ?? '') !== userId) {
    await sendTelegramMessage(
      requiredEnv('TELEGRAM_BOT_TOKEN'),
      chatId,
      'Iltimos, o‘zingizning telefon raqamingizni ulashish tugmasidan foydalaning.',
      CONTACT_KEYBOARD,
    );
    return;
  }

  const phoneNumber = normalizeUzPhone(contact?.phone_number ?? phoneText ?? '');
  if (!phoneNumber) {
    await sendTelegramMessage(
      requiredEnv('TELEGRAM_BOT_TOKEN'),
      chatId,
      'O‘zbekiston telefon raqami aniqlanmadi. Kontakt ulashishni qayta urinib ko‘ring.',
      CONTACT_KEYBOARD,
    );
    return;
  }

  const matches = await getPool().query<{
    company_id: string;
    company_name: string;
    customer_id: string;
    customer_name: string;
  }>(
    `SELECT c.id::text AS company_id, c.company_name,
            s.id::text AS customer_id, s.name AS customer_name
       FROM sales_customer s
       JOIN companies c ON c.id = s.company_id
      WHERE c.is_active = TRUE
        AND s.is_active = TRUE
        AND regexp_replace(COALESCE(s.phone, ''), '[^0-9]', '', 'g') = $1
      ORDER BY c.company_name, s.name
      LIMIT 2`,
    [phoneNumber.replace(/\D/g, '')],
  );

  if (matches.rows.length > 1) {
    await sendTelegramMessage(
      requiredEnv('TELEGRAM_BOT_TOKEN'),
      chatId,
      'Bu telefon raqami bir nechta do‘kon yoki mijozga mos keldi. Xizmat ko‘rsatuvchi do‘kon bilan bog‘laning.',
      REMOVE_KEYBOARD,
    );
    return;
  }
  if (!matches.rows.length) {
    await sendTelegramMessage(
      requiredEnv('TELEGRAM_BOT_TOKEN'),
      chatId,
      'Bu telefon raqami mijozlar bazasidan topilmadi. Telefon raqamini tekshirib qayta ulashing yoki do‘kon bilan bog‘laning.',
      REMOVE_KEYBOARD,
    );
    return;
  }

  const match = matches.rows[0];
  const existingCustomerLink = await getPool().query<{ telegram_user_id: string }>(
    `SELECT telegram_user_id
       FROM telegram_bot_telegramcustomerlink
      WHERE company_id = $1
        AND customer_id = $2
        AND telegram_user_id <> $3
      LIMIT 1`,
    [match.company_id, match.customer_id, userId],
  );
  if (existingCustomerLink.rows.length) {
    await sendTelegramMessage(
      requiredEnv('TELEGRAM_BOT_TOKEN'),
      chatId,
      'Bu mijoz allaqachon boshqa Telegram akkauntiga ulangan. Do‘kon bilan bog‘laning.',
      REMOVE_KEYBOARD,
    );
    return;
  }
  await inTransaction(async (client) => {
    await client.query(
      `INSERT INTO telegram_bot_telegramcustomerlink
         (company_id, connection_id, customer_id, telegram_user_id, chat_id,
          username, phone_number, created_at, updated_at)
       VALUES ($1, NULL, $2, $3, $4, $5, $6, NOW(), NOW())
       ON CONFLICT (company_id, telegram_user_id)
       DO UPDATE SET customer_id = EXCLUDED.customer_id,
                     chat_id = EXCLUDED.chat_id,
                     username = EXCLUDED.username,
                     phone_number = EXCLUDED.phone_number,
                     updated_at = NOW()`,
      [match.company_id, match.customer_id, userId, chatId, username, phoneNumber],
    );
    await recordEvent(client, match.company_id, 'phone_matched', 'success');
  });
  await sendStatus(userId, chatId);
}

async function sendStatus(userId: string, chatId: string): Promise<void> {
  const result = await getPool().query<CompanyLink>(
    `SELECT l.company_id::text, c.company_name, l.customer_id::text,
            s.name AS customer_name, l.chat_id, l.phone_number
       FROM telegram_bot_telegramcustomerlink l
       JOIN companies c ON c.id = l.company_id
       JOIN sales_customer s ON s.id = l.customer_id
      WHERE l.telegram_user_id = $1
        AND l.connection_id IS NULL
        AND c.is_active = TRUE
      ORDER BY c.company_name`,
    [userId],
  );

  if (!result.rows.length) {
    await sendTelegramMessage(
      requiredEnv('TELEGRAM_BOT_TOKEN'),
      chatId,
      'Telefon raqamingizni sayt mijozlari bazasi bilan tekshirish uchun /start buyrug‘ini bosing.',
      CONTACT_KEYBOARD,
    );
    return;
  }

  const client = await getPool().connect();
  try {
    for (const link of result.rows) {
      await recordEvent(client, link.company_id, 'status_requested', 'success');
      const debts = await loadCustomerDebts(
        client,
        link.company_id,
        link.customer_id,
        link.phone_number,
      );
      await sendTelegramMessage(
        requiredEnv('TELEGRAM_BOT_TOKEN'),
        chatId,
        formatStatus(link.company_name, link.customer_name, debts),
      );
      await recordEvent(client, link.company_id, 'status_sent', 'success');
    }
  } finally {
    client.release();
  }
}

async function processMessage(message: TelegramMessage): Promise<void> {
  if (
    !message.chat
    || message.chat.type !== 'private'
    || !message.from
  ) {
    return;
  }

  const userId = String(message.from.id);
  const chatId = String(message.chat.id);
  const username = (message.from.username ?? '').slice(0, 100);
  const token = requiredEnv('TELEGRAM_BOT_TOKEN');
  const command = message.text ? parseCommand(message.text) : null;

  if (command?.name === 'start') {
    const existing = await getPool().query<{ id: string }>(
      `SELECT id::text
         FROM telegram_bot_telegramcustomerlink
        WHERE telegram_user_id = $1 AND connection_id IS NULL
        LIMIT 1`,
      [userId],
    );
    if (existing.rows.length) {
      await sendStatus(userId, chatId);
      return;
    }
    await sendTelegramMessage(
      token,
      chatId,
      'Botdan foydalanish uchun telefon raqamingizni ulashing.',
      CONTACT_KEYBOARD,
    );
    return;
  }
  if (command?.name === 'status') {
    await sendStatus(userId, chatId);
    return;
  }
  if (command?.name === 'cancel') {
    await getPool().query(
      `DELETE FROM telegram_bot_telegramconversation
        WHERE telegram_user_id = $1 AND connection_id IS NULL`,
      [userId],
    );
    await sendTelegramMessage(token, chatId, 'Telefon tekshiruvi bekor qilindi.', REMOVE_KEYBOARD);
    return;
  }

  if (message.text) {
    const phoneNumber = normalizeUzPhone(message.text);
    if (phoneNumber) {
      await processContact(userId, chatId, username, undefined, message.text);
      return;
    }
  }
  if (message.contact) {
    await processContact(userId, chatId, username, message.contact);
    return;
  }

  await sendTelegramMessage(
    token,
    chatId,
    'Telefon raqamingizni ulashing yoki raqamni matn sifatida yuboring.',
    CONTACT_KEYBOARD,
  );
}

function dateDaysFromToday(dueDate: string, today: string): number {
  return Math.round(
    (Date.parse(`${dueDate}T00:00:00Z`) - Date.parse(`${today}T00:00:00Z`))
    / 86400000,
  );
}

async function claimReminder(
  companyId: string,
  linkId: string,
  debt: DebtItem,
  key: string,
): Promise<string | null> {
  const result = await getPool().query<{ id: string }>(
    `INSERT INTO telegram_bot_telegramreminderlog
       (company_id, link_id, debt_source, debt_id, reminder_key, status,
        attempts, last_error, created_at)
     VALUES ($1, $2, $3, $4, $5, 'pending', 1, '', NOW())
     ON CONFLICT (company_id, debt_source, debt_id, reminder_key)
     DO UPDATE SET status = 'pending',
                   attempts = telegram_bot_telegramreminderlog.attempts + 1,
                   last_error = '',
                   created_at = NOW()
       WHERE telegram_bot_telegramreminderlog.attempts < 3
         AND (
           telegram_bot_telegramreminderlog.status = 'failed'
           OR (
             telegram_bot_telegramreminderlog.status = 'pending'
             AND telegram_bot_telegramreminderlog.created_at
                 < NOW() - INTERVAL '15 minutes'
           )
         )
     RETURNING id::text`,
    [companyId, linkId, debt.source, debt.id, key],
  );
  return result.rows[0]?.id ?? null;
}

async function finishReminder(
  reminderId: string,
  succeeded: boolean,
): Promise<void> {
  await getPool().query(
    `UPDATE telegram_bot_telegramreminderlog
        SET status = $2,
            sent_at = CASE WHEN $2 = 'sent' THEN NOW() ELSE sent_at END,
            last_error = $3
      WHERE id = $1`,
    [reminderId, succeeded ? 'sent' : 'failed', succeeded ? '' : 'telegram_api_error'],
  );
}

async function runReminders(): Promise<{ sent: number; failed: number }> {
  const token = requiredEnv('TELEGRAM_BOT_TOKEN');
  const links = await getPool().query<CompanyLink & { id: string }>(
    `SELECT l.id::text, l.company_id::text, c.company_name,
            l.customer_id::text, s.name AS customer_name, l.chat_id,
            l.phone_number
       FROM telegram_bot_telegramcustomerlink l
       JOIN companies c ON c.id = l.company_id
       JOIN sales_customer s ON s.id = l.customer_id
      WHERE l.connection_id IS NULL
        AND c.is_active = TRUE
      ORDER BY l.company_id, l.id`,
  );

  let sent = 0;
  let failed = 0;
  const perCompany = new Map<string, { sent: number; failed: number }>();
  const client = await getPool().connect();
  try {
    for (const link of links.rows) {
      const companyCounts = perCompany.get(link.company_id) ?? { sent: 0, failed: 0 };
      perCompany.set(link.company_id, companyCounts);
      const debts = await loadCustomerDebts(
        client,
        link.company_id,
        link.customer_id,
        link.phone_number,
      );
      const today = currentTashkentDate();
      const debtItems = [...debts.pos, ...debts.finance];

      for (const debt of debtItems) {
        const key = reminderKey(debt.dueDate, today);
        if (!key || dateDaysFromToday(debt.dueDate, today) > 1) {
          continue;
        }

        const reminderId = await claimReminder(
          link.company_id,
          link.id,
          debt,
          key,
        );
        if (!reminderId) {
          continue;
        }

        try {
          await sendTelegramMessage(
            token,
            link.chat_id,
            formatReminder(debt, key),
          );
        } catch (error) {
          if (!(error instanceof TelegramApiError)) {
            throw error;
          }
          await finishReminder(reminderId, false);
          await recordEvent(
            client,
            link.company_id,
            'reminder_failed',
            'failed',
            { debt_source: debt.source },
          );
          companyCounts.failed += 1;
          failed += 1;
          continue;
        }

        await finishReminder(reminderId, true);
        await recordEvent(
          client,
          link.company_id,
          'reminder_sent',
          'success',
          { debt_source: debt.source },
        );
        companyCounts.sent += 1;
        sent += 1;
      }
    }

    for (const [companyId, counts] of perCompany) {
      await recordEvent(
        client,
        companyId,
        'reminder_job_completed',
        counts.failed ? 'partial' : 'success',
        {
          sent_count: counts.sent,
          failed_count: counts.failed,
        },
      );
    }
  } finally {
    client.release();
  }

  return { sent, failed };
}

async function handleWebhook(request: Request): Promise<Response> {
  if (request.method === 'GET') {
    return jsonResponse({ ok: true, service: 'telegram-webhook' });
  }
  if (request.method !== 'POST') {
    return jsonResponse({ error: 'method_not_allowed' }, 405);
  }

  const secret = requiredEnv('TELEGRAM_WEBHOOK_SECRET');
  if (!equalSecret(secret, request.headers.get('x-telegram-bot-api-secret-token'))) {
    logRuntimeEvent('telegram_webhook_rejected', 'invalid_secret');
    return jsonResponse({ error: 'invalid_webhook_secret' }, 401);
  }

  const contentLength = Number(request.headers.get('content-length') ?? '0');
  if (contentLength > 1024 * 1024) {
    return jsonResponse({ error: 'payload_too_large' }, 413);
  }

  let payload: unknown;
  try {
    payload = await request.json();
  } catch {
    return jsonResponse({ error: 'invalid_json' }, 400);
  }
  if (!isRecord(payload) || !isRecord(payload.message)) {
    return jsonResponse({ ok: true });
  }

  try {
    await processMessage(payload.message as TelegramMessage);
    logRuntimeEvent('telegram_update_processed', 'success');
    return jsonResponse({ ok: true });
  } catch (error) {
    logRuntimeFailure('telegram_webhook_failed', error);
    return jsonResponse({ error: 'processing_failed' }, 503);
  }
}

export default async function handler(request: Request): Promise<Response> {
  const pathname = new URL(request.url).pathname;

  if (pathname === '/api/webhook') {
    try {
      return await handleWebhook(request);
    } catch (error) {
      logRuntimeFailure('telegram_webhook_failed', error);
      return jsonResponse({ error: 'integration_not_configured' }, 503);
    }
  }

  let cronPath: string;
  try {
    cronPath = getCronPath();
  } catch {
    return jsonResponse({ error: 'not_found' }, 404);
  }
  if (pathname !== cronPath) {
    return jsonResponse({ error: 'not_found' }, 404);
  }
  if (request.method !== 'POST') {
    return jsonResponse({ error: 'method_not_allowed' }, 405);
  }

  try {
    const result = await runReminders();
    logRuntimeEvent('telegram_reminder_job_completed', 'success');
    return jsonResponse(result);
  } catch (error) {
    logRuntimeFailure('telegram_reminder_job_failed', error);
    return jsonResponse({ error: 'reminder_job_failed' }, 503);
  }
}
