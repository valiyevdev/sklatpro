import type { DbClient } from './db.js';
import { phoneDigits } from './phone.js';

export interface DebtItem {
  id: string;
  source: 'sales_debt' | 'finance_customerdebt';
  amount: string;
  dueDate: string;
  label: string;
}

export interface CustomerDebts {
  pos: DebtItem[];
  finance: DebtItem[];
  financeAmbiguous: boolean;
  purchases: PurchaseItem[];
}

export interface LoadCustomerDebtsOptions {
  includePurchases?: boolean;
}

export interface PurchaseItem {
  reference: string;
  date: string;
  productName: string;
  quantity: string;
  total: string;
}

export interface SaleSummary {
  id: string;
  reference: string;
  date: string;
  itemCount: number;
  total: string;
}

export interface SaleReceiptItem {
  productName: string;
  quantity: string;
  total: string;
}

export interface SaleReceiptDetail {
  id: string;
  reference: string;
  date: string;
  total: string;
  items: SaleReceiptItem[];
}

export interface PaginatedResult<T> {
  items: T[];
  page: number;
  totalPages: number;
  totalCount: number;
}

function decimalMinorUnits(value: string): bigint {
  const [wholePart, fractionPart = ''] = value.split('.');
  const sign = wholePart.startsWith('-') ? -1n : 1n;
  const whole = wholePart.replace('-', '');
  const fraction = fractionPart.padEnd(2, '0').slice(0, 2);
  return sign * (BigInt(whole || '0') * 100n + BigInt(fraction || '0'));
}

function minorUnitsDecimal(value: bigint): string {
  const sign = value < 0n ? '-' : '';
  const absolute = value < 0n ? -value : value;
  const whole = absolute / 100n;
  const fraction = String(absolute % 100n).padStart(2, '0');
  return `${sign}${whole}.${fraction}`;
}

function integerUzs(value: string): string {
  const minorUnits = decimalMinorUnits(value);
  if (minorUnits < 0n) {
    return '0 so‘m';
  }
  const rounded = (minorUnits + 50n) / 100n;
  return `${new Intl.NumberFormat('uz-UZ', {
    maximumFractionDigits: 0,
  }).format(rounded).replace(/[\u00a0\u202f]/g, ' ')} so‘m`;
}

function formatDate(value: string): string {
  const [year, month, day] = value.slice(0, 10).split('-');
  return `${day}.${month}.${year}`;
}

function tashkentDate(): string {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: 'Asia/Tashkent',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(new Date());
  const getPart = (type: string) => parts.find((part) => part.type === type)?.value;
  return `${getPart('year')}-${getPart('month')}-${getPart('day')}`;
}

function daysBetween(left: string, right: string): number {
  const leftTime = Date.parse(`${left}T00:00:00Z`);
  const rightTime = Date.parse(`${right}T00:00:00Z`);
  return Math.round((leftTime - rightTime) / 86400000);
}

function debtState(dueDate: string, today: string): string {
  if (dueDate < today) {
    return `🔴 Muddati o‘tgan (${formatDate(dueDate)})`;
  }
  if (dueDate === today) {
    return `🟡 Bugun to‘lanishi kerak (${formatDate(dueDate)})`;
  }
  return `🟢 To‘lov kutilmoqda, muddati: ${formatDate(dueDate)}`;
}

export function paginateItems<T>(
  items: T[],
  requestedPage: number,
  pageSize = 5,
): PaginatedResult<T> {
  const safeSize = Math.max(1, Math.floor(pageSize));
  const totalCount = items.length;
  const totalPages = Math.max(1, Math.ceil(totalCount / safeSize));
  const page = Math.min(Math.max(1, Math.floor(requestedPage) || 1), totalPages);
  const start = (page - 1) * safeSize;
  return {
    items: items.slice(start, start + safeSize),
    page,
    totalPages,
    totalCount,
  };
}

