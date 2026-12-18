const required = [
  'TELEGRAM_BOT_TOKEN',
  'TELEGRAM_WEBHOOK_SECRET',
  'TELEGRAM_WEBHOOK_URL',
];
const missing = required.filter((name) => !process.env[name]?.trim());

if (missing.length) {
  throw new Error(`Missing required local environment values: ${missing.join(', ')}`);
}

if (!/^\d+:[A-Za-z0-9_-]+$/.test(process.env.TELEGRAM_BOT_TOKEN)) {
  throw new Error('TELEGRAM_BOT_TOKEN does not match the BotFather token format.');
}

const webhookUrl = new URL(process.env.TELEGRAM_WEBHOOK_URL);
if (webhookUrl.protocol !== 'https:' || !webhookUrl.pathname.endsWith('/api/webhook')) {
  throw new Error('TELEGRAM_WEBHOOK_URL must be HTTPS and end with /api/webhook.');
}

const secret = process.env.TELEGRAM_WEBHOOK_SECRET;
if (!/^[A-Za-z0-9_-]{1,256}$/.test(secret)) {
  throw new Error('TELEGRAM_WEBHOOK_SECRET has invalid characters or length.');
}

async function telegramCall(method, body) {
  const url = `https://api.telegram.org/bot${process.env.TELEGRAM_BOT_TOKEN}/${method}`;
  let response;
  try {
    response = await fetch(url, {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(15000),
    });
  } catch {
    throw new Error(`Telegram ${method} request failed.`);
  }

  let result;
  try {
    result = await response.json();
  } catch {
    throw new Error(`Telegram ${method} returned invalid JSON (HTTP ${response.status}).`);
  }

  if (!response.ok || result.ok !== true) {
    throw new Error(`Telegram ${method} failed (HTTP ${response.status}).`);
  }
}

await telegramCall('setWebhook', {
  url: process.env.TELEGRAM_WEBHOOK_URL,
  secret_token: secret,
  allowed_updates: ['message'],
});
await telegramCall('setMyCommands', {
  commands: [
    { command: 'start', description: 'Ro‘yxatdan o‘tish' },
    { command: 'status', description: 'Qarz holatini ko‘rish' },
    { command: 'cancel', description: 'Ro‘yxatdan o‘tishni bekor qilish' },
  ],
});

console.log('Telegram webhook and command menu configured.');
