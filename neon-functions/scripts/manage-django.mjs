import { spawnSync } from 'node:child_process';
import { resolve } from 'node:path';

const commandArgs = process.argv.slice(2);
if (commandArgs.length === 0) {
  console.error('Pass a Django management command, for example: migrate --noinput');
  process.exitCode = 2;
} else if (!process.env.DATABASE_URL) {
  console.error('DATABASE_URL is missing; run `neon link` after creating .env.local.');
  process.exitCode = 2;
} else {
  const python = process.env.PYTHON || 'python';
  const managePy = resolve(import.meta.dirname, '../../manage.py');
  const result = spawnSync(python, [managePy, ...commandArgs], {
    env: process.env,
    stdio: 'inherit',
    windowsHide: true,
  });

  if (result.error) {
    console.error(`Could not start Django management command: ${result.error.message}`);
    process.exitCode = 1;
  } else {
    process.exitCode = result.status ?? 1;
  }
}
