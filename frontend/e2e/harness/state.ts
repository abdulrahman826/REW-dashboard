import { spawn, spawnSync } from 'node:child_process';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';

export const REPO = path.resolve(import.meta.dirname, '..', '..', '..');
// Python with the backend requirements installed; set RINAAZ_PYTHON to the venv's python (falls back to PATH).
export const PYTHON = process.env.RINAAZ_PYTHON ?? 'python';

/** Everything the tests need to know about the throwaway server; lives in the OS temp dir, never in the repo. */
export interface E2EState {
  dir: string;
  baseURL: string;
  port: number;
  pid: number;
  ownerPassword: string;
  assistantPassword: string;
  env: Record<string, string>;
}

export const OWNER = 'e2e-owner';
export const ASSISTANT = 'e2e-assistant';

export function stateFile(): string {
  const f = process.env.E2E_STATE_FILE;
  if (!f) throw new Error('E2E_STATE_FILE is not set (global setup did not run)');
  return f;
}
export const readState = (): E2EState => JSON.parse(fs.readFileSync(stateFile(), 'utf8')) as E2EState;
export const writeState = (s: E2EState): void => fs.writeFileSync(stateFile(), JSON.stringify(s));

export function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const srv = net.createServer();
    srv.once('error', reject);
    srv.listen(0, '127.0.0.1', () => {
      const { port } = srv.address() as net.AddressInfo;
      srv.close(() => resolve(port));
    });
  });
}

export function randomText(n: number): string {
  const chars = 'abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789';
  let out = '';
  for (let i = 0; i < n; i++) out += chars[Math.floor(Math.random() * chars.length)];
  return out;
}

export function tempRoot(): string {
  return fs.mkdtempSync(path.join(os.tmpdir(), 'rinaaz-e2e-'));
}

/** Starts `rinaaz.cli serve` and waits for /api/health. Returns the PID of exactly that process. */
export async function startServer(state: Pick<E2EState, 'env' | 'baseURL' | 'dir'>): Promise<number> {
  const out = fs.openSync(path.join(state.dir, 'server.log'), 'a');
  const child = spawn(PYTHON, ['-m', 'rinaaz.cli', 'serve'], {
    cwd: path.join(REPO, 'backend'),
    env: { ...process.env, ...state.env },
    stdio: ['ignore', out, out],
    detached: true,
    windowsHide: true,
  });
  child.unref();
  if (!child.pid) throw new Error('backend did not start');
  const deadline = Date.now() + 30_000;
  while (Date.now() < deadline) {
    try {
      if ((await fetch(`${state.baseURL}/api/health`)).ok) return child.pid;
    } catch {
      /* not up yet */
    }
    await new Promise((r) => setTimeout(r, 250));
  }
  stopPid(child.pid);
  throw new Error(`backend did not answer on ${state.baseURL}; see ${path.join(state.dir, 'server.log')}`);
}

/** Stops one process tree by PID (never by name). */
export function stopPid(pid: number): void {
  spawnSync('taskkill', ['/PID', String(pid), '/T', '/F'], { stdio: 'ignore' });
}
