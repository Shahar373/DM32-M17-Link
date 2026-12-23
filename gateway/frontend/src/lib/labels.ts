// SPDX-License-Identifier: MIT
// Translate a code from the API when the interface knows it; an unknown code is shown as it is, never guessed.
import type { Key } from '../i18n/en';
import type { TFn } from './prefs';

const REASONS = new Set(['hd.w', 'hd.tx', 'ptt.w', 'ptt.e', 'pr.w', 'wait', 'why']);

export function label(t: TFn, prefix: string, code: string | null | undefined): string {
  if (!code) return '—';
  const k = `${prefix}.${code}` as Key;
  const v = t(k);
  if (v && v !== k) return v;
  if (!REASONS.has(prefix)) return code;
  const w = `why.${code}` as Key;                    // the pages share one list of reasons
  return t(w) !== w ? t(w) : code;
}