export async function loadCustomerDebts(
  client: DbClient,
  companyId: string,
  customerId: string,
  phoneNumber: string,
  options: LoadCustomerDebtsOptions = {},
): Promise<CustomerDebts> {
  const includePurchases = options.includePurchases ?? true;
  const posResult = await client.query<{
    id: string | number;
    total: string;
    paid: string;
    due_date: string;
    reference: string;
  }>(
    `SELECT d.id, d.total::text, d.paid::text, d.due_date::text, s.reference
       FROM sales_debt d
       JOIN sales_sale s ON s.id = d.sale_id AND s.company_id = d.company_id
      WHERE d.company_id = $1
        AND d.customer_id = $2
        AND d.status <> 'paid'
        AND d.total > d.paid
      ORDER BY d.due_date, d.id`,
    [companyId, customerId],
  );

  const pos = posResult.rows.map((row) => ({
    id: String(row.id),
    source: 'sales_debt' as const,
    amount: minorUnitsDecimal(
      decimalMinorUnits(row.total) - decimalMinorUnits(row.paid),
    ),
    dueDate: row.due_date.slice(0, 10),
    label: row.reference,
  }));

  const digits = phoneDigits(phoneNumber);
  if (!digits) {
    return { pos, finance: [], financeAmbiguous: true, purchases: [] };
  }
  const customerMatches = await client.query<{ id: string | number }>(
    `SELECT id
       FROM sales_customer
      WHERE company_id = $1
        AND regexp_replace(COALESCE(phone, ''), '[^0-9]', '', 'g') = $2
      ORDER BY id
      LIMIT 2`,
    [companyId, digits],
  );

  if (
    customerMatches.rows.length !== 1
    || String(customerMatches.rows[0].id) !== String(customerId)
  ) {
    return { pos, finance: [], financeAmbiguous: true, purchases: [] };
  }

  const financeResult = await client.query<{
    id: string | number;
    debt_amount: string;
    paid_amount: string;
    due_date: string;
    item_description: string;
    customer_name: string;
  }>(
    `SELECT id, debt_amount::text, paid_amount::text, due_date::text,
            item_description, customer_name
       FROM finance_customerdebt
      WHERE company_id = $1
        AND payment_status <> 'paid'
        AND regexp_replace(COALESCE(phone_number, ''), '[^0-9]', '', 'g') = $2
        AND debt_amount > paid_amount
      ORDER BY due_date, id`,
    [companyId, digits],
  );

  const finance = financeResult.rows.map((row) => ({
    id: String(row.id),
    source: 'finance_customerdebt' as const,
    amount: minorUnitsDecimal(
      decimalMinorUnits(row.debt_amount) - decimalMinorUnits(row.paid_amount),
    ),
    dueDate: row.due_date.slice(0, 10),
    label: row.item_description || row.customer_name,
  }));

  if (!includePurchases) {
    return { pos, finance, financeAmbiguous: false, purchases: [] };
  }

  const purchaseResult = await client.query<{
    reference: string;
    date: string;
    product_name: string;
    quantity: number;
    total: string;
  }>(
    `SELECT s.reference, s.created_at::date::text AS date,
            p.name AS product_name, si.quantity::int AS quantity,
            si.total::text AS total
       FROM sales_sale s
       JOIN sales_saleitem si ON si.sale_id = s.id
       JOIN products_product p ON p.id = si.product_id
      WHERE s.company_id = $1
        AND s.customer_id = $2
        AND s.status <> 'cancelled'
        AND s.status <> 'returned'
      ORDER BY s.created_at DESC, s.id DESC, si.id
      LIMIT 10`,
    [companyId, customerId],
  );

  const purchases = purchaseResult.rows.map((row) => ({
    reference: row.reference,
    date: row.date.slice(0, 10),
    productName: row.product_name,
    quantity: String(row.quantity),
    total: row.total,
  }));

  return { pos, finance, financeAmbiguous: false, purchases };
}

export async function loadCustomerSalesPage(
  client: DbClient,
  companyId: string,
  customerId: string,
  requestedPage: number,
  pageSize = 5,
): Promise<PaginatedResult<SaleSummary>> {
  const safeSize = Math.max(1, Math.floor(pageSize));
  const countResult = await client.query<{ total: string }>(
    `SELECT COUNT(*)::text AS total
       FROM sales_sale s
      WHERE s.company_id = $1
        AND s.customer_id = $2
        AND s.status NOT IN ('cancelled', 'returned')`,
    [companyId, customerId],
  );
  const totalCount = Number(countResult.rows[0]?.total ?? '0');
  const totalPages = Math.max(1, Math.ceil(totalCount / safeSize));
  const page = Math.min(Math.max(1, Math.floor(requestedPage) || 1), totalPages);
  const offset = (page - 1) * safeSize;

  const salesResult = await client.query<{
    id: string | number;
    reference: string;
    date: string;
    item_count: string;
    total: string;
  }>(
    `SELECT s.id, s.reference, s.created_at::date::text AS date,
            COUNT(si.id)::text AS item_count,
            s.total::text AS total
       FROM sales_sale s
       LEFT JOIN sales_saleitem si ON si.sale_id = s.id
      WHERE s.company_id = $1
        AND s.customer_id = $2
        AND s.status NOT IN ('cancelled', 'returned')
      GROUP BY s.id, s.reference, s.created_at, s.total
      ORDER BY s.created_at DESC, s.id DESC
      LIMIT $3 OFFSET $4`,
    [companyId, customerId, safeSize, offset],
  );

  return {
    items: salesResult.rows.map((row) => ({
      id: String(row.id),
      reference: row.reference,
      date: row.date.slice(0, 10),
      itemCount: Number(row.item_count),
      total: row.total,
    })),
    page,
    totalPages,
    totalCount,
  };
}

