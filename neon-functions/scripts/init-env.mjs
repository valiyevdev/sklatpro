import { randomBytes } from 'node:crypto';
import { readFile, writeFile } from 'node:fs/promises';

const envPath = new URL('../.env.local', import.meta.url);
const examplePath = new URL('../.env.example', import.meta.url);

const envContent = await readFile(examplePath, 'utf8');
const generatedEnv = envContent
  .replace(
    /^TELEGRAM_WEBHOOK_SECRET=$/m,
    `TELEGRAM_WEBHOOK_SECRET=${randomBytes(32).toString('hex')}`,
  )
  .replace(
    /^TELEGRAM_CRON_PATH_SECRET=$/m,
    `TELEGRAM_CRON_PATH_SECRET=${randomBytes(32).toString('hex')}`,
  );
try {
  await writeFile(envPath, generatedEnv, {
    encoding: 'utf8',
    flag: 'wx',
    mode: 0o600,
  });
} catch (error) {
  if (error.code === 'EEXIST') {
    throw new Error('.env.local already exists; it was left unchanged.');
  }
  throw error;
}
console.log('Created neon-functions/.env.local with generated webhook secrets.');
