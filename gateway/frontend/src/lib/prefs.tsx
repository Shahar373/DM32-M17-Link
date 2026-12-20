// SPDX-License-Identifier: MIT
// Language and theme preferences: persisted in localStorage, applied to <html lang dir data-theme>.
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { en, type Key } from '../i18n/en';
import { he } from '../i18n/he';

export type Lang = 'en' | 'he';
export type Theme = 'dark' | 'night';

const DICTS: Record<Lang, Record<Key, string>> = { en, he };

function load<T extends string>(k: string, allowed: readonly T[], dflt: T): T {
  try {
    const v = localStorage.getItem(k) as T | null;
    return v && allowed.includes(v) ? v : dflt;
  } catch { return dflt; }
}

export type TFn = (k: Key, vars?: Record<string, string | number>) => string;

interface Prefs { lang: Lang; setLang: (l: Lang) => void; theme: Theme; setTheme: (t: Theme) => void; t: TFn;
  dir: 'ltr' | 'rtl'; locale: string }

const Ctx = createContext<Prefs | null>(null);

export function PrefsProvider({ children }: { children: ReactNode }) {
  const [lang, setLangS] = useState<Lang>(() => load('m17gw.lang', ['en', 'he'] as const, document.documentElement.dataset.defaultLang === 'he' ? 'he' : 'en'));
  const [theme, setThemeS] = useState<Theme>(() => load('m17gw.theme', ['dark', 'night'] as const, 'dark'));
  const dir = lang === 'he' ? 'rtl' : 'ltr';
  useEffect(() => {
    const h = document.documentElement;
    h.lang = lang; h.dir = dir;
    try { localStorage.setItem('m17gw.lang', lang); } catch { /* private mode */ }
  }, [lang, dir]);
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', theme === 'night' ? '#05070c' : '#0b1220');
    try { localStorage.setItem('m17gw.theme', theme); } catch { /* private mode */ }
  }, [theme]);
  const value = useMemo<Prefs>(() => {
    const d = DICTS[lang];
    const t: TFn = (k, vars) => {
      let s = d[k] ?? en[k] ?? k;
      if (vars) for (const [n, v] of Object.entries(vars)) s = s.split(`{${n}}`).join(String(v));
      return s;
    };
    return { lang, setLang: setLangS, theme, setTheme: setThemeS, t, dir, locale: lang === 'he' ? 'he-IL' : 'en-GB' };
  }, [lang, theme, dir]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function usePrefs(): Prefs {
  const c = useContext(Ctx);
  if (!c) throw new Error('PrefsProvider missing');
  return c;
}
export const useT = () => usePrefs().t;
