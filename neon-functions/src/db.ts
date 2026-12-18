import { Pool, type PoolClient } from '@neondatabase/serverless';

type DbClient = PoolClient;

let pool: Pool | undefined;

export function getPool(): Pool {
  if (pool) {
    return pool;
  }

  const connectionString = process.env.DATABASE_URL;
  if (!connectionString) {
    throw new Error('DATABASE_URL is not available in the Neon Function.');
  }

  pool = new Pool({ connectionString, max: 4, connectionTimeoutMillis: 10000 });
  pool.on('error', () => {
    console.error(JSON.stringify({ event: 'database_idle_connection_error' }));
  });
  return pool;
}

export async function inTransaction<T>(
  callback: (client: DbClient) => Promise<T>,
): Promise<T> {
  const client = await getPool().connect();
  try {
    await client.query('BEGIN');
    const result = await callback(client);
    await client.query('COMMIT');
    return result;
  } catch (error) {
    try {
      await client.query('ROLLBACK');
    } catch {
      console.error(JSON.stringify({ event: 'database_rollback_failed' }));
    }
    throw error;
  } finally {
    client.release();
  }
}

export type { DbClient };
