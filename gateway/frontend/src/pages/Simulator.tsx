// SPDX-License-Identifier: MIT
// Simulator controls (only when the radio backend is the simulator). Everything here is SIMULATED: no RF, no
// Internet, no Telegram.
import { Link } from 'react-router-dom';
import { useState } from 'react';
import { api } from '../api/client';
import { live, useResource } from '../api/live';
import type { SimWorld } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { ActionButton, Card, Chip, Empty, ErrorNote, Ltr, PageHeader, SimBadge, Toggle, useAction } from '../components/ui';
import { fmtTime } from '../lib/format';
import type { Key } from '../i18n/en';

type Snap = SimWorld & { auto_traffic: boolean; tx_log: Record<string, unknown>[]; telegram_sent: Record<string, unknown>[] };

export default function Simulator() {
  const { t, locale } = usePrefs();
  const sim = useResource<Snap>('/sim', { events: ['sim', 'radio.tx', 'status'], debounce: 800 });
  const run = useAction();
  const d = sim.data;
  const [station, setStation] = useState('');
  const [text, setText] = useState('');
  const [secs, setSecs] = useState('3');
  const [scale, setScale] = useState('');
  const [failN, setFailN] = useState('1');
  const [failKind, setFailKind] = useState('network');
  const [tgText, setTgText] = useState('');
  const cs = station || d?.stations[0]?.callsign || '';

  const act = (action: string, extra: Record<string, unknown> = {}, ok: Key = 'sim.done') =>
    run(() => api.post('/sim', { action, ...extra }).then(() => { sim.reload(); window.setTimeout(() => live.refreshStatus(), 300); }), ok);

  if (sim.error?.status === 404) return <div className="space-y-3"><PageHeader title={t('nav.simulator')} /><Empty>{t('sim.notSim')}</Empty></div>;

  return (
    <div className="space-y-3">
      <PageHeader title={t('nav.simulator')} sub={t('sim.sub')} actions={<SimBadge />} />
      <ErrorNote error={sim.error} />
      {d && (
        <div className="grid gap-3 lg:grid-cols-3">
          <Card title={t('sim.world')}>
            <div className="space-y-2.5" data-testid="sim-world">
              <Toggle checked={d.connected} label={t('sim.link')} onChange={(v) => act('link', { value: v ? 1 : 0 })} id="sim-link" />
              <Toggle checked={d.internet} label={t('sim.internet')} onChange={(v) => act('internet', { value: v ? 1 : 0 })} id="sim-internet" />
              <Toggle checked={d.auto_traffic} label={t('sim.traffic')} onChange={(v) => act('traffic', { value: v ? 1 : 0 })} id="sim-traffic" />
              <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); act('time_scale', { value: Number(scale || d.time_scale) }); }}>
                <label className="flex-1 space-y-0.5"><span className="label">{t('sim.timeScale')} (<Ltr>×{d.time_scale}</Ltr>)</span>
                  <input className="input font-mono" inputMode="decimal" dir="ltr" value={scale} placeholder={String(d.time_scale)} onChange={(e) => setScale(e.target.value)} /></label>
                <ActionButton type="submit" className="btn-sm h-[34px]">{t('c.apply')}</ActionButton>
              </form>
              <p className="text-[11px] text-faint"><Ltr>{Object.entries(d.counters).map(([k, v]) => `${k} ${v}`).join(' · ')}</Ltr></p>
            </div>
          </Card>

          <Card title={t('sim.inject')} className="lg:col-span-2">
            <div className="space-y-2.5">
              <div className="grid gap-2 sm:grid-cols-[10rem_1fr]">
                <label className="space-y-0.5"><span className="label">{t('sim.from')}</span>
                  <select className="input font-mono" dir="ltr" value={cs} onChange={(e) => setStation(e.target.value)} data-testid="sim-station">
                    {d.stations.map((s) => <option key={s.callsign} value={s.callsign}>{s.callsign}</option>)}</select></label>
                <label className="space-y-0.5"><span className="label">{t('sim.text')}</span>
                  <input className="input bidi" dir="auto" value={text} onChange={(e) => setText(e.target.value)} placeholder={t('sim.textPh')} data-testid="sim-text" /></label>
              </div>
              <div className="flex flex-wrap gap-1.5">
                <ActionButton className="btn-sm btn-primary" onClick={() => act('text', { station: cs, text: text || undefined })} data-testid="sim-act-text">{t('sim.aText')}</ActionButton>
                <span className="inline-flex items-center gap-1">
                  <ActionButton className="btn-sm" onClick={() => act('voice', { station: cs, value: Number(secs) || 3 })} data-testid="sim-act-voice">{t('sim.aVoice')}</ActionButton>
                  <input className="input w-14 py-1 text-xs" dir="ltr" inputMode="decimal" value={secs} onChange={(e) => setSecs(e.target.value)} aria-label={t('sim.seconds')} />
                  <span className="text-[11px] text-faint">s</span>
                </span>
                <ActionButton className="btn-sm" onClick={() => act('hd_live', { station: cs, value: Number(secs) || 3 })} data-testid="sim-act-hdlive">{t('sim.aHdLive')}</ActionButton>
                <ActionButton className="btn-sm" onClick={() => act('position', { station: cs })}>{t('sim.aPosition')}</ActionButton>
                <ActionButton className="btn-sm" onClick={() => act('duplicate', { station: cs, text: text || undefined })}>{t('sim.aDuplicate')}</ActionButton>
                <ActionButton className="btn-sm" onClick={() => act('invalid', { station: cs })}>{t('sim.aInvalid')}</ActionButton>
                <ActionButton className="btn-sm" onClick={() => act('out_of_order', { station: cs })}>{t('sim.aOoo')}</ActionButton>
                <ActionButton className="btn-sm" onClick={() => act('delayed', { station: cs, text: text || undefined, value: 30 })}>{t('sim.aDelayed')}</ActionButton>
              </div>
              <div className="overflow-x-auto">
                <table className="tbl">
                  <thead><tr><th>{t('st.callsign')}</th><th>{t('st.name')}</th><th>{t('st.battery')}</th><th>{t('map.speed')}</th><th>GPS</th></tr></thead>
                  <tbody>{d.stations.map((s) => (
                    <tr key={s.callsign}><td><Ltr className="font-mono">{s.callsign}</Ltr></td><td><bdi>{s.name}</bdi></td><td className="num">{s.battery_pct.toFixed(0)}%</td>
                      <td className="num"><Ltr>{(s.speed_mps * 3.6).toFixed(1)} km/h</Ltr></td>
                      <td><Toggle checked={s.gps_ok} label={s.gps_ok ? t('sim.gpsOk') : t('sim.gpsLost')} onChange={(v) => act('gps', { station: s.callsign, value: v ? 1 : 0 })} /></td></tr>
                  ))}</tbody>
                </table>
              </div>
            </div>
          </Card>

          <Card title={t('tm.demo')} className="lg:col-span-3">
            <div className="flex flex-wrap items-center gap-2" data-testid="tm-demo">
              <SimBadge />
              <p className="min-w-0 flex-1 text-[13px] text-muted">{t('tm.demoNote')}</p>
              <ActionButton className="btn-sm btn-primary" data-testid="tm-demo-run"
                onClick={() => run(() => api.post('/telemetry/demo', {}).then(() => live.refreshStatus()), 'tm.demoDone')}>{t('tm.demoRun')}</ActionButton>
              <Link className="btn btn-sm" to="/stations/N0FIELD">{t('tm.open')}</Link>
            </div>
          </Card>
          <Card title={t('sim.telegram')}>
            <div className="space-y-2.5">
              <div className="flex items-end gap-1.5">
                <label className="w-16 space-y-0.5"><span className="label">n</span><input className="input font-mono" dir="ltr" value={failN} onChange={(e) => setFailN(e.target.value)} /></label>
                <label className="flex-1 space-y-0.5"><span className="label">{t('sim.failKind')}</span>
                  <select className="input" value={failKind} onChange={(e) => setFailKind(e.target.value)} dir="ltr">
                    <option value="network">network</option><option value="maybe_sent">maybe_sent</option><option value="429">429</option></select></label>
                <ActionButton className="btn-sm h-[34px] btn-warn" onClick={() => act('telegram_fail', { value: Number(failN) || 1, text: failKind })}>{t('sim.aFail')}</ActionButton>
              </div>
              <form className="flex items-end gap-1.5" onSubmit={(e) => { e.preventDefault(); act('telegram_user_text', { text: tgText || undefined }); setTgText(''); }}>
                <label className="flex-1 space-y-0.5"><span className="label">{t('sim.tgUser')}</span>
                  <input className="input bidi" dir="auto" value={tgText} onChange={(e) => setTgText(e.target.value)} placeholder="שלום מהטלגרם" /></label>
                <ActionButton type="submit" className="btn-sm h-[34px]">{t('msg.send')}</ActionButton>
              </form>
            </div>
          </Card>

          <Card title={t('sim.txLog')} bodyClass="px-0 pb-1">
            {d.tx_log.length === 0 ? <Empty>{t('c.none')}</Empty> : (
              <ul className="max-h-64 divide-y divide-line/60 overflow-y-auto text-[12px]">
                {[...d.tx_log].reverse().map((x, i) => <li key={i} className="px-3 py-1"><Ltr className="text-muted">{fmtTime(Number(x.at), locale)} {String(x.kind ?? '')} → {String(x.dst ?? '')}</Ltr>{x.text ? <p className="bidi" dir="auto">{String(x.text)}</p> : null}</li>)}
              </ul>
            )}
          </Card>
          <Card title={t('sim.tgSent')} bodyClass="px-0 pb-1">
            {d.telegram_sent.length === 0 ? <Empty>{t('c.none')}</Empty> : (
              <ul className="max-h-64 divide-y divide-line/60 overflow-y-auto text-[12px]">
                {[...d.telegram_sent].reverse().map((x, i) => <li key={i} className="px-3 py-1"><span className="text-muted"><Ltr>{fmtTime(Number(x.at), locale)} {String(x.method)}</Ltr></span> <Chip tone="sim">{t('tg.mock')}</Chip>{x.text ? <p className="bidi" dir="auto">{String(x.text)}</p> : null}</li>)}
              </ul>
            )}
          </Card>
        </div>
      )}
    </div>
  );
}
