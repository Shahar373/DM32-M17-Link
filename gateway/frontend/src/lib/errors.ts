// SPDX-License-Identifier: MIT
// What the operator is told when something is refused. The text comes from the code; the gateway's English detail is
// for the advanced view only. An unknown code is shown as a generic sentence with the code, never as an empty box.
import type { Key } from '../i18n/en';
import type { Level, TFn } from './prefs';

export interface Failure { detail?: string; code?: string; message?: string }

export function codeText(t: TFn, code: string): string {
  for (const k of [`why.${code}`, `err.code.${code}`]) {
    const v = t(k as Key);
    if (v !== k) return v;
  }
  return t('err.generic', { c: code });
}

export function errorText(t: TFn, lang: string, level: Level, e: Failure): string {
  const detail = e.detail || e.message || e.code || '';
  if (lang !== 'he') return detail;
  const said = codeText(t, e.code || 'unknown');
  return level === 'advanced' && detail ? `${said} (\u2066${detail}\u2069)` : said;
}
