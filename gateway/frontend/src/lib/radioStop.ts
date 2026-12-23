// SPDX-License-Identifier: MIT
// What the radio itself said when it was told to stop. "Confirmed" is shown only for a stop that the radio confirmed.
import type { RadioStop } from '../api/types';
import type { useT } from './prefs';
import type { Key } from '../i18n/en';

export function stopText(t: ReturnType<typeof useT>, r: RadioStop): string {
  if (r.state !== 'confirmed') {
    const k = `stop.why.${r.why}` as Key;
    return t('stop.no', { why: t(k) === k ? t('stop.why.waiting') : t(k) });
  }
  const out = [t(r.kind === 'abort' ? 'stop.cancelled' : 'stop.ok')];
  if (r.packet === 'taken_back') out.push(t('stop.takenBack'));
  if (r.packet === 'may_still_go' && (r.packet_until ?? 0) * 1000 > Date.now()) out.push(t('stop.mayStillGo'));
  if (r.link_lost) out.push(t('stop.late'));
  return out.join(' ');
}
