import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import {
  ASSISTANT,
  OWNER,
  PYTHON,
  REPO,
  freePort,
  randomText,
  startServer,
  tempRoot,
  writeState,
  type E2EState,
} from './state';

const FRONTEND = path.join(REPO, 'frontend');

function newestMtime(dir: string): number {
  let newest = 0;
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, entry.name);
    newest = Math.max(newest, entry.isDirectory() ? newestMtime(p) : fs.statSync(p).mtimeMs);
  }
  return newest;
}

/** Builds the bundle once when dist is missing or older than src. */
function ensureBuilt(): void {
  const index = path.join(FRONTEND, 'dist', 'index.html');
  const sources = Math.max(newestMtime(path.join(FRONTEND, 'src')), fs.statSync(path.join(FRONTEND, 'index.html')).mtimeMs);
  if (fs.existsSync(index) && fs.statSync(index).mtimeMs >= sources) return;
  const r = spawnSync('npm run build', { cwd: FRONTEND, shell: true, stdio: 'inherit' });
  if (r.status !== 0) throw new Error('npm run build failed');
}

export default async function globalSetup(): Promise<void> {
  ensureBuilt();
  const dir = tempRoot();
  const port = await freePort();
  const baseURL = `http://127.0.0.1:${port}`;
  const env = {
    RINAAZ_DB: `sqlite:///${dir.replace(/\\/g, '/')}/e2e.db`,
    RINAAZ_SECRET: randomText(40),
    RINAAZ_FRONTEND_DIST: path.join(FRONTEND, 'dist'),
    RINAAZ_BACKUP_DIR: path.join(dir, 'backups'),
    RINAAZ_LOG_DIR: path.join(dir, 'logs'),
    RINAAZ_PORT: String(port),
    RINAAZ_SESSION_HOURS: '12',
  };
  const ownerPassword = `Ow-${randomText(14)}`;
  const assistantPassword = `As-${randomText(14)}`;
  const state: E2EState = { dir, baseURL, port, pid: 0, ownerPassword, assistantPassword, env };
  process.env.E2E_STATE_FILE = path.join(dir, 'state.json');
  writeState(state);

  // users through the same function the CLI uses; passwords travel in the environment, not on a command line
  const code =
    'import os; from rinaaz.cli import create_user; db=os.environ["RINAAZ_DB"];' +
    'create_user(db, os.environ["U1"], "owner", os.environ["P1"]);' +
    'create_user(db, os.environ["U2"], "assistant", os.environ["P2"])';
  const made = spawnSync(PYTHON, ['-c', code], {
    cwd: path.join(REPO, 'backend'),
    env: { ...process.env, ...env, U1: OWNER, P1: ownerPassword, U2: ASSISTANT, P2: assistantPassword },
    encoding: 'utf8',
  });
  if (made.status !== 0) throw new Error(`create_user failed: ${made.stderr}`);

  state.pid = await startServer(state);
  writeState(state);

  // owner defaults through the real API: density 8.2, sheet 70, scrap 33
  const login = await fetch(`${baseURL}/api/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username: OWNER, password: ownerPassword }),
  });
  if (!login.ok) throw new Error(`owner login failed: ${login.status}`);
  const cookie = (login.headers.getSetCookie()[0] ?? '').split(';')[0] ?? '';
  const put = await fetch(`${baseURL}/api/settings`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', Cookie: cookie },
    body: JSON.stringify({ density: 8.2, default_sheet_cost_per_kg: 70, default_scrap_per_kg: 33 }),
  });
  if (!put.ok) throw new Error(`settings failed: ${put.status} ${await put.text()}`);
}
