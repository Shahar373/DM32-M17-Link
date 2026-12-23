// SPDX-License-Identifier: MIT
// Session: GET /auth/me decides between the app and the login screen. The CSRF token from /auth/me or the login
// response is attached to every state-changing request by the API client.
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import { api, ApiError, onUnauthorized, setCsrf } from '../api/client';
import type { Me } from '../api/types';

interface Auth { me: Me | null; state: 'loading' | 'in' | 'out' | 'error'; isAdmin: boolean; error: string;
  login: (token: string) => Promise<void>; logout: () => Promise<void>; refresh: () => void }

const Ctx = createContext<Auth>({ me: null, state: 'loading', isAdmin: false, error: '', login: async () => {},
  logout: async () => {}, refresh: () => {} });

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [state, setState] = useState<Auth['state']>('loading');
  const [error, setError] = useState('');

  const refresh = useCallback(() => {
    api.get<Me>('/auth/me').then((m) => { setCsrf(m.csrf); setMe(m); setState('in'); setError(''); })
      .catch((e) => {
        if (e instanceof ApiError && e.status === 401) { setMe(null); setState('out'); }
        else { setState('error'); setError(e instanceof ApiError ? (e.detail || e.code) : String(e)); }
      });
  }, []);

  useEffect(() => { refresh(); }, [refresh]);
  useEffect(() => onUnauthorized(() => { setMe(null); setCsrf(null); setState('out'); }), []);
  useEffect(() => {
    if (state !== 'error') return;
    const t = window.setInterval(refresh, 4000); // gateway not reachable yet: keep trying
    return () => window.clearInterval(t);
  }, [state, refresh]);

  const login = useCallback(async (token: string) => {
    const r = await api.post<{ name: string; role: Me['role']; csrf: string }>('/auth/login', { token });
    setCsrf(r.csrf);
    refresh();
  }, [refresh]);

  const logout = useCallback(async () => {
    await api.post('/auth/logout').catch(() => {});
    setCsrf(null); setMe(null); setState('out');
  }, []);

  return <Ctx.Provider value={{ me, state, isAdmin: me?.role === 'admin', error, login, logout, refresh }}>{children}</Ctx.Provider>;
}

export const useAuth = () => useContext(Ctx);
