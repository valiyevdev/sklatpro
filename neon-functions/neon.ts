import { defineConfig } from '@neon/config/v1';

const cronPathSecret = process.env.TELEGRAM_CRON_PATH_SECRET;

export default defineConfig({
  functions: {
    telegrambot: {
      name: 'SKLAT Pro Telegram bot',
      source: './functions/telegram.ts',
      env: {
        TELEGRAM_BOT_TOKEN: {
          value: process.env.TELEGRAM_BOT_TOKEN,
          required: true,
        },
        TELEGRAM_WEBHOOK_SECRET: {
          value: process.env.TELEGRAM_WEBHOOK_SECRET,
          required: true,
        },
        TELEGRAM_CRON_PATH_SECRET: {
          value: cronPathSecret,
          required: true,
        },
      },
      dev: {
        port: 8787,
      },
    },
  },
  triggers: {
    telegramreminders: {
      type: 'schedule',
      function: 'telegrambot',
      cron: '0 3 * * *',
      functionPath: `/internal/reminders/${cronPathSecret ?? ''}`,
      enabled: false,
    },
  },
});
