import { createHash, timingSafeEqual } from 'node:crypto';

import {
  currentTashkentDate,
  escapeHtml,
  formatDebtListView,
  formatOverviewView,
  formatPurchasesPageView,
  formatReceiptView,
  formatReminder,
  loadCustomerDebts,
  loadCustomerSalesPage,
  loadLastPurchaseDate,
  loadSaleReceipt,
  reminderKey,
} from '../src/debts.js';
import { getPool, inTransaction } from '../src/db.js';
import { getCronPath, getCronSecret, getEnvAdminConfig, requiredEnv } from '../src/env.js';
import { normalizeUzPhone, phoneDigits } from '../src/phone.js';
import {
  answerCallbackQuery,
  editMessageText,
  getChatMember,
  getMe,
  sendTelegramMessage,
  TelegramApiError,
} from '../src/telegram-api.js';
import type { DbClient } from '../src/db.js';
import type { DebtItem, SaleSummary } from '../src/debts.js';

interface TelegramUser {
  id: number;
  is_bot?: boolean;
  username?: string;
}

interface TelegramContact {
  phone_number: string;
  user_id?: number;
}

interface TelegramChat {
  id: number;
  type: string;
}

interface TelegramMessage {
  message_id?: number;
  text?: string;
  from?: TelegramUser;
  chat?: TelegramChat;
  contact?: TelegramContact;
  reply_markup?: {
    inline_keyboard?: unknown[][];
  };
  forward_origin?: unknown;
  forward_from?: unknown;
  forward_date?: number;
}

interface TelegramCallbackQuery {
  id: string;
  from?: TelegramUser;
  message?: TelegramMessage;
  data?: string;
}

interface TelegramUpdate {
  message?: TelegramMessage;
  callback_query?: TelegramCallbackQuery;
}

interface CompanyLink {
  company_id: string;
  company_name: string;
  customer_id: string;
  customer_name: string;
  chat_id: string;
  phone_number: string;
  customer_phone: string;
}

interface AdminTarget {
  chatId: string;
}

type EventOutcome = 'success' | 'rejected' | 'failed' | 'partial';
type EventMetadata = Record<string, string | number | boolean>;

const MAX_WEBHOOK_BYTES = 1024 * 1024;
const ALT_PHONE_MAX_PER_HOUR = 3;
const ALT_PHONE_NEUTRAL_REPLY =
  'So‘rovingiz qabul qilindi. Agar raqam bazada mavjud bo‘lsa, do‘kon admini tekshirib tasdiqlaydi.';
const ALT_PHONE_CALLBACK = 'alt_phone_start';

const CONTACT_KEYBOARD = {
  keyboard: [[{
    text: 'Telefon raqamimni ulashish',
    request_contact: true,
  }]],
  resize_keyboard: true,
  one_time_keyboard: true,
};

const ALT_PHONE_INLINE_KEYBOARD = {
  inline_keyboard: [[{
    text: 'Boshqa raqam bilan ulanish',
    callback_data: ALT_PHONE_CALLBACK,
  }]],
};

const REMOVE_KEYBOARD = { remove_keyboard: true };
const EMPTY_INLINE_KEYBOARD = { inline_keyboard: [] };
const PAGE_SIZE = 5;

export type StatusTab = 'ov' | 'pos' | 'fin' | 'pur';

interface InlineButton {
  text: string;
  callback_data: string;
}

function assertCallbackData(data: string): string {
  if (Buffer.byteLength(data, 'utf8') > 64) {
    throw new Error('Telegram callback_data exceeds 64 UTF-8 bytes.');
  }
  return data;
}

export function buildStatusCallbackData(
  companyId: string,
  tab: StatusTab,
  page = 1,
): string {
  const safePage = Math.max(1, Math.floor(page) || 1);
  return assertCallbackData(`st:${companyId}:${tab}:${safePage}`);
}

export function buildReceiptCallbackData(
  companyId: string,
  saleId: string,
  returnPage = 1,
): string {
  const safePage = Math.max(1, Math.floor(returnPage) || 1);
  const full = `rc:${companyId}:${saleId}:${safePage}`;
  if (Buffer.byteLength(full, 'utf8') <= 64) {
    return full;
  }
  return assertCallbackData(`rc:${saleId}:${safePage}`);
}

function buildReminderKeyboard(
  companyId: string,
  debtSource: DebtItem['source'],
): { inline_keyboard: InlineButton[][] } {
  const sectionTab: StatusTab = debtSource === 'sales_debt' ? 'pos' : 'fin';
  const sectionLabel = debtSource === 'sales_debt' ? '🛒 POS qarzlari' : '💳 Moliya qarzlari';
  return {
    inline_keyboard: [[
      { text: '📊 Batafsil holat', callback_data: buildStatusCallbackData(companyId, 'ov', 1) },
      { text: sectionLabel, callback_data: buildStatusCallbackData(companyId, sectionTab, 1) },
    ]],
  };
}

function buildMenuRows(
  companyId: string,
  activeTab: StatusTab,
  refreshPage = 1,
): InlineButton[][] {
  const label = (tab: StatusTab, text: string) => (activeTab === tab ? `• ${text}` : text);
  return [
    [
      { text: label('ov', '📊 Umumiy'), callback_data: buildStatusCallbackData(companyId, 'ov', 1) },
      { text: label('pos', '🛒 POS'), callback_data: buildStatusCallbackData(companyId, 'pos', 1) },
      { text: label('fin', '💳 Moliya'), callback_data: buildStatusCallbackData(companyId, 'fin', 1) },
    ],
    [
      { text: label('pur', '🛍 Xaridlar'), callback_data: buildStatusCallbackData(companyId, 'pur', 1) },
      { text: '🔄 Yangilash', callback_data: buildStatusCallbackData(companyId, activeTab, refreshPage) },
    ],
  ];
}

function buildStatusKeyboard(
  companyId: string,
  activeTab: StatusTab,
  page: number,
  totalPages: number,
  sales?: SaleSummary[],
): { inline_keyboard: InlineButton[][] } {
  const rows: InlineButton[][] = [];

  if (activeTab === 'pur' && sales && sales.length > 0) {
    for (let i = 0; i < sales.length; i += 2) {
      const pair = sales.slice(i, i + 2).map((sale) => ({
        text: `🧾 ${sale.reference.slice(0, 24)}`,
        callback_data: buildReceiptCallbackData(companyId, sale.id, page),
      }));
      rows.push(pair);
    }
  }

  if (totalPages > 1) {
    const prevPage = Math.max(1, page - 1);
    const nextPage = Math.min(totalPages, page + 1);
    rows.push([
      { text: '⬅️ Oldingi', callback_data: buildStatusCallbackData(companyId, activeTab, prevPage) },
      { text: `${page} / ${totalPages}`, callback_data: assertCallbackData(`pg:${page}:${totalPages}`) },
      { text: 'Keyingi ➡️', callback_data: buildStatusCallbackData(companyId, activeTab, nextPage) },
    ]);
  }

  rows.push(...buildMenuRows(companyId, activeTab, page));
  return { inline_keyboard: rows };
}

