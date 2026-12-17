// SPDX-License-Identifier: MIT
// Shared helpers for the browser tests and the screenshot script: start/stop a SIMULATED gateway backend on a free
// port with a temporary data directory. Never touches radio hardware, never uses real Telegram credentials.
import { spawn } from 'node:child_process';
import { createRequire } from 'node:module';
import fs from 'node:fs';
import net from 'node:net';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const HERE = path.dirname(fileURLToPath(import.meta.url));
export const GATEWAY = path.resolve(HERE, '..', '..');
const feRequire = createRequire(path.join(HERE, '..', '..', 'frontend', 'package.json'));
const ownRequire = createRequire(import.meta.url);
/** Resolves modules (playwright) from gateway/frontend/node_modules first (the pinned devDependency, what CI
 * installs), then from Node's normal path (NODE_PATH / a global install). */
export function require(name) {
  try { return feRequire(name); } catch { return ownRequire(name); }
}
export const REPO = path.resolve(GATEWAY, '..');
export const DIST = path.join(GATEWAY, 'frontend', 'dist');

export function freePort() {
  return new Promise((res, rej) => {
    const s = net.createServer();
    s.unref();
    s.on('error', rej);
    s.listen(0, '127.0.0.1', () => { const p = s.address().port; s.close(() => res(p)); });
  });
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
export { sleep };

/** Start `python -m m17link_vgw sim`. Returns {base, token, dataDir, stop}. */
export async function startBackend({ auth = false, timeScale = 5, port, viewerToken = false, extra = [] } = {}) {
  port = port ?? await freePort();
  const dataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'm17gw-browser-'));
  const python = process.env.PYTHON || 'python3';
  const env = { ...process.env,
    PYTHONPATH: [path.join(GATEWAY, 'vgw'), path.join(REPO, 'station_map'), process.env.PYTHONPATH].filter(Boolean).join(path.delimiter) };
  const args = ['-m', 'm17link_vgw', 'sim', '--port', String(port), '--data', dataDir, '--time-scale', String(timeScale), '--static', DIST];
  if (auth) args.push('--auth');
  args.push(...extra);
  const proc = spawn(python, args, { env, stdio: ['ignore', 'pipe', 'pipe'] });
  let out = '';
  proc.stdout.on('data', (d) => { out += d; });
  proc.stderr.on('data', (d) => { out += d; });
  const base = `http://127.0.0.1:${port}`;
  const deadline = Date.now() + 30000;
  for (;;) {
    if (proc.exitCode !== null) throw new Error(`backend exited (${proc.exitCode}):\n${out}`);
    try { const r = await fetch(`${base}/api/v1/health`); if (r.ok) break; } catch { /* not up yet */ }
    if (Date.now() > deadline) { proc.kill(); throw new Error(`backend did not start:\n${out}`); }
    await sleep(250);
  }
  const m = /admin token \(shown once\): (\S+)/.exec(out);
  let viewer = null;
  if (viewerToken) {
    // a viewer token in the same token store (read on every check)
    const py = 'import sys; from m17link_vgw.security import TokenStore; print(TokenStore(sys.argv[1]).create("browser-viewer", "viewer"))';
    viewer = await new Promise((res, rej) => {
      const p = spawn(python, ['-c', py, path.join(dataDir, 'tokens.json')], { env });
      let o = '';
      p.stdout.on('data', (d) => { o += d; });
      p.stderr.on('data', (d) => { o += d; });
      p.on('exit', (c) => (c === 0 ? res(o.trim().split('\n').pop()) : rej(new Error(o))));
    });
  }
  const stop = async () => {
    if (proc.exitCode === null) {
      proc.kill('SIGTERM');
      for (let i = 0; i < 40 && proc.exitCode === null; i++) await sleep(100);
      if (proc.exitCode === null) proc.kill('SIGKILL');
    }
    fs.rmSync(dataDir, { recursive: true, force: true });
  };
  return { base, port, token: m ? m[1] : null, viewer, dataDir, stop, log: () => out };
}

/** Call the API (open backend, no auth). */
export async function apiCall(base, method, p, body) {
  const r = await fetch(`${base}/api/v1${p}`, { method, headers: body ? { 'content-type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined });
  const t = await r.text();
  let j;
  try { j = JSON.parse(t); } catch { j = t; }
  if (!r.ok) throw new Error(`${method} ${p} -> ${r.status} ${t.slice(0, 200)}`);
  return j;
}
