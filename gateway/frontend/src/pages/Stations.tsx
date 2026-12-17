// SPDX-License-Identifier: MIT
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import { useResource, useTick } from '../api/live';
import type { Station } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { useAuth } from '../lib/auth';
import { Card, Chip, Empty, ErrorNote, Ltr, PageHeader, Toggle, useAction } from '../components/ui';
import { PosChip, Battery, Signal } from '../components/station';
import { fmtAgo } from '../lib/format';

export type Perm = 'allow_tx' | 'allow_telegram' | 'allow_location';
export const PERMS: Perm[] = ['allow_tx', 'allow_telegram', 'allow_location'];

export function PermToggles({ s, onChange, compact }: { s: Station; onChange: (s: Station) => void; compact?: boolean }) {
  const { t } = usePrefs();
  const { isAdmin } = useAuth();
  const run = useAction();
  return (
    <div className={compact ? 'flex flex-wrap gap-x-3 gap-y-1' : 'space-y-2'}>
      {PERMS.map((p) => (
        <Toggle key={p} checked={!!s[p]} disabled={!isAdmin} title={isAdmin ? t(`perm.${p}Hint`) : t('auth.adminOnly')}
          label={<span data-perm={p}>{t(`perm.${p}`)}</span>}
          onChange={(v) => run(async () => {
            const r = await api.patch<Station>(`/stations/${encodeURIComponent(s.id)}`, { [p]: v });
            onChange({ ...s, ...r });
          }, 'st.saved')} />
      ))}
    </div>
  );
}

export default function Stations() {
  const { t } = usePrefs();
  useTick(10000);
  const st = useResource<Station[]>('/stations', { events: ['station.update', 'position.new'], debounce: 1500 });
  const list = st.data ?? [];
  const update = (s: Station) => st.setData((d) => d?.map((x) => (x.id === s.id ? { ...x, ...s } : x)));
  return (
    <div className="space-y-3">
      <PageHeader title={t('nav.stations')} sub={t('st.sub', { n: list.length })} />
      <ErrorNote error={st.error} />
      {st.data && list.length === 0 && <Empty>{t('st.none')}</Empty>}

      <Card className="hidden md:flex" bodyClass="px-0 pb-1">
        <div className="overflow-x-auto">
          <table className="tbl" data-testid="stations-table">
            <thead><tr>
              <th>{t('st.callsign')}</th><th>{t('st.name')}</th><th>{t('st.lastSeen')}</th><th>{t('st.battery')}</th>
              <th>{t('st.position')}</th><th>{t('st.signal')}</th><th>{t('st.lastMsg')}</th><th>{t('st.permissions')}</th>
            </tr></thead>
            <tbody>
              {list.map((s) => (
                <tr key={s.id} data-station={s.id}>
                  <td className="whitespace-nowrap"><Link to={`/stations/${encodeURIComponent(s.id)}`} className="font-mono font-semibold text-accent"><Ltr>{s.callsign}</Ltr></Link>
                    {s.simulated && <Chip tone="sim" className="ms-1.5">{t('sim.short')}</Chip>}</td>
                  <td className="max-w-[12rem] truncate">{s.display_name ? <bdi>{s.display_name}</bdi> : <span className="text-faint">—</span>}</td>
                  <td className="whitespace-nowrap text-muted">{fmtAgo(s.last_seen, t)}</td>
                  <td><Battery pct={s.battery_pct} /></td>
                  <td><PosChip status={s.position_status ?? (s.position ? 'valid' : 'missing')} pos={s.position} /></td>
                  <td><Signal rssi={s.rssi_dbm} snr={s.snr_db} /></td>
                  <td className="whitespace-nowrap text-muted">{fmtAgo(s.last_message_at, t)}</td>
                  <td><PermToggles s={s} onChange={update} compact /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>

      <div className="grid gap-2 md:hidden" data-testid="stations-cards">
        {list.map((s) => (
          <div key={s.id} className="card space-y-2 p-3" data-station={s.id}>
            <div className="flex items-center gap-2">
              <Link to={`/stations/${encodeURIComponent(s.id)}`} className="font-mono text-[15px] font-semibold text-accent"><Ltr>{s.callsign}</Ltr></Link>
              {s.display_name && <bdi className="truncate text-muted">{s.display_name}</bdi>}
              <span className="ms-auto"><PosChip status={s.position_status ?? (s.position ? 'valid' : 'missing')} pos={s.position} /></span>
            </div>
            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
              <span>{t('st.lastSeen')}: {fmtAgo(s.last_seen, t)}</span>
              <Battery pct={s.battery_pct} />
              <Signal rssi={s.rssi_dbm} snr={s.snr_db} />
            </div>
            <PermToggles s={s} onChange={update} compact />
          </div>
        ))}
      </div>
    </div>
  );
}