function buildReceiptKeyboard(
  companyId: string,
  returnPage: number,
): { inline_keyboard: InlineButton[][] } {
  return {
    inline_keyboard: [
      [{ text: '⬅️ Xaridlarga qaytish', callback_data: buildStatusCallbackData(companyId, 'pur', returnPage) }],
      ...buildMenuRows(companyId, 'pur', returnPage),
    ],
  };
}

function isReminderMessage(message: TelegramMessage | undefined): boolean {
  const rows = message?.reply_markup?.inline_keyboard;
  return Array.isArray(rows) && rows.length === 1;
}

async function renderStatusTab(
  client: DbClient,
  link: CompanyLink,
  tab: StatusTab,
  requestedPage: number,
): Promise<{ text: string; replyMarkup: { inline_keyboard: InlineButton[][] } }> {
  if (tab === 'pur') {
    const salesPage = await loadCustomerSalesPage(
      client,
      link.company_id,
      link.customer_id,
      requestedPage,
      PAGE_SIZE,
    );
    return {
      text: formatPurchasesPageView(link.company_name, link.customer_name, salesPage),
      replyMarkup: buildStatusKeyboard(
        link.company_id,
        'pur',
        salesPage.page,
        salesPage.totalPages,
        salesPage.items,
      ),
    };
  }

  const debts = await loadCustomerDebts(
    client,
    link.company_id,
    link.customer_id,
    link.customer_phone,
    { includePurchases: false },
  );

  if (tab === 'ov') {
    const lastPurchaseDate = await loadLastPurchaseDate(
      client,
      link.company_id,
      link.customer_id,
    );
    return {
      text: formatOverviewView(
        link.company_name,
        link.customer_name,
        debts,
        lastPurchaseDate,
      ),
      replyMarkup: buildStatusKeyboard(link.company_id, 'ov', 1, 1),
    };
  }

  const listView = formatDebtListView(
    link.company_name,
    link.customer_name,
    tab === 'pos' ? 'pos' : 'finance',
    tab === 'pos' ? debts.pos : debts.finance,
    requestedPage,
    PAGE_SIZE,
    debts.financeAmbiguous,
  );
  return {
    text: listView.text,
    replyMarkup: buildStatusKeyboard(
      link.company_id,
      tab,
      listView.page,
      listView.totalPages,
    ),
  };
}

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
    'request_id',
    'is_group',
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
  const entry: Record<string, string> = { event, outcome: 'failed', errorType };
  if (isRecord(error)) {
    if (typeof error.code === 'string' && error.code.length <= 16) {
      entry.pgCode = error.code;
    }
    if (typeof error.table === 'string' && error.table.length <= 64) {
      entry.pgTable = error.table;
    }
    if (typeof error.column === 'string' && error.column.length <= 64) {
      entry.pgColumn = error.column;
    }
    if (typeof error.constraint === 'string' && error.constraint.length <= 64) {
      entry.pgConstraint = error.constraint;
    }
  }
  console.error(JSON.stringify(entry));
}

