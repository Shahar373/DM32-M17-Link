// SPDX-License-Identifier: MIT
import { Chip, type Tone } from './ui';
import { useT } from '../lib/prefs';
import { fmtDur, fmtPct, fmtDbm, fmtDb, cls } from '../lib/format';
import type { PosStatus, Position } from '../api/types';

export const POS_TONE: Record<PosStatus, Tone> = { valid: 'ok', stale: 'warn', lost: 'bad', missing: 'idle' };

/** Position freshness. Missing = "no fix"; old fixes always show their age. */
export function PosChip({ status, pos }: { status: PosStatus; pos?: Position | null }) {
  const t = useT();
  const age = pos?.age_s;
  return (
    <Chip tone={POS_TONE[status] ?? 'idle'} dot className="font-medium" title={t('pos.title')}>
      <span data-pos-status={status}>{t(`pos.${status}`)}</span>
      {status !== 'missing' && status !== 'valid' && age != null && <bdi className="num font-normal opacity-90">{pos?.age_at_least ? '≥ ' : ''}{fmtDur(age, t)}</bdi>}
      {status !== 'missing' && pos?.fix_known === false && <small data-testid="pos-fix-unknown" title={t('pos.fixUnknownTitle')} className="font-normal opacity-80">{t('pos.fixUnknown')}</small>}
    </Chip>
  );
}

export function Battery({ pct }: { pct: number | null | undefined }) {
  if (pct == null) return <span className="text-faint">—</span>;
  const tone = pct < 20 ? 'text-bad' : pct < 40 ? 'text-warn' : 'text-fg';
  return (
    <span className={cls('inline-flex items-center gap-1 num', tone)} dir="ltr">
      <span className="relative inline-block h-2.5 w-5 rounded-sm border border-current">
        <span className="absolute inset-y-px start-px rounded-[1px] bg-current" style={{ width: `${Math.max(0, Math.min(100, pct)) * 0.16}px` }} />
      </span>
      {fmtPct(pct)}
    </span>
  );
}

export function Signal({ rssi, snr }: { rssi: number | null | undefined; snr: number | null | undefined }) {
  if (rssi == null && snr == null) return <span className="text-faint">—</span>;
  const bars = rssi == null ? 0 : rssi > -80 ? 4 : rssi > -90 ? 3 : rssi > -100 ? 2 : rssi > -110 ? 1 : 0;
  return (
    <span className="inline-flex items-center gap-1.5 num" dir="ltr" title={`RSSI ${fmtDbm(rssi)} · SNR ${fmtDb(snr)}`}>
      <span className="inline-flex items-end gap-px" aria-hidden="true">
        {[1, 2, 3, 4].map((b) => <span key={b} className={cls('w-[3px] rounded-[1px]', b <= bars ? 'bg-accent' : 'bg-line')} style={{ height: 3 + b * 2.5 }} />)}
      </span>
      <span>{fmtDbm(rssi)}</span>
      <span className="text-muted">{snr != null ? `${snr.toFixed(0)} dB` : ''}</span>
    </span>
  );
}