export async function loadLastPurchaseDate(
  client: DbClient,
  companyId: string,
  customerId: string,
): Promise<string | null> {
  const result = await client.query<{ date: string }>(
    `SELECT s.created_at::date::text AS date
       FROM sales_sale s
      WHERE s.company_id = $1
        AND s.customer_id = $2
        AND s.status NOT IN ('cancelled', 'returned')
      ORDER BY s.created_at DESC, s.id DESC
      LIMIT 1`,
    [companyId, customerId],
  );
  return result.rows[0]?.date ? result.rows[0].date.slice(0, 10) : null;
}

export async function loadSaleReceipt(
  client: DbClient,
  companyId: string,
  customerId: string,
  saleId: string,
): Promise<SaleReceiptDetail | null> {
  const saleResult = await client.query<{
    id: string | number;
    reference: string;
    date: string;
    total: string;
  }>(
    `SELECT s.id, s.reference, s.created_at::date::text AS date, s.total::text AS total
       FROM sales_sale s
      WHERE s.company_id = $1
        AND s.customer_id = $2
        AND s.id = $3
        AND s.status NOT IN ('cancelled', 'returned')
      LIMIT 1`,
    [companyId, customerId, saleId],
  );
  const sale = saleResult.rows[0];
  if (!sale) {
    return null;
  }

  const itemsResult = await client.query<{
    product_name: string;
    quantity: number;
    total: string;
  }>(
    `SELECT p.name AS product_name, si.quantity::int AS quantity, si.total::text AS total
       FROM sales_saleitem si
       JOIN products_product p ON p.id = si.product_id
      WHERE si.sale_id = $1
      ORDER BY si.id`,
    [sale.id],
  );

  return {
    id: String(sale.id),
    reference: sale.reference,
    date: sale.date.slice(0, 10),
    total: sale.total,
    items: itemsResult.rows.map((row) => ({
      productName: row.product_name,
      quantity: String(row.quantity),
      total: row.total,
    })),
  };
}

