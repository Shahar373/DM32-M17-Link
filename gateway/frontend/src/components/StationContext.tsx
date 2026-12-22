// SPDX-License-Identifier: MIT
// One line about the station a conversation is with: how long ago it was heard, its position freshness and battery.
import { useResource } from '../api/live';
import type { Station } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { ageOf, fmtAgo } from '../lib/format';
import { heardState, HEARD_TONE } from '../lib/station';
import { useThresholds } from '../lib/useThresholds';
import { Dot, TEXT, Ltr } from './ui';
import { Battery, PosChip } from './station';

export function StationContext({ id }: { id: string }) {
  const { t } = usePrefs();
  const th = useThresholds();
  // a station that was never heard has no record yet: the line says so instead of showing an error
  const r = useResource<Station>(id === '@ALL' ? null : `/stations/${encodeURIComponent(id)}`, { events: ['station.update'], debounce: 1500, interval: 30000 });
  if (id === '@ALL' || (!r.data && !r.error)) return null;
  const s = r.data;
  const heard = heardState(ageOf(s?.last_seen), th);
  return (
    <div className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-muted" data-testid="thread-station">
      <span className="inline-flex items-center gap-1.5"><Dot tone={HEARD_TONE[heard]} />
        <span className={heard === 'never' ? undefined : TEXT[HEARD_TONE[heard]]}>{heard === 'never' ? t('cc.heard.never') : `${t('cc.lastHeard')}: ${fmtAgo(s?.last_seen, t)}`}</span></span>
      {s && <PosChip status={s.position_status ?? 'missing'} pos={s.position} />}
      {s?.battery_pct != null && <Battery pct={s.battery_pct} />}
      {s?.rssi_dbm != null && <span><Ltr>{s.rssi_dbm.toFixed(0)} dBm</Ltr> {t('msg.byGateway')}</span>}
    </div>
  );
}
