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

export interface PurchaseItem {
  reference: string;
  date: string;
  productName: string;
  quantity: string;
  total: string;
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
  return dueDate < today ? 'muddati o‘tgan' : 'to‘lov kutilmoqda';
}

export async function loadCustomerDebts(
  client: DbClient,
  companyId: string,
  customerId: string,
  phoneNumber: string,
): Promise<CustomerDebts> {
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

function sourceLines(
  title: string,
  debts: DebtItem[],
  today: string,
): string[] {
  const lines = [title];
  const totalMinorUnits = debts.reduce(
    (sum, debt) => sum + decimalMinorUnits(debt.amount),
    0n,
  );
  if (!debts.length) {
    lines.push('Faol qarz yo‘q.');
  } else {
    for (const debt of debts.slice(0, 18)) {
      lines.push(
        `• ${debt.label}: ${integerUzs(debt.amount)}, ${debtState(debt.dueDate, today)}, muddat ${formatDate(debt.dueDate)}`,
      );
    }
    if (debts.length > 18) {
      lines.push(`Yana ${debts.length - 18} ta qarz.`);
    }
    lines.push(`Jami: ${integerUzs(minorUnitsDecimal(totalMinorUnits))}`);
  }
  return lines;
}

function limitMessage(value: string): string {
  if (value.length <= 3900) {
    return value;
  }
  return `${value.slice(0, 3870)}\n...`;
}

export function formatStatus(
  companyName: string,
  customerName: string,
  debts: CustomerDebts,
): string {
  const today = tashkentDate();
  const pos = sourceLines('POS qarzlari:', debts.pos, today);
  const finance = debts.financeAmbiguous
    ? ['Moliya qarzlari:', 'Telefon bo‘yicha aniq bog‘lanmadi; summa ko‘rsatilmaydi.']
    : sourceLines('Moliya qarzlari:', debts.finance, today);
  const purchases = debts.purchases.length
    ? [
        'Oxirgi xaridlar:',
        ...debts.purchases.slice(0, 10).map((item) =>
          `• ${item.productName} — ${item.quantity} dona, ${integerUzs(item.total)}, ${formatDate(item.date)}, chek ${item.reference}`,
        ),
      ]
    : ['Oxirgi xaridlar:', 'Hali sotuv mavjud emas.'];
  const lines = [
    companyName,
    `Mijoz: ${customerName}`,
    '',
    ...pos,
    '',
    ...finance,
    '',
    ...purchases,
  ];
  return limitMessage(lines.join('\n'));
}

export function formatRegistrationDebtNotice(
  debts: CustomerDebts,
): string {
  const posTotal = debts.pos.reduce(
    (sum, debt) => sum + decimalMinorUnits(debt.amount),
    0n,
  );
  const financeTotal = debts.finance.reduce(
    (sum, debt) => sum + decimalMinorUnits(debt.amount),
    0n,
  );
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

export function formatReminder(debt: DebtItem, key: string): string {
  const lead = key === 'before_due'
    ? 'To‘lov muddati ertaga.'
    : key === 'due'
      ? 'Qarz to‘lov muddatingiz bugun tugaydi.'
      : 'Qarz to‘lov muddati o‘tib ketgan.';
  return [
    lead,
    ...(key === 'due' ? ['Iltimos, bugun to‘lovni amalga oshiring.'] : []),
    `Qarz: ${debt.label}`,
    `Qoldiq: ${integerUzs(debt.amount)}`,
    `Muddat: ${formatDate(debt.dueDate)}`,
  ].join('\n');
}
