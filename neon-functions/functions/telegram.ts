import { createHash, timingSafeEqual } from 'node:crypto';

import { currentTashkentDate, formatRegistrationDebtNotice, formatReminder, formatStatus, loadCustomerDebts, reminderKey } from '../src/debts.js';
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

interface RegistrationResult {
  companyId: string;
  companyName: string;
  customerId: string;
  customerName: string;
  phoneNumber: string;
  alreadyLinked: boolean;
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

async function recordConversationEvent(
  userId: string,
  eventType: string,
  outcome: EventOutcome,
  metadata: EventMetadata,
): Promise<void> {
  await inTransaction(async (client) => {
    const conversations = await client.query<{ company_id: string }>(
      `SELECT company_id::text
         FROM telegram_bot_telegramconversation
        WHERE telegram_user_id = $1 AND connection_id IS NULL
        ORDER BY updated_at DESC
        LIMIT 2
        FOR UPDATE`,
      [userId],
    );
    if (conversations.rows.length === 1) {
      await recordEvent(
        client,
        conversations.rows[0].company_id,
        eventType,
        outcome,
        metadata,
      );
    }
  });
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

async function getCompanyInvite(code: string): Promise<{
  id: string;
  name: string;
} | null> {
  const codeHash = createHash('sha256').update(code, 'utf8').digest('hex');
  const result = await getPool().query<{ id: string; name: string }>(
    `SELECT c.id::text AS id, c.company_name AS name
       FROM telegram_bot_telegramcompanyinvite i
       JOIN companies c ON c.id = i.company_id
      WHERE i.code_hash = $1
        AND i.is_active = TRUE
        AND c.is_active = TRUE
      LIMIT 1`,
    [codeHash],
  );
  return result.rows[0] ?? null;
}

async function startRegistration(
  userId: string,
  chatId: string,
  username: string,
  inviteCode: string | undefined,
): Promise<void> {
  if (!inviteCode || !/^[A-Za-z0-9_-]{16,64}$/.test(inviteCode)) {
    await sendTelegramMessage(
      requiredEnv('TELEGRAM_BOT_TOKEN'),
      chatId,
      'Ro‘yxatdan o‘tish uchun do‘kon bergan taklif havolasidan foydalaning.',
    );
    return;
  }

  const company = await getCompanyInvite(inviteCode);
  if (!company) {
    logRuntimeEvent('telegram_invite_rejected', 'rejected');
    await sendTelegramMessage(
      requiredEnv('TELEGRAM_BOT_TOKEN'),
      chatId,
      'Taklif havolasi noto‘g‘ri yoki muddati tugagan. Do‘kon bilan bog‘laning.',
    );
    return;
  }

  const result = await inTransaction(async (client) => {
    const existing = await client.query<{
      company_id: string;
      company_name: string;
      customer_id: string;
      customer_name: string;
      phone_number: string;
    }>(
      `SELECT l.company_id::text, c.company_name, l.customer_id::text,
              s.name AS customer_name, l.phone_number
         FROM telegram_bot_telegramcustomerlink l
         JOIN companies c ON c.id = l.company_id
         JOIN sales_customer s ON s.id = l.customer_id
        WHERE l.company_id = $1
          AND l.telegram_user_id = $2
          AND l.connection_id IS NULL
        LIMIT 1`,
      [company.id, userId],
    );

    if (existing.rows.length) {
      await recordEvent(client, company.id, 'registration_already_linked', 'success');
      const link = existing.rows[0];
      return {
        companyId: link.company_id,
        companyName: link.company_name,
        customerId: link.customer_id,
        customerName: link.customer_name,
        phoneNumber: link.phone_number,
        alreadyLinked: true,
      } satisfies RegistrationResult;
    }

    await client.query(
      `DELETE FROM telegram_bot_telegramconversation
        WHERE telegram_user_id = $1 AND connection_id IS NULL`,
      [userId],
    );
    await client.query(
      `INSERT INTO telegram_bot_telegramconversation
         (company_id, connection_id, telegram_user_id, chat_id, username,
          full_name, state, updated_at)
       VALUES ($1, NULL, $2, $3, $4, '', 'awaiting_name', NOW())
       ON CONFLICT (company_id, telegram_user_id)
       DO UPDATE SET chat_id = EXCLUDED.chat_id,
                     username = EXCLUDED.username,
                     full_name = '',
                     state = 'awaiting_name',
                     updated_at = NOW()`,
      [company.id, userId, chatId, username],
    );
    await recordEvent(client, company.id, 'registration_started', 'success');
    return null;
  });

  const token = requiredEnv('TELEGRAM_BOT_TOKEN');
  if (result) {
    await sendRegistrationSummary(result, chatId);
    return;
  }

  await sendTelegramMessage(
    token,
    chatId,
    'Ro‘yxatdan o‘tish uchun ism va familiyangizni yuboring. Telefon raqamingizni ulashsangiz, mijoz profilingiz saytga yoziladi va qarz haqida xabar hamda eslatmalar yuboriladi.',
  );
}

async function processName(
  userId: string,
  chatId: string,
  username: string,
  fullName: string,
): Promise<void> {
  const normalizedName = fullName.trim().replace(/\s+/g, ' ');
  if (normalizedName.length > 200 || normalizedName.split(' ').length < 2) {
    await recordConversationEvent(
      userId,
      'registration_name_rejected',
      'rejected',
      { reason: 'invalid_name' },
    );
    await sendTelegramMessage(
      requiredEnv('TELEGRAM_BOT_TOKEN'),
      chatId,
      'Iltimos, ism va familiyangizni to‘liq yuboring.',
    );
    return;
  }

  const result = await inTransaction(async (client) => {
    const conversations = await client.query<{ company_id: string }>(
      `SELECT company_id::text
         FROM telegram_bot_telegramconversation
        WHERE telegram_user_id = $1 AND connection_id IS NULL
        ORDER BY updated_at DESC
        LIMIT 2
        FOR UPDATE`,
      [userId],
    );
    if (conversations.rows.length !== 1) {
      return null;
    }

    const companyId = conversations.rows[0].company_id;
    await client.query(
      `UPDATE telegram_bot_telegramconversation
          SET full_name = $2,
              state = 'awaiting_contact',
              chat_id = $3,
              username = $4,
              updated_at = NOW()
        WHERE company_id = $1 AND telegram_user_id = $5`,
      [companyId, normalizedName, chatId, username, userId],
    );
    await recordEvent(client, companyId, 'registration_name_accepted', 'success');
    return companyId;
  });

  if (!result) {
    await sendTelegramMessage(
      requiredEnv('TELEGRAM_BOT_TOKEN'),
      chatId,
      'Avval do‘kon taklif havolasini ochib /start yuboring.',
    );
    return;
  }

  await sendTelegramMessage(
    requiredEnv('TELEGRAM_BOT_TOKEN'),
    chatId,
    'Telefon raqamingizni ulashish orqali ro‘yxatdan o‘tishga rozilik bildirasiz. Quyidagi tugmani bosing.',
    CONTACT_KEYBOARD,
  );
}

async function existingLinkForUpdate(
  client: DbClient,
  companyId: string,
  userId: string,
  chatId: string,
): Promise<{
  registration: RegistrationResult;
  linkId: string;
  telegramUserId: string;
} | null> {
  const result = await client.query<{
    id: string;
    company_id: string;
    company_name: string;
    customer_id: string;
    customer_name: string;
    phone_number: string;
    telegram_user_id: string;
  }>(
    `SELECT l.id::text, l.company_id::text, c.company_name,
            l.customer_id::text, s.name AS customer_name, l.phone_number,
            l.telegram_user_id
       FROM telegram_bot_telegramcustomerlink l
       JOIN companies c ON c.id = l.company_id
       JOIN sales_customer s ON s.id = l.customer_id
      WHERE l.company_id = $1
        AND (l.telegram_user_id = $2 OR l.chat_id = $3)
      LIMIT 1
      FOR UPDATE OF l`,
    [companyId, userId, chatId],
  );
  const row = result.rows[0];
  if (!row) {
    return null;
  }
  return {
    registration: {
      companyId: row.company_id,
      companyName: row.company_name,
      customerId: row.customer_id,
      customerName: row.customer_name,
      phoneNumber: row.phone_number,
      alreadyLinked: true,
    },
    linkId: row.id,
    telegramUserId: row.telegram_user_id,
  };
}

async function findCustomerMatches(
  client: DbClient,
  companyId: string,
  normalizedPhone: string,
): Promise<Array<{ id: string; name: string }>> {
  const result = await client.query<{ id: string; name: string }>(
    `SELECT id::text, name
       FROM sales_customer
      WHERE company_id = $1
        AND regexp_replace(COALESCE(phone, ''), '[^0-9]', '', 'g') = $2
      ORDER BY id
      LIMIT 2
      FOR UPDATE`,
    [companyId, normalizedPhone.replace(/\D/g, '')],
  );
  return result.rows;
}

async function registerCustomer(
  userId: string,
  chatId: string,
  username: string,
  phoneNumber: string,
): Promise<RegistrationResult | 'ambiguous' | 'duplicate' | 'incomplete'> {
  return inTransaction(async (client) => {
    const conversations = await client.query<{
      company_id: string;
      company_name: string;
      full_name: string;
    }>(
      `SELECT x.company_id::text, c.company_name, x.full_name
         FROM telegram_bot_telegramconversation x
         JOIN companies c ON c.id = x.company_id
        WHERE x.telegram_user_id = $1
          AND x.connection_id IS NULL
          AND x.state = 'awaiting_contact'
        ORDER BY x.updated_at DESC
        LIMIT 2
        FOR UPDATE OF x`,
      [userId],
    );

    if (conversations.rows.length !== 1) {
      return 'incomplete';
    }
    const conversation = conversations.rows[0];
    const companyId = conversation.company_id;

    const linked = await existingLinkForUpdate(client, companyId, userId, chatId);
    if (linked) {
      if (
        linked.telegramUserId !== userId
        || linked.registration.phoneNumber.replace(/\D/g, '') !== phoneNumber.replace(/\D/g, '')
      ) {
        await recordEvent(
          client,
          companyId,
          'registration_contact_rejected',
          'rejected',
          { reason: 'telegram_already_linked' },
        );
        return 'duplicate';
      }
      await client.query(
        `UPDATE telegram_bot_telegramcustomerlink
            SET connection_id = NULL,
                chat_id = $2,
                username = $3,
                updated_at = NOW()
          WHERE id = $1`,
        [linked.linkId, chatId, username],
      );
      await client.query(
        `DELETE FROM telegram_bot_telegramconversation
          WHERE company_id = $1 AND telegram_user_id = $2`,
        [companyId, userId],
      );
      await recordEvent(
        client,
        companyId,
        'registration_completed',
        'success',
        { matched_existing: true },
      );
      return linked.registration;
    }

    const matches = await findCustomerMatches(client, companyId, phoneNumber);
    if (matches.length > 1) {
      await recordEvent(
        client,
        companyId,
        'registration_contact_rejected',
        'rejected',
        { reason: 'ambiguous_phone' },
      );
      return 'ambiguous';
    }

    if (matches.length === 1) {
      const customerLink = await client.query<{ telegram_user_id: string }>(
        `SELECT telegram_user_id
           FROM telegram_bot_telegramcustomerlink
          WHERE company_id = $1 AND customer_id = $2
          FOR UPDATE`,
        [companyId, matches[0].id],
      );
      if (customerLink.rows.length) {
        await recordEvent(
          client,
          companyId,
          'registration_contact_rejected',
          'rejected',
          { reason: 'customer_already_linked' },
        );
        return 'duplicate';
      }
    }

    let customer: { id: string; name: string };
    const matchedExisting = matches.length === 1;
    if (matchedExisting) {
      customer = matches[0];
    } else {
      const created = await client.query<{ id: string; name: string }>(
        `INSERT INTO sales_customer
           (company_id, name, contact_person, phone, email, telegram, address,
            balance, notes, is_active, created_at, updated_at, customer_type,
            customer_status, website, city, region, country, postal_code,
            tax_id, credit_limit, payment_terms, assigned_manager_id,
            assigned_salesperson_id, rfm_recency, rfm_frequency, rfm_monetary,
            rfm_segment, last_purchase_date, total_lifetime_value)
         VALUES
           ($1, $2, '', $3, '', '', '', 0, '', TRUE, NOW(), NOW(),
            'individual', 'active', '', '', '', '', '', '', 0, 'cod',
            NULL, NULL, NULL, NULL, NULL, '', NULL, 0)
         RETURNING id::text, name`,
        [companyId, conversation.full_name, phoneNumber],
      );
      customer = created.rows[0];
    }

    await client.query(
      `INSERT INTO telegram_bot_telegramcustomerlink
         (company_id, connection_id, customer_id, telegram_user_id, chat_id,
          username, phone_number, created_at, updated_at)
       VALUES ($1, NULL, $2, $3, $4, $5, $6, NOW(), NOW())`,
      [companyId, customer.id, userId, chatId, username, phoneNumber],
    );
    await client.query(
      `DELETE FROM telegram_bot_telegramconversation
        WHERE company_id = $1 AND telegram_user_id = $2`,
      [companyId, userId],
    );
    await recordEvent(
      client,
      companyId,
      'registration_completed',
      'success',
      { matched_existing: matchedExisting },
    );

    return {
      companyId,
      companyName: conversation.company_name,
      customerId: customer.id,
      customerName: customer.name,
      phoneNumber,
      alreadyLinked: false,
    };
  });
}

async function processContact(
  userId: string,
  chatId: string,
  username: string,
  contact: TelegramContact | undefined,
): Promise<void> {
  if (!contact || String(contact.user_id ?? '') !== userId) {
    await recordConversationEvent(
      userId,
      'registration_contact_rejected',
      'rejected',
      { reason: 'contact_not_owned' },
    );
    await sendTelegramMessage(
      requiredEnv('TELEGRAM_BOT_TOKEN'),
      chatId,
      'Iltimos, faqat o‘zingizning Telegram kontakt ulashish tugmasidan foydalaning.',
      CONTACT_KEYBOARD,
    );
    return;
  }

  const phoneNumber = normalizeUzPhone(contact.phone_number);
  if (!phoneNumber) {
    await recordConversationEvent(
      userId,
      'registration_contact_rejected',
      'rejected',
      { reason: 'invalid_phone' },
    );
    await sendTelegramMessage(
      requiredEnv('TELEGRAM_BOT_TOKEN'),
      chatId,
      'O‘zbekiston telefon raqami aniqlanmadi. Kontakt ulashishni qayta urinib ko‘ring.',
      CONTACT_KEYBOARD,
    );
    return;
  }

  let result: RegistrationResult | 'ambiguous' | 'duplicate' | 'incomplete';
  try {
    result = await registerCustomer(userId, chatId, username, phoneNumber);
  } catch (error) {
    if (isRecord(error) && error.code === '23505') {
      result = 'duplicate';
    } else {
      throw error;
    }
  }

  if (result === 'incomplete') {
    await sendTelegramMessage(
      requiredEnv('TELEGRAM_BOT_TOKEN'),
      chatId,
      'Avval do‘kon taklif havolasini ochib /start yuboring, so‘ng ro‘yxatdan o‘ting.',
    );
    return;
  }
  if (result === 'ambiguous') {
    await sendTelegramMessage(
      requiredEnv('TELEGRAM_BOT_TOKEN'),
      chatId,
      'Bu raqam do‘konda bir nechta mijozga mos keldi. Ma’lumotni aniqlashtirish uchun do‘kon bilan bog‘laning.',
      REMOVE_KEYBOARD,
    );
    return;
  }
  if (result === 'duplicate') {
    await sendTelegramMessage(
      requiredEnv('TELEGRAM_BOT_TOKEN'),
      chatId,
      'Telegram akkaunti yoki telefon raqami boshqa mijozga ulangan. Do‘kon bilan bog‘laning.',
      REMOVE_KEYBOARD,
    );
    return;
  }

  await sendRegistrationSummary(result, chatId);
}

async function sendRegistrationSummary(
  registration: RegistrationResult,
  chatId: string,
): Promise<void> {
  const pool = getPool();
  const client = await pool.connect();
  try {
    const debts = await loadCustomerDebts(
      client,
      registration.companyId,
      registration.customerId,
      registration.phoneNumber,
    );
    const registrationMessage = registration.alreadyLinked
      ? `Siz ${registration.companyName} do‘konida avval ro‘yxatdan o‘tgansiz.`
      : `Ro‘yxatdan o‘tdingiz, ${registration.customerName}.`;
    await sendTelegramMessage(
      requiredEnv('TELEGRAM_BOT_TOKEN'),
      chatId,
      `${registrationMessage}\n${formatRegistrationDebtNotice(debts)}`,
      REMOVE_KEYBOARD,
    );
  } finally {
    client.release();
  }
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
      'Siz hali ro‘yxatdan o‘tmagansiz. Do‘kon taklif havolasidan /start yuboring.',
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
    await startRegistration(userId, chatId, username, command.args[0]);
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
    await sendTelegramMessage(token, chatId, 'Ro‘yxatdan o‘tish bekor qilindi.', REMOVE_KEYBOARD);
    return;
  }

  const conversation = await getPool().query<{
    company_id: string;
    state: string;
  }>(
    `SELECT company_id::text, state
       FROM telegram_bot_telegramconversation
      WHERE telegram_user_id = $1 AND connection_id IS NULL
      ORDER BY updated_at DESC
      LIMIT 2`,
    [userId],
  );

  if (conversation.rows.length !== 1) {
    await sendTelegramMessage(
      token,
      chatId,
      'Botdan foydalanish uchun do‘kon taklif havolasini ochib /start yuboring.',
    );
    return;
  }

  const state = conversation.rows[0].state;
  if (state === 'awaiting_name' && message.text) {
    await processName(userId, chatId, username, message.text);
    return;
  }
  if (state === 'awaiting_contact') {
    await processContact(userId, chatId, username, message.contact);
    return;
  }

  await sendTelegramMessage(
    token,
    chatId,
    'Iltimos, ism-familiyangizni yuboring yoki /cancel bilan bekor qiling.',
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
