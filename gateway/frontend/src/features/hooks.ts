// SPDX-License-Identifier: MIT
import { useCallback, useEffect, useState } from 'react';
import { api } from '../api/client';
import { usePrefs } from '../lib/prefs';
import type { Catalog, Features } from './types';

/** `t()` for a feature's own catalog, in the user's language; Hebrew when that language has no such key. */
export function useFeatureText(catalog: Catalog) {
  const { lang } = usePrefs();
  return useCallback((key: string, vars?: Record<string, string | number>) => {
    let s = catalog[lang]?.[key] ?? catalog.he[key] ?? key;
    if (vars) for (const [n, v] of Object.entries(vars)) s = s.split(`{${n}}`).join(String(v));
    return s;
  }, [catalog, lang]);
}

let asked: Promise<Features> | null = null;

/** What the gateway offers. null while unknown, and when a gateway is too old to say (then no optional module exists). */
export function useFeatures(): { features: Features | null; loaded: boolean } {
  const [state, set] = useState<{ features: Features | null; loaded: boolean }>({ features: null, loaded: false });
  useEffect(() => {
    let live = true;
    asked ??= api.get<Features>('/features');
    asked.then((f) => { if (live) set({ features: f, loaded: true }); })
      .catch(() => { asked = null; if (live) set({ features: null, loaded: true }); });
    return () => { live = false; };
  }, []);
  return state;
}

export function moduleAvailable(f: Features | null, name: string | undefined): boolean {
  return !name || !!f?.modules.some((m) => m.name === name && m.available);
}
