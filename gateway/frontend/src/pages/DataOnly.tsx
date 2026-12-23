// SPDX-License-Identifier: MIT
// DATA ONLY transfer status (simulation stage: the gateway has no DATA ONLY transport to a radio yet). Shows each
// transfer's state, progress, delivery level and acknowledgement. A "played on the handheld" level does not exist.
import { api } from '../api/client';
import { useResource } from '../api/live';
import type { DataOnlyList, DataOnlyItem } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { ActionButton, Card, Chip, Empty, ErrorNote, Ltr, PageHeader, SimBadge, useAction, type Tone } from '../components/ui';
import { fmtAgo } from '../lib/format';
import { ProtocolsCard } from '../components/Protocols';
import type { Key } from '../i18n/en';

const TONE: Record<string, Tone> = { queued: 'idle', sending: 'info', waiting_ack: 'warn', delivered: 'ok', sent_unconfirmed: 'muted',
  failed: 'bad', rejected: 'bad', cancelled: 'idle', expired: 'warn' };
const FINAL = new Set(['delivered', 'sent_unconfirmed', 'failed', 'rejected', 'cancelled', 'expired']);

export default function DataOnly() {
  const { t } = usePrefs();
  const r = useResource<DataOnlyList>('/dataonly', { events: ['dataonly.'], debounce: 200 });
  const run = useAction();
  const d = r.data;
  return (
    <div className="space-y-3">
      <PageHeader title={t('nav.dataonly')} sub={t('do.sub')} actions={<SimBadge small />} />
      <ErrorNote error={r.error} />
      {d && (
        <>
          <p className="rounded border border-sim/40 bg-sim/10 p-2 text-[13px] text-sim" data-testid="do-stage">{t('do.stage')}</p>
          {d.info.can_simulate && (
            <div className="flex flex-wrap gap-2">
              <ActionButton className="btn-sm" data-testid="do-sim"
                onClick={() => run(() => api.post('/dataonly/simulate', { peer: '4X1ABC', size: 1500, confirmed: true }).then(() => r.reload()))}>{t('do.simulate')}</ActionButton>
              <ActionButton className="btn-sm" data-testid="do-sim-fail"
                onClick={() => run(() => api.post('/dataonly/simulate', { peer: '4X1ABC', size: 400, confirmed: true, outcome: 'failed' }).then(() => r.reload()))}>{t('do.simulateFail')}</ActionButton>
            </div>
          )}
          <Card title={t('do.transfers')} bodyClass="px-0 pb-1">
            {d.items.length === 0 ? <Empty>{t('do.none')}</Empty> : (
              <div className="overflow-x-auto"><table className="tbl" data-testid="do-table">
                <thead><tr><th>{t('do.ref')}</th><th>{t('do.peer')}</th><th>{t('do.bytes')}</th><th>{t('msg.state')}</th><th>{t('do.progress')}</th><th>{t('do.level')}</th><th>{t('do.ack')}</th><th /></tr></thead>
                <tbody>{d.items.map((i: DataOnlyItem) => (
                  <tr key={i.ref} data-state={i.state}>
                    <td><Ltr className="font-mono text-[12px]">{i.ref}</Ltr></td>
                    <td><Ltr>{i.direction === 'out' ? '→' : '←'} {i.peer}</Ltr></td>
                    <td className="num"><Ltr>{i.bytes}</Ltr></td>
                    <td><Chip tone={TONE[i.state] ?? 'idle'}>{t(`do.s.${i.state}` as Key)}</Chip>{i.reason && <div className="text-[11px] text-faint"><bdi>{i.reason}</bdi></div>}</td>
                    <td className="num"><Ltr>{i.done}/{i.fragments}</Ltr></td>
                    <td className="text-[12px]">{i.level ? t(`do.l.${i.level}` as Key) : '—'}</td>
                    <td data-testid="do-ack"><Chip tone={i.ack === 'received' ? 'ok' : i.ack === 'pending' ? 'warn' : i.ack === 'none' ? 'muted' : 'bad'}>{t(`do.a.${i.ack}` as Key)}</Chip></td>
                    <td>{!FINAL.has(i.state) && <ActionButton className="btn-sm" onClick={() => run(() => api.post(`/dataonly/${i.ref}/cancel`).then(() => r.reload()))}>{t('c.cancel')}</ActionButton>}
                      <div className="text-[11px] text-faint">{fmtAgo(i.updated_at, t)}</div></td>
                  </tr>))}</tbody>
              </table></div>
            )}
          </Card>
          <ProtocolsCard />
          <p className="text-[12px] text-faint">{t('do.noPlayed')}</p>
        </>
      )}
    </div>
  );
}
