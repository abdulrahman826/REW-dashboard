import fs from 'node:fs';
import { readState, stopPid } from './state';

export default function globalTeardown(): void {
  if (!process.env.E2E_STATE_FILE) return;
  const state = readState();
  if (state.pid) stopPid(state.pid); // the recorded PID only
  fs.rmSync(state.dir, { recursive: true, force: true, maxRetries: 10, retryDelay: 300 });
}