export function escapeHtml(value: string): string {
  return value
    .replace(/[\r\n]+/g, ' ')
    .replace(/['’]/g, '‘')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

export function capitalizeFirst(value: string): string {
  const characters = [...value];
  if (!characters.length) {
    return value;
  }
  characters[0] = characters[0].toLocaleUpperCase('uz-UZ');
  return characters.join('');
}

function debtSection(
  title: string,
  debts: DebtItem[],
  today: string,
): string[] {
  const lines = [title];
  if (!debts.length) {
    lines.push('Faol qarzdorlik yo‘q');
    return lines;
  }

  const debtLines = debts.slice(0, 18).map((debt) => [
    `• ${escapeHtml(capitalizeFirst(debt.label))}: ${integerUzs(debt.amount)}`,
    debtState(debt.dueDate, today),
  ].join('\n'));
  lines.push(debtLines.join('\n\n'));
  if (debts.length > 18) {
    lines.push(`Yana ${debts.length - 18} ta qarz.`);
  }
  return lines;
}

function closeOpenSimpleTags(html: string): string {
  const stack: string[] = [];
  const tagRegex = /<\/?(b|i)>/gi;
  let match: RegExpExecArray | null;
  while ((match = tagRegex.exec(html)) !== null) {
    const isClose = match[0].startsWith('</');
    const tag = match[1].toLowerCase();
    if (!isClose) {
      stack.push(tag);
    } else {
      const idx = stack.lastIndexOf(tag);
      if (idx !== -1) {
        stack.splice(idx, 1);
      }
    }
  }
  return stack.reverse().map((tag) => `</${tag}>`).join('');
}

export function limitMessage(value: string, maxLength = 3900): string {
  if (value.length <= maxLength) {
    return value;
  }

  const suffix = '\n...';
  const budget = Math.max(0, maxLength - suffix.length);
  const blocks = value.split('\n\n');
  const kept: string[] = [];
  let length = 0;

  for (const block of blocks) {
    const nextLength = kept.length === 0 ? block.length : length + 2 + block.length;
    if (nextLength <= budget) {
      kept.push(block);
      length = nextLength;
    } else {
      break;
    }
  }

  if (kept.length > 0) {
    const joined = kept.join('\n\n');
    const closing = closeOpenSimpleTags(joined);
    if (joined.length + closing.length + suffix.length <= maxLength) {
      return `${joined}${closing}${suffix}`;
    }
  }

  // Fallback for a single oversized block: never split inside a <...> tag.
  let safeCut = value.slice(0, Math.max(0, budget - 16));
  const lastLt = safeCut.lastIndexOf('<');
  const lastGt = safeCut.lastIndexOf('>');
  if (lastLt > lastGt) {
    safeCut = safeCut.slice(0, lastLt);
  }
  const lastNewline = safeCut.lastIndexOf('\n');
  if (lastNewline > 0) {
    safeCut = safeCut.slice(0, lastNewline);
  }
  const closing = closeOpenSimpleTags(safeCut);
  return `${safeCut}${closing}${suffix}`;
}

function sumDebtMinor(debts: DebtItem[]): bigint {
  return debts.reduce((sum, debt) => sum + decimalMinorUnits(debt.amount), 0n);
}

export function formatOverviewView(
  companyName: string,
  customerName: string,
  debts: CustomerDebts,
  lastPurchaseDate: string | null,
): string {
  const today = tashkentDate();
  const posTotal = sumDebtMinor(debts.pos);
  const financeTotal = sumDebtMinor(debts.finance);
  const grandTotal = posTotal + financeTotal;
  const activeDebts = [...debts.pos, ...debts.finance];
  const overdueCount = activeDebts.filter((debt) => debt.dueDate < today).length;
  const dueTodayCount = activeDebts.filter((debt) => debt.dueDate === today).length;

  const lines = [
    `📊 <b>Umumiy holat</b>`,
    `🏪 Do‘kon: <b>${escapeHtml(companyName)}</b>`,
    `👤 Mijoz: <b>${escapeHtml(customerName)}</b>`,
  ];

  const summaryLines = [
    `🛒 POS qarzlari: <b>${debts.pos.length} ta</b> — <b>${integerUzs(minorUnitsDecimal(posTotal))}</b>`,
    debts.financeAmbiguous
      ? '💳 Moliya qarzlari: <i>telefon bo‘yicha aniq bog‘lanmadi</i>'
      : `💳 Moliya qarzlari: <b>${debts.finance.length} ta</b> — <b>${integerUzs(minorUnitsDecimal(financeTotal))}</b>`,
  ];

  const alerts: string[] = [];
  if (overdueCount > 0) {
    alerts.push(`🔴 Muddati o‘tgan: <b>${overdueCount} ta</b>`);
  }
  if (dueTodayCount > 0) {
    alerts.push(`🟡 Bugun to‘lanadigan: <b>${dueTodayCount} ta</b>`);
  }

  const totalBlock = grandTotal > 0n
    ? `💰 <b>Jami qarzdorlik: ${integerUzs(minorUnitsDecimal(grandTotal))}</b>`
    : '✅ Faol qarzdorlik yo‘q';

  const footer = lastPurchaseDate
    ? `🛍 Oxirgi xarid sanasi: <i>${formatDate(lastPurchaseDate)}</i>`
    : '🛍 Oxirgi xarid sanasi: <i>mavjud emas</i>';

  const sections = [
    lines.join('\n'),
    summaryLines.join('\n'),
    ...(alerts.length ? [alerts.join('\n')] : []),
    totalBlock,
    footer,
  ];
  return limitMessage(sections.join('\n\n'));
}

export function formatDebtListView(
  companyName: string,
  customerName: string,
  kind: 'pos' | 'finance',
  debts: DebtItem[],
  requestedPage: number,
  pageSize = 5,
  financeAmbiguous = false,
): { text: string; page: number; totalPages: number } {
  const today = tashkentDate();
  const title = kind === 'pos' ? '🛒 <b>Savdo qarzlari (POS)</b>' : '💳 <b>Moliyaviy qarzlar</b>';
  const header = [
    title,
    `🏪 Do‘kon: <b>${escapeHtml(companyName)}</b>`,
    `👤 Mijoz: <b>${escapeHtml(customerName)}</b>`,
  ].join('\n');

  if (kind === 'finance' && financeAmbiguous) {
    return {
      text: limitMessage(`${header}\n\nTelefon bo‘yicha aniq bog‘lanmadi; summa ko‘rsatilmaydi.`),
      page: 1,
      totalPages: 1,
    };
  }

  const paged = paginateItems(debts, requestedPage, pageSize);
  if (!paged.totalCount) {
    return {
      text: limitMessage(`${header}\n\n✅ Faol qarzdorlik yo‘q`),
      page: 1,
      totalPages: 1,
    };
  }

  const totalMinor = sumDebtMinor(debts);
  const debtBlocks = paged.items.map((debt) => [
    `• <b>${escapeHtml(capitalizeFirst(debt.label))}</b>: ${integerUzs(debt.amount)}`,
    debtState(debt.dueDate, today),
  ].join('\n'));

  const meta = `Jami: <b>${paged.totalCount} ta</b> — <b>${integerUzs(minorUnitsDecimal(totalMinor))}</b>\nSahifa: <i>${paged.page} / ${paged.totalPages}</i>`;
  const text = limitMessage([header, ...debtBlocks, meta].join('\n\n'));
  return { text, page: paged.page, totalPages: paged.totalPages };
}

export function formatPurchasesPageView(
  companyName: string,
  customerName: string,
  salesPage: PaginatedResult<SaleSummary>,
): string {
  const header = [
    '🛍 <b>Oxirgi xaridlar (cheklar)</b>',
    `🏪 Do‘kon: <b>${escapeHtml(companyName)}</b>`,
    `👤 Mijoz: <b>${escapeHtml(customerName)}</b>`,
  ].join('\n');

  if (!salesPage.totalCount) {
    return limitMessage(`${header}\n\nHozircha xaridlar yo‘q`);
  }

  const blocks = salesPage.items.map((sale) => [
    `🧾 <b>${escapeHtml(sale.reference)}</b> — ${formatDate(sale.date)}`,
    `${sale.itemCount} ta mahsulot • <b>${integerUzs(sale.total)}</b>`,
  ].join('\n'));

  const meta = `Jami cheklar: <b>${salesPage.totalCount} ta</b>\nSahifa: <i>${salesPage.page} / ${salesPage.totalPages}</i>\nChek tarkibini ko‘rish uchun pastdagi tugmani tanlang.`;
  return limitMessage([header, ...blocks, meta].join('\n\n'));
}

export function formatReceiptView(
  companyName: string,
  receipt: SaleReceiptDetail,
): string {
  const header = [
    `🧾 <b>Chek tafsiloti: ${escapeHtml(receipt.reference)}</b>`,
    `🏪 Do‘kon: <b>${escapeHtml(companyName)}</b>`,
    `📅 Sana: <i>${formatDate(receipt.date)}</i>`,
  ].join('\n');

  const itemsText = receipt.items.length
    ? receipt.items
      .map(
        (item) => `• ${escapeHtml(capitalizeFirst(item.productName))} — ${escapeHtml(item.quantity)} dona, <b>${integerUzs(item.total)}</b>`,
      )
      .join('\n')
    : 'Mahsulotlar topilmadi.';

  const totalLine = `💰 <b>Jami summa: ${integerUzs(receipt.total)}</b>`;
  return limitMessage([header, itemsText, totalLine].join('\n\n'));
}

export function formatStatus(
  companyName: string,
  customerName: string,
  debts: CustomerDebts,
): string {
  const today = tashkentDate();
  const pos = debtSection('🛒 <b>Savdo qarzlari (POS)</b>', debts.pos, today);
  const finance = debts.financeAmbiguous
    ? ['💳 <b>Moliyaviy qarzlar</b>', 'Telefon bo‘yicha aniq bog‘lanmadi; summa ko‘rsatilmaydi.']
    : debtSection('💳 <b>Moliyaviy qarzlar</b>', debts.finance, today);
  const purchases = debts.purchases.length
    ? [
      '🛍 <b>Oxirgi xaridlar</b>',
      ...debts.purchases.slice(0, 10).map((item) =>
        `• ${escapeHtml(capitalizeFirst(item.productName))} — ${escapeHtml(item.quantity)} dona, ${integerUzs(item.total)}, ${formatDate(item.date)}, chek ${escapeHtml(item.reference)}`,
      ),
    ]
    : ['🛍 <b>Oxirgi xaridlar</b>', 'Hozircha xaridlar yo‘q'];
  const debtTotal = sumDebtMinor([...debts.pos, ...debts.finance]);
  const sections = [
    `🏪 Do‘kon/filial nomi: ${escapeHtml(companyName)}\n👤 Mijoz: ${escapeHtml(customerName)}`,
    pos.join('\n'),
    finance.join('\n'),
    ...(debtTotal > 0n
      ? [`💰 <b>Jami qarzdorlik: ${integerUzs(minorUnitsDecimal(debtTotal))}</b>`]
      : []),
    purchases.join('\n'),
  ];
  return limitMessage(sections.join('\n\n'));
}

export function formatRegistrationDebtNotice(
  debts: CustomerDebts,
): string {
  const posTotal = sumDebtMinor(debts.pos);
  const financeTotal = sumDebtMinor(debts.finance);
  if (posTotal === 0n && financeTotal === 0n) {
    return debts.financeAmbiguous
      ? 'Hozircha POS qarzi topilmadi; moliya qarzi telefon bo‘yicha aniq bog‘lanmadi.'
      : 'Hozircha faol qarzingiz yo‘q.';
  }
  return [
    'Sizda qarzdorlik mavjud:',
    `POS qarzi: ${integerUzs(minorUnitsDecimal(posTotal))}`,
    debts.financeAmbiguous
      ? 'Moliya qarzi: telefon raqami bo‘yicha aniq bog‘lanmadi.'
      : `Moliya qarzi: ${integerUzs(minorUnitsDecimal(financeTotal))}`,
    '/status orqali tafsilotlarni ko‘ring.',
  ].join('\n');
}

export function reminderKey(dueDate: string, today: string): string | null {
  const daysUntilDue = daysBetween(dueDate, today);
  if (daysUntilDue === 1) {
    return 'before_due';
  }
  if (daysUntilDue === 0) {
    return 'due';
  }
  if (daysUntilDue < 0 && Math.abs(daysUntilDue) % 7 === 0) {
    return `overdue_${Math.abs(daysUntilDue) / 7}`;
  }
  return null;
}

export function currentTashkentDate(): string {
  return tashkentDate();
}

export function formatReminder(
  companyName: string,
  debt: DebtItem,
  key: string,
  today?: string,
): string {
  const debtType = debt.source === 'sales_debt' ? 'POS qarzi' : 'Moliya qarzi';
  const safeCompany = escapeHtml(companyName);
  const safeLabel = escapeHtml(capitalizeFirst(debt.label));
  const amount = integerUzs(debt.amount);
  const formattedDate = formatDate(debt.dueDate);

  if (key === 'before_due') {
    return [
      '⏰ <b>To‘lov eslatmasi</b>',
      `🏪 Do‘kon: <b>${safeCompany}</b>`,
      `🧾 ${debtType}: <b>${safeLabel}</b>`,
      `💰 Qoldiq: <b>${amount}</b>`,
      `📅 Muddat: <i>${formattedDate} (ertaga)</i>`,
    ].join('\n');
  }

  if (key === 'due') {
    return [
      '🟡 <b>Bugun to‘lov muddati</b>',
      `🏪 Do‘kon: <b>${safeCompany}</b>`,
      `🧾 ${debtType}: <b>${safeLabel}</b>`,
      `💰 Qoldiq: <b>${amount}</b>`,
      `📅 Muddat: <i>${formattedDate} (bugun)</i>`,
      'Iltimos, bugun to‘lovni amalga oshiring.',
    ].join('\n');
  }

  const overdueDays = today ? Math.max(0, daysBetween(today, debt.dueDate)) : null;
  const overdueSuffix = overdueDays !== null ? `${overdueDays} kun kechikkan` : 'muddati o‘tgan';
  return [
    '🔴 <b>To‘lov muddati o‘tgan</b>',
    `🏪 Do‘kon: <b>${safeCompany}</b>`,
    `🧾 ${debtType}: <b>${safeLabel}</b>`,
    `💰 Qoldiq: <b>${amount}</b>`,
    `📅 Muddat: <i>${formattedDate} (${overdueSuffix})</i>`,
  ].join('\n');
}
