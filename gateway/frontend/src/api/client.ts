// SPDX-License-Identifier: MIT
// Thin fetch wrapper: same-origin cookies, the CSRF header on state-changing requests, JSON errors {error, detail}.

export const API = '/api/v1';

export class ApiError extends Error {
  constructor(public status: number, public code: string, public detail: string) {
    super(detail || code || `HTTP ${status}`);
  }
}

let csrf: string | null = null;
const unauthorizedListeners = new Set<() => void>();

export function setCsrf(v: string | null) { csrf = v; }
export function onUnauthorized(fn: () => void) { unauthorizedListeners.add(fn); return () => { unauthorizedListeners.delete(fn); }; }

async function parse(r: Response): Promise<unknown> {
  const ct = r.headers.get('content-type') || '';
  if (ct.includes('application/json')) return r.json();
  return r.text();
}

export async function request<T = unknown>(method: string, path: string, body?: unknown, opts: { raw?: boolean } = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }
  if (method !== 'GET' && csrf) headers['X-CSRF-Token'] = csrf;
  let r: Response;
  try {
    r = await fetch(path.startsWith('/') && !path.startsWith(API) ? API + path : path,
      { method, headers, body: payload, credentials: 'same-origin' });
  } catch (e) {
    throw new ApiError(0, 'network', (e as Error).message || 'network error');
  }
  if (r.status === 401 && !path.endsWith('/auth/login')) unauthorizedListeners.forEach((f) => f());
  if (!r.ok) {
    const d = await parse(r).catch(() => null) as { error?: string; detail?: unknown } | string | null;
    if (d && typeof d === 'object') {
      const det = typeof d.detail === 'string' ? d.detail : d.detail ? JSON.stringify(d.detail) : '';
      throw new ApiError(r.status, d.error || String(r.status), det);
    }
    throw new ApiError(r.status, String(r.status), typeof d === 'string' ? d.slice(0, 200) : '');
  }
  if (opts.raw) return r as unknown as T;
  return parse(r) as Promise<T>;
}

// Several cards of one page ask for the same thing in the same moment: they share one request. Only within one task of the browser, so a
// reload after a change or an event never gets an answer that was asked for before it.
const asking = new Map<string, Promise<unknown>>();
function get<T>(p: string): Promise<T> {
  let r = asking.get(p);
  if (!r) {
    r = request<T>('GET', p);
    asking.set(p, r);
    window.setTimeout(() => asking.delete(p), 0);
  }
  return r as Promise<T>;
}

export const api = {
  get,
  post: <T,>(p: string, b?: unknown) => request<T>('POST', p, b),
  del: <T,>(p: string) => request<T>('DELETE', p),
  patch: <T,>(p: string, b?: unknown) => request<T>('PATCH', p, b),
};

/** A request id that works in insecure contexts too (crypto.randomUUID needs a secure context). */
export function requestId(): string {
  const b = new Uint8Array(16);
  crypto.getRandomValues(b);
  return Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
}
