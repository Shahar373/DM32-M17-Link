// SPDX-License-Identifier: MIT
// Translate a code from the API when the interface knows it; an unknown code is shown as it is, never guessed.
import type { Key } from '../i18n/en';
import type { TFn } from './prefs';

export function label(t: TFn, prefix: string, code: string | null | undefined): string {
  if (!code) return '—';
  const k = `${prefix}.${code}` as Key;
  const v = t(k);
  return v && v !== k ? v : code;
}
