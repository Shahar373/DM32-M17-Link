// SPDX-License-Identifier: MIT
import { Fragment } from 'react';
// Network status: display only. The gateway does not change host networking from the browser.
import { useResource, useTick } from '../api/live';
import type { Network as N, NetIface } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { Card, Chip, Dot, Empty, ErrorNote, Ltr, PageHeader, Stat } from '../components/ui';
import { AvailabilityStrip, TimeChart } from '../components/charts';
import { fmtAgo, fmtBytes, fmtTime, fmtDateTime } from '../lib/format';

function addr(a: NetIface['addresses'][number]): string {
  return typeof a === 'string' ? a : a.addr ?? a.address ?? JSON.stringify(a);
}

export default function Network() {
  const { t, locale } = usePrefs();
  useTick(10000);
  const n = useResource<N>('/network', { events: ['network.state'], interval: 15000 });
  const d = n.data;
  const tailscale = d?.tailscale ?? {};
  return (
    <div className="space-y-3">
      <PageHeader title={t('nav.network')} sub={t('net.sub')} actions={d?.simulated ? <Chip tone="sim">{t('net.simulated')}</Chip> : undefined} />
      <ErrorNote error={n.error} />
      {d && (
        <>
          <div className="grid gap-3 lg:grid-cols-3">
            <Card title={t('dash.internet')}>
              <div className="mb-2 flex items-center gap-2 text-[15px] font-semibold" data-testid="net-internet">
                <Dot tone={d.internet ? 'ok' : d.internet === false ? 'bad' : 'warn'} />{d.internet ? t('svc.online') : d.internet === false ? t('svc.offline') : t('c.unknown')}
              </div>
              <div className="grid grid-cols-2 gap-3">
                <Stat label={t('net.latency')} value={d.latency_ms != null ? <Ltr>{`${d.latency_ms.toFixed(0)} ms`}</Ltr> : '—'} />
                <Stat label={t('net.lastCheck')} value={fmtAgo(d.last_check, t)} />
              </div>
            </Card>
            <Card title={t('net.history')} className="lg:col-span-2">
              <TimeChart height={110} empty={t('c.noData')} fmtX={(x) => fmtTime(x, locale, false)} fmtY={(v) => `${v.toFixed(0)} ms`} yMin={0}
                series={[{ name: t('net.latency'), color: 'rgb(var(--accent))', points: d.history.map((h) => ({ x: h.at, y: h.ok ? h.latency_ms : null })) }]} />
              <div className="mt-2"><AvailabilityStrip points={d.history.map((h) => ({ at: h.at, ok: !!h.ok }))} okLabel={t('svc.online')} badLabel={t('svc.offline')} /></div>
              {(d.changes?.length ?? 0) > 0 && (
                <ul className="mt-2 max-h-24 overflow-y-auto text-[12px]">
                  {[...d.changes!].reverse().map((c, i) => <li key={i} className="flex gap-2"><span className="num text-faint">{fmtDateTime(c.at, locale)}</span><span className={c.ok ? 'text-ok' : 'text-bad'}>{c.ok ? t('net.up') : t('net.down')}</span></li>)}
                </ul>
              )}
            </Card>
          </div>

          <Card title={t('net.interfaces')} bodyClass="px-0 pb-1">
            {d.interfaces.length === 0 ? <Empty>{t('c.none')}</Empty> : (
              <div className="overflow-x-auto"><table className="tbl" data-testid="interfaces">
                <thead><tr><th>{t('net.name')}</th><th>{t('net.kind')}</th><th>{t('msg.state')}</th><th>{t('net.addresses')}</th><th>RX</th><th>TX</th><th>{t('radio.driver')}</th></tr></thead>
                <tbody>{d.interfaces.map((i) => (
                  <tr key={i.name}>
                    <td><Ltr className="font-mono font-semibold">{i.name}</Ltr></td>
                    <td>{t(`net.k.${i.kind}` as never) === `net.k.${i.kind}` ? i.kind : t(`net.k.${i.kind}` as never)}</td>
                    <td><Chip tone={i.state === 'up' ? 'ok' : i.state === 'down' ? 'idle' : 'warn'}>{i.state}</Chip></td>
                    <td className="max-w-[18rem]"><Ltr className="font-mono text-[12px]">{i.addresses.length ? i.addresses.map(addr).join(', ') : '—'}</Ltr></td>
                    <td className="num whitespace-nowrap"><Ltr>{fmtBytes(i.rx_bytes)}</Ltr></td>
                    <td className="num whitespace-nowrap"><Ltr>{fmtBytes(i.tx_bytes)}</Ltr></td>
                    <td><Ltr className="text-muted">{i.driver ?? '—'}</Ltr></td>
                  </tr>
                ))}</tbody>
              </table></div>
            )}
          </Card>

          <div className="grid gap-3 lg:grid-cols-2">
            <Card title={t('dash.cellular')}>
              {d.cellular.length === 0 ? <Empty>{t('dash.noModem')}</Empty> : d.cellular.map((c, i) => (
                <dl key={i} className="kv mb-2">{Object.entries(c).map(([k, v]) => <Fragment key={k}><dt><Ltr>{k}</Ltr></dt><dd><Ltr>{String(v)}</Ltr></dd></Fragment>)}</dl>
              ))}
            </Card>
            <Card title="Tailscale">
              {!tailscale.installed ? <Empty>{t('net.noTailscale')}</Empty> : (
                <dl className="kv">{Object.entries(tailscale).map(([k, v]) => <Fragment key={k}><dt><Ltr>{k}</Ltr></dt><dd><Ltr>{typeof v === 'object' ? JSON.stringify(v) : String(v)}</Ltr></dd></Fragment>)}</dl>
              )}
            </Card>
          </div>
          <p className="text-[11px] text-faint">{t('net.readOnly')}</p>
        </>
      )}
    </div>
  );
}