export function equalSecret(expected: string, received: string | null): boolean {
  if (!expected || !received) {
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

function isForwardedMessage(message: TelegramMessage): boolean {
  return (
    message.forward_origin !== undefined
    || message.forward_from !== undefined
    || message.forward_date !== undefined
  );
}

function sha256Hex(value: string): string {
  return createHash('sha256').update(value, 'utf8').digest('hex');
}

async function acquireAdvisoryLocks(client: DbClient, keys: string[]): Promise<void> {
  const sorted = [...new Set(keys)].sort();
  for (const key of sorted) {
    await client.query('SELECT pg_advisory_xact_lock(hashtextextended($1::text, 0::bigint))', [key]);
  }
}

async function upsertConversationState(
  userId: string,
  chatId: string,
  username: string,
  state: 'awaiting_contact' | 'awaiting_alt_phone',
  contactPhone?: string,
): Promise<void> {
  await getPool().query(
    `INSERT INTO telegram_bot_telegramconversation
       (company_id, connection_id, telegram_user_id, chat_id, username,
        full_name, contact_phone, state, updated_at)
     VALUES (NULL, NULL, $1, $2, $3, '', $4, $5, NOW())
     ON CONFLICT (telegram_user_id) WHERE connection_id IS NULL
     DO UPDATE SET chat_id = EXCLUDED.chat_id,
                   username = EXCLUDED.username,
                   contact_phone = CASE
                     WHEN EXCLUDED.contact_phone <> '' THEN EXCLUDED.contact_phone
                     ELSE telegram_bot_telegramconversation.contact_phone
                   END,
                   state = EXCLUDED.state,
                   updated_at = NOW()`,
    [userId, chatId, username, contactPhone ?? '', state],
  );
}

async function clearConversationState(userId: string): Promise<string> {
  const result = await getPool().query<{ contact_phone: string }>(
    `DELETE FROM telegram_bot_telegramconversation
      WHERE telegram_user_id = $1 AND connection_id IS NULL
      RETURNING COALESCE(contact_phone, '') AS contact_phone`,
    [userId],
  );
  return result.rows[0]?.contact_phone ?? '';
}

async function getConversationContactPhone(userId: string): Promise<string> {
  const result = await getPool().query<{ contact_phone: string }>(
    `SELECT COALESCE(contact_phone, '') AS contact_phone
       FROM telegram_bot_telegramconversation
      WHERE telegram_user_id = $1 AND connection_id IS NULL
      LIMIT 1`,
    [userId],
  );
  return result.rows[0]?.contact_phone ?? '';
}

async function getAdminTargetsForCompany(companyId: string): Promise<AdminTarget[]> {
  const result = await getPool().query<{ admin_chat_id: string }>(
    `SELECT DISTINCT admin_chat_id
       FROM telegram_bot_telegramadminlink
      WHERE company_id = $1
        AND is_active = TRUE`,
    [companyId],
  );
  const targets = new Set<string>(result.rows.map((row) => row.admin_chat_id));

  const envAdmin = getEnvAdminConfig();
  if (envAdmin && targets.size === 0) {
    targets.add(envAdmin.chatId);
  }
  return [...targets].map((chatId) => ({ chatId }));
}

function isAdminStatus(status: string): boolean {
  return status === 'creator' || status === 'administrator';
}

async function isAuthorizedAdminForCompany(
  token: string,
  companyId: string,
  adminChatId: string,
  chatType: string,
  userId: string,
): Promise<boolean> {
  const directLink = await getPool().query<{ id: string }>(
    `SELECT id::text
       FROM telegram_bot_telegramadminlink
      WHERE company_id = $1
        AND admin_chat_id = $2
        AND telegram_user_id = $3
        AND is_active = TRUE
      LIMIT 1`,
    [companyId, adminChatId, userId],
  );
  if (directLink.rows.length > 0) {
    return true;
  }

  if (chatType === 'group' || chatType === 'supergroup') {
    const groupLink = await getPool().query<{ id: string }>(
      `SELECT id::text
         FROM telegram_bot_telegramadminlink
        WHERE company_id = $1
          AND admin_chat_id = $2
          AND is_group = TRUE
          AND is_active = TRUE
        LIMIT 1`,
      [companyId, adminChatId],
    );
    if (groupLink.rows.length > 0) {
      try {
        const member = await getChatMember(token, adminChatId, userId);
        return isAdminStatus(member.status);
      } catch {
        return false;
      }
    }
  }

  const envAdmin = getEnvAdminConfig();
  if (envAdmin && envAdmin.chatId === adminChatId) {
    if (envAdmin.userIds.length > 0) {
      return envAdmin.userIds.includes(userId);
    }
    if (chatType === 'group' || chatType === 'supergroup') {
      try {
        const member = await getChatMember(token, adminChatId, userId);
        return isAdminStatus(member.status);
      } catch {
        return false;
      }
    }
    return chatType === 'private' && adminChatId === userId;
  }

  return false;
}

async function handleAdminLinkInvite(
  token: string,
  userId: string,
  chatId: string,
  chatType: string,
  rawToken: string | undefined,
): Promise<void> {
  if (!rawToken || !/^[A-Za-z0-9_-]{16,128}$/.test(rawToken)) {
    await sendTelegramMessage(
      token,
      chatId,
      'Admin taklif havolasi noto‘g‘ri yoki muddati o‘tgan.',
    );
    return;
  }

  const isGroup = chatType === 'group' || chatType === 'supergroup';
  if (isGroup) {
    try {
      const [senderMember, botInfo] = await Promise.all([
        getChatMember(token, chatId, userId),
        getMe(token),
      ]);
      if (!isAdminStatus(senderMember.status)) {
        await sendTelegramMessage(
          token,
          chatId,
          'Faqat guruh adminlari ushbu guruhni ulashi mumkin.',
        );
        return;
      }
      const botMember = await getChatMember(token, chatId, String(botInfo.id));
      if (!isAdminStatus(botMember.status)) {
        await sendTelegramMessage(
          token,
          chatId,
          'Avval botni ushbu guruhda admin qilib tayinlang.',
        );
        return;
      }
    } catch {
      await sendTelegramMessage(
        token,
        chatId,
        'Guruh huquqlarini tekshirib bo‘lmadi. Bot guruh admini ekanini tekshiring.',
      );
      return;
    }
  } else if (chatType !== 'private') {
    return;
  }

  const tokenHash = sha256Hex(rawToken);
  const outcome = await inTransaction(async (client): Promise<
    { ok: true; companyName: string } | { ok: false }
  > => {
    await acquireAdvisoryLocks(client, [`tg_admin_inv:${tokenHash}`]);

    const invite = await client.query<{ company_id: string }>(
      `UPDATE telegram_bot_telegramadmininvite
          SET used_at = NOW(),
              used_by_telegram_user_id = $2,
              is_active = FALSE
        WHERE token_hash = $1
          AND is_active = TRUE
          AND used_at IS NULL
          AND expires_at > NOW()
        RETURNING company_id::text`,
      [tokenHash, userId],
    );
    if (!invite.rows.length) {
      return { ok: false };
    }

    const companyId = invite.rows[0].company_id;
    const company = await client.query<{ company_name: string }>(
      `SELECT company_name
         FROM companies
        WHERE id = $1::uuid
          AND is_active = TRUE
        LIMIT 1`,
      [companyId],
    );
    if (!company.rows.length) {
      return { ok: false };
    }

    await client.query(
      `INSERT INTO telegram_bot_telegramadminlink
         (company_id, admin_chat_id, telegram_user_id, is_group, is_active, created_at, updated_at)
       VALUES ($1::uuid, $2, $3, $4, TRUE, NOW(), NOW())
       ON CONFLICT (company_id, admin_chat_id, telegram_user_id)
       DO UPDATE SET is_group = EXCLUDED.is_group,
                     is_active = TRUE,
                     updated_at = NOW()`,
      [companyId, chatId, userId, isGroup],
    );
    await recordEvent(client, companyId, 'admin_linked', 'success', { is_group: isGroup });
    return { ok: true, companyName: company.rows[0].company_name };
  });

  if (!outcome.ok) {
    logRuntimeEvent('telegram_admin_link_rejected', 'rejected');
    await sendTelegramMessage(
      token,
      chatId,
      'Admin taklif havolasi noto‘g‘ri, ishlatilgan yoki muddati o‘tgan.',
    );
    return;
  }

  logRuntimeEvent('telegram_admin_linked', 'success');
  await sendTelegramMessage(
    token,
    chatId,
    `✅ Admin panel ulandi.\n🏪 Do‘kon: <b>${escapeHtml(outcome.companyName)}</b>`,
    undefined,
    'HTML',
  );
}

async function processContact(
  userId: string,
  chatId: string,
  username: string,
  contact: TelegramContact,
  message: TelegramMessage,
): Promise<void> {
  const token = requiredEnv('TELEGRAM_BOT_TOKEN');

  if (isForwardedMessage(message)) {
    logRuntimeEvent('telegram_contact_rejected', 'forwarded');
    await sendTelegramMessage(
      token,
      chatId,
      'Iltimos, o‘zingizning telefon raqamingizni ulashish tugmasidan foydalaning.',
      CONTACT_KEYBOARD,
    );
    return;
  }

  if (
    typeof contact.user_id !== 'number'
    || !Number.isSafeInteger(contact.user_id)
    || String(contact.user_id) !== userId
  ) {
    logRuntimeEvent('telegram_contact_rejected', 'wrong_user');
    await sendTelegramMessage(
      token,
      chatId,
      'Iltimos, o‘zingizning telefon raqamingizni ulashish tugmasidan foydalaning.',
      CONTACT_KEYBOARD,
    );
    return;
  }

  const phoneNumber = normalizeUzPhone(contact.phone_number ?? '');
  const digits = phoneNumber ? phoneNumber.replace(/\D/g, '') : '';
  if (!phoneNumber || !digits) {
    await sendTelegramMessage(
      token,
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
    [digits],
  );

  if (matches.rows.length > 1) {
    await sendTelegramMessage(
      token,
      chatId,
      'Bu telefon raqami bir nechta do‘kon yoki mijozga mos keldi. Xizmat ko‘rsatuvchi do‘kon bilan bog‘laning.',
      REMOVE_KEYBOARD,
    );
    return;
  }
  if (!matches.rows.length) {
    await upsertConversationState(userId, chatId, username, 'awaiting_contact', phoneNumber);
    await sendTelegramMessage(
      token,
      chatId,
      'Bu telefon raqami mijozlar bazasidan topilmadi. Agar do‘konga boshqa raqam bergan bo‘lsangiz, quyidagi tugmani bosing.',
      ALT_PHONE_INLINE_KEYBOARD,
    );
    return;
  }

  const match = matches.rows[0];
  const linkOutcome = await inTransaction(async (client): Promise<
    'linked' | 'customer_taken' | 'user_taken'
  > => {
    await acquireAdvisoryLocks(client, [
      `tg_link_cust:${match.company_id}:${match.customer_id}`,
      `tg_link_user:${match.company_id}:${userId}`,
    ]);

    const existingCustomerLink = await client.query<{ telegram_user_id: string }>(
      `SELECT telegram_user_id
         FROM telegram_bot_telegramcustomerlink
        WHERE company_id = $1
          AND customer_id = $2
          AND telegram_user_id <> $3
        LIMIT 1`,
      [match.company_id, match.customer_id, userId],
    );
    if (existingCustomerLink.rows.length) {
      await recordEvent(client, match.company_id, 'phone_link_conflict', 'rejected', {
        reason: 'customer_already_linked',
      });
      return 'customer_taken';
    }

    const existingUserLink = await client.query<{ customer_id: string }>(
      `SELECT customer_id::text
         FROM telegram_bot_telegramcustomerlink
        WHERE company_id = $1
          AND telegram_user_id = $2
        LIMIT 1`,
      [match.company_id, userId],
    );
    if (
      existingUserLink.rows.length
      && String(existingUserLink.rows[0].customer_id) !== String(match.customer_id)
    ) {
      await recordEvent(client, match.company_id, 'phone_link_conflict', 'rejected', {
        reason: 'user_already_linked_other_customer',
      });
      return 'user_taken';
    }

    await client.query(
      `INSERT INTO telegram_bot_telegramcustomerlink
         (company_id, connection_id, customer_id, telegram_user_id, chat_id,
          username, phone_number, created_at, updated_at)
       VALUES ($1, NULL, $2, $3, $4, $5, $6, NOW(), NOW())
       ON CONFLICT (company_id, telegram_user_id)
       DO UPDATE SET chat_id = EXCLUDED.chat_id,
                     username = EXCLUDED.username,
                     phone_number = EXCLUDED.phone_number,
                     updated_at = NOW()
        WHERE telegram_bot_telegramcustomerlink.customer_id = EXCLUDED.customer_id`,
      [match.company_id, match.customer_id, userId, chatId, username, phoneNumber],
    );
    await recordEvent(client, match.company_id, 'phone_matched', 'success');
    return 'linked';
  });

  if (linkOutcome === 'customer_taken') {
    await sendTelegramMessage(
      token,
      chatId,
      'Bu mijoz allaqachon boshqa Telegram akkauntiga ulangan. Do‘kon bilan bog‘laning.',
      REMOVE_KEYBOARD,
    );
    return;
  }
  if (linkOutcome === 'user_taken') {
    await sendTelegramMessage(
      token,
      chatId,
      'Bu Telegram akkaunti allaqachon boshqa mijozga ulangan. Do‘kon bilan bog‘laning.',
      REMOVE_KEYBOARD,
    );
    return;
  }

  await clearConversationState(userId);
  await sendStatus(userId, chatId);
}

async function processAltPhoneSubmission(
  token: string,
  userId: string,
  chatId: string,
  username: string,
  rawText: string,
): Promise<void> {
  const normalizedPhone = normalizeUzPhone(rawText);
  const digits = normalizedPhone ? phoneDigits(normalizedPhone) : '';
  if (!normalizedPhone || !digits) {
    await sendTelegramMessage(
      token,
      chatId,
      'Telefon raqami noto‘g‘ri formatda. Masalan: +998901234567 ko‘rinishida yuboring yoki /cancel bosing.',
    );
    return;
  }

  const verifiedContactPhone = await getConversationContactPhone(userId);

  const recentCount = await getPool().query<{ total: string }>(
    `SELECT COUNT(*)::text AS total
       FROM telegram_bot_telegramlinkrequest
      WHERE telegram_user_id = $1
        AND created_at > NOW() - INTERVAL '1 hour'`,
    [userId],
  );
  if (Number(recentCount.rows[0]?.total ?? '0') >= ALT_PHONE_MAX_PER_HOUR) {
    logRuntimeEvent('alt_phone_rate_limited', 'rejected');
    await sendTelegramMessage(token, chatId, ALT_PHONE_NEUTRAL_REPLY, REMOVE_KEYBOARD);
    await clearConversationState(userId);
    return;
  }

  const matches = await getPool().query<{
    company_id: string;
    company_name: string;
    customer_id: string;
    customer_name: string;
    customer_phone: string;
  }>(
    `SELECT c.id::text AS company_id, c.company_name,
            s.id::text AS customer_id, s.name AS customer_name,
            COALESCE(s.phone, '') AS customer_phone
       FROM sales_customer s
       JOIN companies c ON c.id = s.company_id
      WHERE c.is_active = TRUE
        AND s.is_active = TRUE
        AND regexp_replace(COALESCE(s.phone, ''), '[^0-9]', '', 'g') = $1
      ORDER BY c.company_name, s.id`,
    [digits],
  );

  const byCompany = new Map<string, typeof matches.rows>();
  for (const row of matches.rows) {
    const list = byCompany.get(row.company_id) ?? [];
    list.push(row);
    byCompany.set(row.company_id, list);
  }

  for (const [companyId, companyMatches] of byCompany) {
    const adminTargets = (await getAdminTargetsForCompany(companyId))
      .filter((target) => target.chatId !== chatId);
    if (!adminTargets.length) {
      logRuntimeEvent('alt_phone_admin_target_missing', 'rejected');
      continue;
    }

    if (companyMatches.length > 1) {
      const warningText = [
        '⚠️ <b>Bir nechta mijoz topildi</b>',
        `🏪 Do‘kon: <b>${escapeHtml(companyMatches[0].company_name)}</b>`,
        `📞 Kiritilgan raqam: ${escapeHtml(normalizedPhone)}`,
        username ? `👤 Telegram: @${escapeHtml(username)}` : '👤 Telegram: @yo‘q',
        verifiedContactPhone ? `📱 Kontakt raqami: ${escapeHtml(verifiedContactPhone)}` : '',
        'Bu raqam bir nechta mijozga mos keldi. Iltimos, qo‘lda tekshiring.',
      ].filter(Boolean).join('\n');

      for (const target of adminTargets) {
        try {
          await sendTelegramMessage(token, target.chatId, warningText, undefined, 'HTML');
        } catch {
          logRuntimeEvent('admin_notification_failed', 'failed');
        }
      }
      continue;
    }

    const match = companyMatches[0];
    const insertResult = await inTransaction(async (client) => {
      const inserted = await client.query<{ id: string }>(
        `INSERT INTO telegram_bot_telegramlinkrequest
           (company_id, customer_id, telegram_user_id, chat_id, username,
            contact_phone, requested_phone, status, expires_at,
            reviewed_by_telegram_user_id, created_at)
         VALUES ($1, $2, $3, $4, $5, $6, $7, 'pending',
                 NOW() + INTERVAL '24 hours', '', NOW())
         ON CONFLICT (company_id, customer_id, telegram_user_id)
           WHERE status = 'pending'
         DO NOTHING
         RETURNING id::text`,
        [
          match.company_id,
          match.customer_id,
          userId,
          chatId,
          username,
          verifiedContactPhone,
          normalizedPhone,
        ],
      );
      if (inserted.rows.length) {
        await recordEvent(client, match.company_id, 'alt_phone_requested', 'success', {
          request_id: inserted.rows[0].id,
        });
      }
      return inserted.rows[0]?.id ?? null;
    });

    if (!insertResult) {
      continue;
    }

    const adminText = [
      '🔔 <b>Yangi ulanish so‘rovi</b>',
      `🏪 Do‘kon: <b>${escapeHtml(match.company_name)}</b>`,
      `👤 Mijoz (baza): ${escapeHtml(match.customer_name)}`,
      `📞 Baza raqami: ${escapeHtml(match.customer_phone || normalizedPhone)}`,
      username ? `💬 Telegram: @${escapeHtml(username)}` : '💬 Telegram: @yo‘q',
      verifiedContactPhone
        ? `📱 Telegram kontakt raqami: ${escapeHtml(verifiedContactPhone)}`
        : '📱 Telegram kontakt raqami: yuborilmagan',
    ].join('\n');

    const approvalMarkup = {
      inline_keyboard: [[
        { text: '✅ Tasdiqlash', callback_data: `apr:${insertResult}` },
        { text: '❌ Rad etish', callback_data: `rej:${insertResult}` },
      ]],
    };

    for (const target of adminTargets) {
      try {
        await sendTelegramMessage(token, target.chatId, adminText, approvalMarkup, 'HTML');
      } catch {
        logRuntimeEvent('admin_notification_failed', 'failed');
      }
    }
  }

  await sendTelegramMessage(token, chatId, ALT_PHONE_NEUTRAL_REPLY, REMOVE_KEYBOARD);
  await clearConversationState(userId);
}

async function processCallbackQuery(callbackQuery: TelegramCallbackQuery): Promise<void> {
  if (
    !callbackQuery.id
    || !callbackQuery.from
    || callbackQuery.from.is_bot === true
  ) {
    return;
  }

  const token = requiredEnv('TELEGRAM_BOT_TOKEN');
  const data = callbackQuery.data ?? '';
  const userId = String(callbackQuery.from.id);
  const chat = callbackQuery.message?.chat;
  const messageId = callbackQuery.message?.message_id;
  const username = (callbackQuery.from.username ?? '').slice(0, 100);

  if (data === ALT_PHONE_CALLBACK) {
    if (!chat || chat.type !== 'private') {
      await answerCallbackQuery(token, callbackQuery.id, 'Faqat shaxsiy chatda ishlaydi.', true);
      return;
    }
    const chatId = String(chat.id);
    await upsertConversationState(userId, chatId, username, 'awaiting_alt_phone');
    await answerCallbackQuery(token, callbackQuery.id);
    await sendTelegramMessage(
      token,
      chatId,
      'Do‘konga bergan telefon raqamingizni yuboring (masalan: +998901234567).\nBekor qilish uchun /cancel bosing.',
      REMOVE_KEYBOARD,
    );
    return;
  }

  const pageMatch = /^pg:(\d+):(\d+)$/.exec(data);
  if (pageMatch) {
    await answerCallbackQuery(
      token,
      callbackQuery.id,
      `Sahifa ${pageMatch[1]}/${pageMatch[2]}`,
    );
    return;
  }

  const statusMatch = /^st:([0-9a-fA-F-]+):(ov|pos|fin|pur):(\d+)$/.exec(data);
  if (statusMatch) {
    if (!chat || chat.type !== 'private' || typeof messageId !== 'number') {
      await answerCallbackQuery(token, callbackQuery.id, 'Ruxsat yo‘q yoki ulanish faol emas.', true);
      return;
    }
    const companyId = statusMatch[1];
    const tab = statusMatch[2] as StatusTab;
    const requestedPage = Number(statusMatch[3]);
    const chatId = String(chat.id);

    const linkResult = await getPool().query<CompanyLink>(
      `SELECT l.company_id::text, c.company_name, l.customer_id::text,
              s.name AS customer_name, l.chat_id, l.phone_number,
              COALESCE(s.phone, '') AS customer_phone
         FROM telegram_bot_telegramcustomerlink l
         JOIN companies c ON c.id = l.company_id
         JOIN sales_customer s ON s.id = l.customer_id
        WHERE l.telegram_user_id = $1
          AND l.company_id = $2
          AND l.connection_id IS NULL
          AND c.is_active = TRUE
          AND s.is_active = TRUE
        LIMIT 1`,
      [userId, companyId],
    );
    const link = linkResult.rows[0];
    if (!link) {
      await answerCallbackQuery(token, callbackQuery.id, 'Ruxsat yo‘q yoki ulanish faol emas.', true);
      return;
    }

    const client = await getPool().connect();
    try {
      const rendered = await renderStatusTab(client, link, tab, requestedPage);
      await recordEvent(client, link.company_id, 'status_requested', 'success', {
        reason: `tab_${tab}`,
      });

      if (isReminderMessage(callbackQuery.message)) {
        await answerCallbackQuery(token, callbackQuery.id);
        await sendTelegramMessage(
          token,
          chatId,
          rendered.text,
          rendered.replyMarkup,
          'HTML',
        );
        return;
      }

      try {
        await editMessageText(
          token,
          chatId,
          messageId,
          rendered.text,
          rendered.replyMarkup,
          'HTML',
        );
        await answerCallbackQuery(token, callbackQuery.id);
      } catch (error) {
        if (error instanceof TelegramApiError && error.reason === 'not_modified') {
          await answerCallbackQuery(token, callbackQuery.id, 'Ma’lumotlar yangilangan.');
          return;
        }
        throw error;
      }
    } finally {
      client.release();
    }
    return;
  }

  const receiptMatchFull = /^rc:([0-9a-fA-F-]+):(\d+):(\d+)$/.exec(data);
  const receiptMatchCompact = receiptMatchFull ? null : /^rc:(\d+):(\d+)$/.exec(data);
  if (receiptMatchFull || receiptMatchCompact) {
    if (!chat || chat.type !== 'private' || typeof messageId !== 'number') {
      await answerCallbackQuery(token, callbackQuery.id, 'Ruxsat yo‘q yoki ulanish faol emas.', true);
      return;
    }
    const companyFilter = receiptMatchFull ? receiptMatchFull[1] : null;
    const saleId = receiptMatchFull ? receiptMatchFull[2] : receiptMatchCompact![1];
    const returnPage = Number(receiptMatchFull ? receiptMatchFull[3] : receiptMatchCompact![2]);
    const chatId = String(chat.id);

    const linkResult = companyFilter
      ? await getPool().query<CompanyLink>(
        `SELECT l.company_id::text, c.company_name, l.customer_id::text,
                s.name AS customer_name, l.chat_id, l.phone_number,
                COALESCE(s.phone, '') AS customer_phone
           FROM telegram_bot_telegramcustomerlink l
           JOIN companies c ON c.id = l.company_id
           JOIN sales_customer s ON s.id = l.customer_id
          WHERE l.telegram_user_id = $1
            AND l.company_id = $2
            AND l.connection_id IS NULL
            AND c.is_active = TRUE
            AND s.is_active = TRUE
          LIMIT 1`,
        [userId, companyFilter],
      )
      : await getPool().query<CompanyLink>(
        `SELECT l.company_id::text, c.company_name, l.customer_id::text,
                s.name AS customer_name, l.chat_id, l.phone_number,
                COALESCE(s.phone, '') AS customer_phone
           FROM telegram_bot_telegramcustomerlink l
           JOIN companies c ON c.id = l.company_id
           JOIN sales_customer s ON s.id = l.customer_id
          WHERE l.telegram_user_id = $1
            AND l.connection_id IS NULL
            AND c.is_active = TRUE
            AND s.is_active = TRUE
          ORDER BY c.company_name`,
        [userId],
      );

    if (!linkResult.rows.length) {
      await answerCallbackQuery(token, callbackQuery.id, 'Ruxsat yo‘q yoki ulanish faol emas.', true);
      return;
    }

    const client = await getPool().connect();
    try {
      let matchedLink: CompanyLink | null = null;
      let receipt = null;
      for (const candidate of linkResult.rows) {
        const found = await loadSaleReceipt(
          client,
          candidate.company_id,
          candidate.customer_id,
          saleId,
        );
        if (found) {
          matchedLink = candidate;
          receipt = found;
          break;
        }
      }

      if (!matchedLink || !receipt) {
        await answerCallbackQuery(token, callbackQuery.id, 'Ruxsat yo‘q yoki chek topilmadi.', true);
        return;
      }

      const text = formatReceiptView(matchedLink.company_name, receipt);
      const replyMarkup = buildReceiptKeyboard(matchedLink.company_id, returnPage);
      try {
        await editMessageText(token, chatId, messageId, text, replyMarkup, 'HTML');
        await answerCallbackQuery(token, callbackQuery.id);
      } catch (error) {
        if (error instanceof TelegramApiError && error.reason === 'not_modified') {
          await answerCallbackQuery(token, callbackQuery.id, 'Ma’lumotlar yangilangan.');
          return;
        }
        throw error;
      }
      await recordEvent(client, matchedLink.company_id, 'status_requested', 'success', {
        reason: 'tab_receipt',
      });
    } finally {
      client.release();
    }
    return;
  }

  const match = /^(apr|rej):(\d+)$/.exec(data);
  if (!match || !chat || typeof messageId !== 'number') {
    await answerCallbackQuery(token, callbackQuery.id);
    return;
  }

  const action = match[1] === 'apr' ? 'approve' : 'reject';
  const requestId = match[2];
  const adminChatId = String(chat.id);

  const reqMeta = await getPool().query<{ company_id: string; telegram_user_id: string }>(
    `SELECT company_id::text, telegram_user_id
       FROM telegram_bot_telegramlinkrequest
      WHERE id = $1
      LIMIT 1`,
    [requestId],
  );
  if (!reqMeta.rows.length) {
    await answerCallbackQuery(token, callbackQuery.id, 'So‘rov topilmadi.', true);
    return;
  }

  if (reqMeta.rows[0].telegram_user_id === userId) {
    logRuntimeEvent('telegram_admin_callback_self_approval_rejected', 'rejected');
    await answerCallbackQuery(
      token,
      callbackQuery.id,
      'Mijoz o‘z so‘rovini tasdiqlay olmaydi.',
      true,
    );
    return;
  }

  const authorized = await isAuthorizedAdminForCompany(
    token,
    reqMeta.rows[0].company_id,
    adminChatId,
    chat.type,
    userId,
  );
  if (!authorized) {
    logRuntimeEvent('telegram_admin_callback_unauthorized', 'rejected');
    await answerCallbackQuery(
      token,
      callbackQuery.id,
      'Sizda bu amalni bajarish huquqi yo‘q.',
      true,
    );
    return;
  }

  type CallbackOutcome =
    | { kind: 'already_handled' }
    | { kind: 'inactive' }
    | { kind: 'customer_taken' }
    | { kind: 'user_taken' }
    | { kind: 'rejected'; customerChatId: string }
    | { kind: 'approved'; customerUserId: string; customerChatId: string };

  const outcome = await inTransaction(async (client): Promise<CallbackOutcome> => {
    await acquireAdvisoryLocks(client, [`tg_req:${requestId}`]);

    const locked = await client.query<{
      id: string;
      company_id: string;
      customer_id: string;
      telegram_user_id: string;
      chat_id: string;
      username: string;
      requested_phone: string;
      status: string;
      is_expired: boolean;
    }>(
      `SELECT id::text, company_id::text, customer_id::text,
              telegram_user_id, chat_id, COALESCE(username, '') AS username,
              requested_phone, status, (expires_at <= NOW()) AS is_expired
         FROM telegram_bot_telegramlinkrequest
        WHERE id = $1
        FOR UPDATE`,
      [requestId],
    );

    const row = locked.rows[0];
    if (!row || row.status !== 'pending') {
      return { kind: 'already_handled' };
    }
    if (row.is_expired) {
      await client.query(
        `UPDATE telegram_bot_telegramlinkrequest
            SET status = 'expired', reviewed_at = NOW()
          WHERE id = $1 AND status = 'pending'`,
        [requestId],
      );
      return { kind: 'already_handled' };
    }

    if (action === 'reject') {
      const updated = await client.query(
        `UPDATE telegram_bot_telegramlinkrequest
            SET status = 'rejected',
                reviewed_by_telegram_user_id = $2,
                reviewed_at = NOW()
          WHERE id = $1
            AND status = 'pending'
            AND expires_at > NOW()`,
        [requestId, userId],
      );
      if (!updated.rowCount) {
        return { kind: 'already_handled' };
      }
      await recordEvent(client, row.company_id, 'alt_phone_rejected', 'rejected', {
        request_id: requestId,
      });
      return { kind: 'rejected', customerChatId: row.chat_id };
    }

    const activeCheck = await client.query<{ customer_phone: string }>(
      `SELECT COALESCE(s.phone, '') AS customer_phone
         FROM sales_customer s
         JOIN companies c ON c.id = s.company_id
        WHERE s.id = $1
          AND s.company_id = $2
          AND c.is_active = TRUE
          AND s.is_active = TRUE
        LIMIT 1`,
      [row.customer_id, row.company_id],
    );
    if (!activeCheck.rows.length) {
      return { kind: 'inactive' };
    }

    await acquireAdvisoryLocks(client, [
      `tg_link_cust:${row.company_id}:${row.customer_id}`,
      `tg_link_user:${row.company_id}:${row.telegram_user_id}`,
    ]);

    const existingCustomerLink = await client.query<{ telegram_user_id: string }>(
      `SELECT telegram_user_id
         FROM telegram_bot_telegramcustomerlink
        WHERE company_id = $1
          AND customer_id = $2
          AND telegram_user_id <> $3
        LIMIT 1`,
      [row.company_id, row.customer_id, row.telegram_user_id],
    );
    if (existingCustomerLink.rows.length) {
      return { kind: 'customer_taken' };
    }

    const existingUserLink = await client.query<{ customer_id: string }>(
      `SELECT customer_id::text
         FROM telegram_bot_telegramcustomerlink
        WHERE company_id = $1
          AND telegram_user_id = $2
        LIMIT 1`,
      [row.company_id, row.telegram_user_id],
    );
    if (
      existingUserLink.rows.length
      && String(existingUserLink.rows[0].customer_id) !== String(row.customer_id)
    ) {
      return { kind: 'user_taken' };
    }

    const updated = await client.query(
      `UPDATE telegram_bot_telegramlinkrequest
          SET status = 'approved',
              reviewed_by_telegram_user_id = $2,
              reviewed_at = NOW()
        WHERE id = $1
          AND status = 'pending'
          AND expires_at > NOW()`,
      [requestId, userId],
    );
    if (!updated.rowCount) {
      return { kind: 'already_handled' };
    }

    // Keep customer DB phone in phone_number for Django services compatibility.
    const dbPhone = normalizeUzPhone(activeCheck.rows[0].customer_phone) ?? row.requested_phone;
    await client.query(
      `INSERT INTO telegram_bot_telegramcustomerlink
         (company_id, connection_id, customer_id, telegram_user_id, chat_id,
          username, phone_number, created_at, updated_at)
       VALUES ($1, NULL, $2, $3, $4, $5, $6, NOW(), NOW())
       ON CONFLICT (company_id, telegram_user_id)
       DO UPDATE SET chat_id = EXCLUDED.chat_id,
                     username = EXCLUDED.username,
                     phone_number = EXCLUDED.phone_number,
                     updated_at = NOW()
        WHERE telegram_bot_telegramcustomerlink.customer_id = EXCLUDED.customer_id`,
      [row.company_id, row.customer_id, row.telegram_user_id, row.chat_id, row.username, dbPhone],
    );
    await recordEvent(client, row.company_id, 'alt_phone_approved', 'success', {
      request_id: requestId,
    });
    return {
      kind: 'approved',
      customerUserId: row.telegram_user_id,
      customerChatId: row.chat_id,
    };
  });

  if (outcome.kind === 'already_handled') {
    await answerCallbackQuery(
      token,
      callbackQuery.id,
      'Allaqachon ko‘rib chiqilgan yoki muddati o‘tgan.',
      true,
    );
    return;
  }
  if (outcome.kind === 'inactive') {
    await answerCallbackQuery(
      token,
      callbackQuery.id,
      'Mijoz yoki do‘kon nofaol holatda.',
      true,
    );
    return;
  }
  if (outcome.kind === 'customer_taken') {
    await answerCallbackQuery(
      token,
      callbackQuery.id,
      'Bu mijoz allaqachon boshqa Telegram akkauntiga ulangan.',
      true,
    );
    return;
  }
  if (outcome.kind === 'user_taken') {
    await answerCallbackQuery(
      token,
      callbackQuery.id,
      'Bu Telegram akkaunti allaqachon boshqa mijozga ulangan.',
      true,
    );
    return;
  }

  const originalText = callbackQuery.message?.text ?? '';
  if (outcome.kind === 'approved') {
    await answerCallbackQuery(token, callbackQuery.id, 'Tasdiqlandi.');
    try {
      await editMessageText(
        token,
        adminChatId,
        messageId,
        `${escapeHtml(originalText)}\n\n✅ Tasdiqlandi`,
        EMPTY_INLINE_KEYBOARD,
        'HTML',
      );
    } catch {
      logRuntimeEvent('admin_message_edit_failed', 'failed');
    }
    try {
      await sendTelegramMessage(
        token,
        outcome.customerChatId,
        '✅ Bog‘lanish so‘rovingiz tasdiqlandi.',
      );
      await sendStatus(outcome.customerUserId, outcome.customerChatId);
    } catch {
      logRuntimeEvent('customer_notify_failed', 'failed');
    }
    return;
  }

  await answerCallbackQuery(token, callbackQuery.id, 'Rad etildi.');
  try {
    await editMessageText(
      token,
      adminChatId,
      messageId,
      `${escapeHtml(originalText)}\n\n❌ Rad etildi`,
      EMPTY_INLINE_KEYBOARD,
      'HTML',
    );
  } catch {
    logRuntimeEvent('admin_message_edit_failed', 'failed');
  }
  try {
    await sendTelegramMessage(
      token,
      outcome.customerChatId,
      'So‘rov rad etildi. Savollar bo‘lsa, do‘kon bilan bog‘laning.',
    );
  } catch {
    logRuntimeEvent('customer_notify_failed', 'failed');
  }
}

async function sendStatus(userId: string, chatId: string): Promise<void> {
  const result = await getPool().query<CompanyLink>(
    `SELECT l.company_id::text, c.company_name, l.customer_id::text,
            s.name AS customer_name, l.chat_id, l.phone_number,
            COALESCE(s.phone, '') AS customer_phone
       FROM telegram_bot_telegramcustomerlink l
       JOIN companies c ON c.id = l.company_id
       JOIN sales_customer s ON s.id = l.customer_id
      WHERE l.telegram_user_id = $1
        AND l.connection_id IS NULL
        AND c.is_active = TRUE
        AND s.is_active = TRUE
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
      const rendered = await renderStatusTab(client, link, 'ov', 1);
      await sendTelegramMessage(
        requiredEnv('TELEGRAM_BOT_TOKEN'),
        chatId,
        rendered.text,
        rendered.replyMarkup,
        'HTML',
      );
      await recordEvent(client, link.company_id, 'status_sent', 'success');
    }
  } finally {
    client.release();
  }
}

async function processMessage(message: TelegramMessage): Promise<void> {
  if (!message.chat || !message.from || message.from.is_bot === true) {
    return;
  }

  const userId = String(message.from.id);
  const chatId = String(message.chat.id);
  const username = (message.from.username ?? '').slice(0, 100);
  const token = requiredEnv('TELEGRAM_BOT_TOKEN');
  const command = message.text ? parseCommand(message.text) : null;

  if (command?.name === 'adminlink') {
    await handleAdminLinkInvite(token, userId, chatId, message.chat.type, command.args[0]);
    return;
  }

  if (message.chat.type !== 'private') {
    return;
  }

  if (command?.name === 'start') {
    const startArg = command.args[0] ?? '';
    if (startArg.startsWith('admin_')) {
      await handleAdminLinkInvite(token, userId, chatId, message.chat.type, startArg.slice(6));
      return;
    }

    const existing = await getPool().query<{ id: string }>(
      `SELECT l.id::text
         FROM telegram_bot_telegramcustomerlink l
         JOIN companies c ON c.id = l.company_id
         JOIN sales_customer s ON s.id = l.customer_id
        WHERE l.telegram_user_id = $1
          AND l.connection_id IS NULL
          AND c.is_active = TRUE
          AND s.is_active = TRUE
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
    await clearConversationState(userId);
    await sendTelegramMessage(token, chatId, 'Telefon tekshiruvi bekor qilindi.', REMOVE_KEYBOARD);
    return;
  }

  if (message.contact) {
    await processContact(userId, chatId, username, message.contact, message);
    return;
  }

  if (message.text) {
    const conv = await getPool().query<{ state: string }>(
      `SELECT state
         FROM telegram_bot_telegramconversation
        WHERE telegram_user_id = $1
          AND connection_id IS NULL
        LIMIT 1`,
      [userId],
    );
    if (conv.rows[0]?.state === 'awaiting_alt_phone') {
      await processAltPhoneSubmission(token, userId, chatId, username, message.text);
      return;
    }
  }

  await sendTelegramMessage(
    token,
    chatId,
    'Telefon raqamingizni ulashish tugmasidan foydalaning.',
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
  errorCode = 'telegram_api_error',
  forceAttempts?: number,
): Promise<void> {
  await getPool().query(
    `UPDATE telegram_bot_telegramreminderlog
        SET status = $2,
            sent_at = CASE WHEN $2 = 'sent' THEN NOW() ELSE sent_at END,
            last_error = $3,
            attempts = CASE WHEN $4::int IS NOT NULL THEN $4::int ELSE attempts END
      WHERE id = $1`,
    [reminderId, succeeded ? 'sent' : 'failed', succeeded ? '' : errorCode, forceAttempts ?? null],
  );
}

async function runReminders(): Promise<{ sent: number; failed: number }> {
  const token = requiredEnv('TELEGRAM_BOT_TOKEN');
  const links = await getPool().query<CompanyLink & { id: string }>(
    `SELECT l.id::text, l.company_id::text, c.company_name,
            l.customer_id::text, s.name AS customer_name, l.chat_id,
            l.phone_number, COALESCE(s.phone, '') AS customer_phone
       FROM telegram_bot_telegramcustomerlink l
       JOIN companies c ON c.id = l.company_id
       JOIN sales_customer s ON s.id = l.customer_id
      WHERE l.connection_id IS NULL
        AND c.is_active = TRUE
        AND s.is_active = TRUE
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
        link.customer_phone,
        { includePurchases: false },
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
            formatReminder(link.company_name, debt, key, today),
            buildReminderKeyboard(link.company_id, debt.source),
            'HTML',
          );
        } catch (error) {
          if (!(error instanceof TelegramApiError)) {
            throw error;
          }
          if (error.reason === 'blocked') {
            await finishReminder(reminderId, false, 'bot_blocked', 3);
            await recordEvent(
              client,
              link.company_id,
              'reminder_failed',
              'failed',
              { debt_source: debt.source, reason: 'bot_blocked' },
            );
          } else {
            await finishReminder(reminderId, false, 'telegram_api_error');
            await recordEvent(
              client,
              link.company_id,
              'reminder_failed',
              'failed',
              { debt_source: debt.source },
            );
          }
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

async function readBoundedBody(
  request: Request,
  maxBytes: number,
): Promise<{ ok: true; text: string } | { ok: false; status: 400 | 413 }> {
  const rawLength = request.headers.get('content-length');
  if (rawLength !== null) {
    if (!/^\d+$/.test(rawLength.trim())) {
      return { ok: false, status: 400 };
    }
    const parsedLength = Number(rawLength.trim());
    if (!Number.isSafeInteger(parsedLength) || parsedLength < 0) {
      return { ok: false, status: 400 };
    }
    if (parsedLength > maxBytes) {
      return { ok: false, status: 413 };
    }
  }

  if (!request.body) {
    return { ok: true, text: '' };
  }

  const reader = request.body.getReader();
  const chunks: Uint8Array[] = [];
  let totalBytes = 0;

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        break;
      }
      if (!value) {
        continue;
      }
      totalBytes += value.byteLength;
      if (totalBytes > maxBytes) {
        await reader.cancel();
        return { ok: false, status: 413 };
      }
      chunks.push(value);
    }
  } catch {
    return { ok: false, status: 400 };
  }

  const combined = new Uint8Array(totalBytes);
  let offset = 0;
  for (const chunk of chunks) {
    combined.set(chunk, offset);
    offset += chunk.byteLength;
  }
  return { ok: true, text: new TextDecoder('utf-8').decode(combined) };
}

function verifyCronSecret(request: Request): boolean {
  const expected = getCronSecret();
  if (!expected) {
    return true;
  }
  const authHeader = request.headers.get('authorization');
  const bearerToken = authHeader?.startsWith('Bearer ')
    ? authHeader.slice(7).trim()
    : null;
  const headerSecret = request.headers.get('x-cron-secret');
  return equalSecret(expected, bearerToken) || equalSecret(expected, headerSecret);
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

  const body = await readBoundedBody(request, MAX_WEBHOOK_BYTES);
  if (!body.ok) {
    return jsonResponse(
      { error: body.status === 413 ? 'payload_too_large' : 'invalid_request' },
      body.status,
    );
  }

  let payload: unknown;
  try {
    payload = JSON.parse(body.text);
  } catch {
    return jsonResponse({ error: 'invalid_json' }, 400);
  }
  if (!isRecord(payload)) {
    return jsonResponse({ ok: true });
  }

  const update = payload as TelegramUpdate;
  try {
    if (isRecord(update.message)) {
      await processMessage(update.message as TelegramMessage);
    } else if (isRecord(update.callback_query)) {
      await processCallbackQuery(update.callback_query as TelegramCallbackQuery);
    } else {
      return jsonResponse({ ok: true });
    }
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
  if (!equalSecret(cronPath, pathname)) {
    return jsonResponse({ error: 'not_found' }, 404);
  }
  if (request.method !== 'POST') {
    return jsonResponse({ error: 'method_not_allowed' }, 405);
  }
  if (!verifyCronSecret(request)) {
    logRuntimeEvent('telegram_cron_rejected', 'invalid_secret');
    return jsonResponse({ error: 'unauthorized' }, 401);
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
