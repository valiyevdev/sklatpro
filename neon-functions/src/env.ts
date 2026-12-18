export function requiredEnv(name: string): string {
  const value = process.env[name]?.trim();
  if (!value) {
    throw new Error(`${name} is required.`);
  }
  return value;
}

export function getCronPath(): string {
  return `/internal/reminders/${requiredEnv('TELEGRAM_CRON_PATH_SECRET')}`;
}
