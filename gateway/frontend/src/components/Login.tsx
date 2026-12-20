// SPDX-License-Identifier: MIT
import { useState, type FormEvent } from 'react';
import { useAuth } from '../lib/auth';
import { usePrefs } from '../lib/prefs';
import { ApiError } from '../api/client';

export function Login() {
  const { login } = useAuth();
  const { t, lang, setLang } = usePrefs();
  const [token, setToken] = useState('');
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setErr('');
    try { await login(token); } catch (x) {
      const a = x as ApiError;
      setErr(a.status === 429 ? t('auth.rateLimited') : a.status === 401 ? t('auth.invalid') : (a.detail || a.code || String(x)));
    } finally { setBusy(false); }
  }
  return (
    <div className="flex min-h-full items-center justify-center p-4">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-4 p-5" data-testid="login-form">
        <div className="flex items-center gap-3">
          <img src="/icons/icon.svg" alt="" width={36} height={36} className="rounded" />
          <div>
            <h1 className="text-base font-semibold">M17Link Gateway</h1>
            <p className="text-xs text-muted">{t('auth.subtitle')}</p>
          </div>
          <button type="button" className="btn btn-sm ms-auto" onClick={() => setLang(lang === 'en' ? 'he' : 'en')}>{lang === 'en' ? 'עברית' : 'English'}</button>
        </div>
        <label className="block space-y-1">
          <span className="label">{t('auth.token')}</span>
          <input className="input font-mono" type="password" autoComplete="current-password" value={token} dir="ltr"
            onChange={(e) => setToken(e.target.value)} name="token" required autoFocus data-testid="login-token" />
        </label>
        <p className="text-xs text-faint">{t('auth.hint')}</p>
        {err && <p role="alert" className="text-[13px] text-bad" data-testid="login-error">{err}</p>}
        <button className="btn btn-primary w-full" disabled={busy || !token.trim()} data-testid="login-submit">{t('auth.login')}</button>
      </form>
    </div>
  );
}
