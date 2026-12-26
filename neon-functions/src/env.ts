export function requiredEnv(name: string): string {
  const value = process.env[name]?.trim();
  if (!value) {
    throw new Error(`${name} is required.`);
  }
  return value;
}

export function getOptionalEnv(name: string): string {
  return process.env[name]?.trim() ?? '';
}

export function getCronPath(): string {
  return `/internal/reminders/${requiredEnv('TELEGRAM_CRON_PATH_SECRET')}`;
}

export function getCronSecret(): string {
  return getOptionalEnv('CRON_SECRET');
}

export interface EnvAdminConfig {
  chatId: string;
  userIds: string[];
}

export function getEnvAdminConfig(): EnvAdminConfig | null {
  const chatId = getOptionalEnv('TELEGRAM_ADMIN_CHAT_ID');
  if (!chatId) {
    return null;
  }
  const userIds = getOptionalEnv('TELEGRAM_ADMIN_USER_IDS')
    .split(',')
    .map((id) => id.trim())
    .filter((id) => /^\d+$/.test(id));
  return { chatId, userIds };
}
