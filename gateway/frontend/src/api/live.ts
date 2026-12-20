// SPDX-License-Identifier: MIT
// One WebSocket to /api/v1/ws for the whole app. It keeps the global status current, records radio activity
// (RX/TX/idle) and fans events out to pages, which refetch the affected resource. Reconnects with exponential
// backoff and asks for missed events with ?since=<last seq>.
import { useEffect, useRef, useState, useSyncExternalStore, useCallback } from 'react';
import { api, ApiError } from './client';
import type { Status, WsEvent } from './types';

export type Conn = 'connecting' | 'open' | 'closed' | 'unauthorized';

interface Snapshot {
  conn: Conn; status: Status | null; statusAt: number; activity: string; activityAt: number; lastEventAt: number;
  retryIn: number; dropped: number;
}

type Handler = (e: WsEvent) => void;

class Live {
  snap: Snapshot = { conn: 'closed', status: null, statusAt: 0, activity: '', activityAt: 0, lastEventAt: 0, retryIn: 0,
    dropped: 0 };
  private subs = new Set<() => void>();
  private handlers = new Set<Handler>();
  private ws: WebSocket | null = null;
  private seq = 0;
  private attempt = 0;
  private timer: number | undefined;
  private poll: number | undefined;
  private started = false;
  private everOpen = false;

  subscribe = (fn: () => void) => { this.subs.add(fn); return () => { this.subs.delete(fn); }; };
  get = () => this.snap;
  private set(p: Partial<Snapshot>) { this.snap = { ...this.snap, ...p }; this.subs.forEach((f) => f()); }
  on(h: Handler) { this.handlers.add(h); return () => { this.handlers.delete(h); }; }
  private emit(e: WsEvent) { this.handlers.forEach((h) => { try { h(e); } catch (err) { console.error(err); } }); }

  start() {
    if (this.started) return;
    this.started = true;
    this.refreshStatus();
    this.connect();
    // safety net: the WebSocket is the primary source, a slow poll catches anything missed
    this.poll = window.setInterval(() => this.refreshStatus(), 15000);
  }

  stop() {
    this.started = false;
    window.clearInterval(this.poll);
    window.clearTimeout(this.timer);
    if (this.ws) { this.ws.onclose = null; this.ws.close(); this.ws = null; }
  }

  async refreshStatus() {
    try {
      const s = await api.get<Status>('/status');
      this.set({ status: s, statusAt: Date.now() });
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) this.set({ conn: 'unauthorized' });
    }
  }

  reconnectNow() { this.attempt = 0; window.clearTimeout(this.timer); if (this.ws) this.ws.close(); else this.connect(); }

  private connect() {
    if (!this.started) return;
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    const url = `${proto}://${location.host}/api/v1/ws${this.seq ? `?since=${this.seq}` : ''}`;
    this.set({ conn: 'connecting', retryIn: 0 });
    let ws: WebSocket;
    try { ws = new WebSocket(url); } catch { this.schedule(); return; }
    this.ws = ws;
    ws.onopen = () => { this.attempt = 0; };
    ws.onmessage = (m) => {
      let e: WsEvent;
      try { e = JSON.parse(m.data); } catch { return; }
      if (e.type === 'hello') {
        const reconnected = this.everOpen;
        this.everOpen = true;
        if (!this.seq || e.seq < this.seq) this.seq = e.seq; // server restarted: its seq starts again
        this.set({ conn: 'open', status: e.data?.status ?? this.snap.status, statusAt: Date.now(), lastEventAt: Date.now() });
        if (reconnected) this.emit({ seq: e.seq, ts: e.ts, type: 'reconnected', data: {} });
        return;
      }
      if (typeof e.seq === 'number' && e.seq > this.seq) this.seq = e.seq;
      const p: Partial<Snapshot> = { lastEventAt: Date.now() };
      if (e.dropped) p.dropped = this.snap.dropped + e.dropped;
      if (e.type === 'status' && e.data) { p.status = e.data as Status; p.statusAt = Date.now(); }
      if (e.type === 'radio.state' && e.data?.state) { p.activity = String(e.data.state); p.activityAt = Date.now(); }
      if (e.type === 'radio.rx') { p.activity = 'rx'; p.activityAt = Date.now(); }
      if (e.type === 'radio.arm' || e.type === 'alert' || e.type === 'network.state' || e.type === 'telegram.state') {
        // these change the status bar; the backend usually sends a status event too, refetch to be sure
        window.setTimeout(() => this.refreshStatus(), 150);
      }
      this.set(p);
      if (e.type !== 'ping') this.emit(e);
    };
    ws.onclose = (ev) => {
      this.ws = null;
      if (ev.code === 4401) { this.set({ conn: 'unauthorized' }); return; }
      this.schedule();
    };
    ws.onerror = () => { /* onclose follows */ };
  }

  private schedule() {
    if (!this.started) return;
    const delay = Math.min(30000, 1000 * 2 ** this.attempt) * (0.8 + Math.random() * 0.4);
    this.attempt = Math.min(this.attempt + 1, 6);
    this.set({ conn: 'closed', retryIn: Math.round(delay / 1000) });
    this.timer = window.setTimeout(() => this.connect(), delay);
  }
}

export const live = new Live();

export function useLive(): Snapshot {
  return useSyncExternalStore(live.subscribe, live.get);
}

function matches(types: string[], t: string) {
  return types.some((x) => x === t || (x.endsWith('.') && t.startsWith(x)) || x === '*');
}

/** Call `fn` for each WebSocket event whose type is listed (a trailing '.' matches a prefix, e.g. 'message.'). */
export function useEvents(types: string[], fn: Handler) {
  const ref = useRef(fn);
  ref.current = fn;
  const key = types.join(',');
  useEffect(() => live.on((e) => { if (matches(key.split(','), e.type)) ref.current(e); }), [key]);
}

export interface Resource<T> { data: T | undefined; error: ApiError | null; loading: boolean; reload: () => void;
  setData: (fn: (d: T | undefined) => T | undefined) => void }

/** GET a resource and refetch it when one of `events` arrives (debounced), on reconnect and optionally on a timer. */
export function useResource<T>(path: string | null, opts: { events?: string[]; interval?: number; debounce?: number } = {}): Resource<T> {
  const [data, setDataState] = useState<T | undefined>(undefined);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState<boolean>(!!path);
  const gen = useRef(0);
  const timer = useRef<number | undefined>(undefined);

  const load = useCallback(() => {
    if (!path) return;
    const g = ++gen.current;
    setLoading(true);
    api.get<T>(path).then((d) => { if (g === gen.current) { setDataState(d); setError(null); } })
      .catch((e) => { if (g === gen.current) setError(e instanceof ApiError ? e : new ApiError(0, 'error', String(e))); })
      .finally(() => { if (g === gen.current) setLoading(false); });
  }, [path]);

  useEffect(() => { setDataState(undefined); load(); }, [load]);
  useEffect(() => {
    if (!opts.interval) return;
    const t = window.setInterval(load, opts.interval);
    return () => window.clearInterval(t);
  }, [load, opts.interval]);
  useEvents([...(opts.events ?? []), 'reconnected'], () => {
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(load, opts.debounce ?? 350);
  });
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const setData = useCallback((fn: (d: T | undefined) => T | undefined) => setDataState(fn), []);
  return { data, error, loading, reload: load, setData };
}

/** Re-render every `ms` so relative ages ("12 s ago") stay current. */
export function useTick(ms = 1000) {
  const [, set] = useState(0);
  useEffect(() => { const t = window.setInterval(() => set((x) => x + 1), ms); return () => window.clearInterval(t); }, [ms]);
}
