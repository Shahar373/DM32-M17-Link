// SPDX-License-Identifier: MIT
// Radio control. A control is rendered ONLY when the backend reports the capability. The backend kind is read-only:
// switching from the simulator to hardware needs the configuration file and a restart (deliberately no hot switch).
import { Fragment, useState } from 'react';
import { api } from '../api/client';
import { live, useEvents, useLive, useResource, useTick } from '../api/live';
import type { Radio as R, RadioStop, TxGate } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { ActionButton, Card, Chip, Confirm, Dot, Empty, ErrorNote, Ltr, PageHeader, SimBadge, Stat, Toggle, useAction, useToast } from '../components/ui';
import { radioTone, txView } from '../components/StatusBar';
import { Sparkline } from '../components/charts';
import { Icon } from '../components/Icon';
import { AutonomyCard } from '../components/Autonomy';
import { ChannelActivityCard, TimingCard } from '../components/RadioDiagnostics';
import { ReceiversCard } from '../components/Receivers';
import { ProtocolsCard } from '../components/Protocols';
import { Dm32Card } from '../components/Dm32Card';
import { fmtAgo, fmtClock, fmtDbm, fmtFreq, fmtTime, fmtDb, cls } from '../lib/format';
import { stopText } from '../lib/radioStop';
import { codeText } from '../lib/errors';
import type { Key } from '../i18n/en';

interface Rx { at: number; kind: string; src: string; rssi: number | null; snr: number | null }

export default function Radio() {
  const { t, locale } = usePrefs();
  const lv = useLive();
  useTick(1000);
  // the interval: the channel clearing raises no event, and a short busy can fall between two status samples
  const r = useResource<R>('/radio', { events: ['radio.', 'status'], debounce: 600, interval: 3000 });
  const [rx, setRx] = useState<Rx[]>([]);
  const [confirmArm, setConfirmArm] = useState(false);
  const run = useAction();
  const toast = useToast();
  useEvents(['radio.rx'], (e) => setRx((x) => [...x.slice(-59), { at: e.ts, kind: e.data?.kind, src: e.data?.src,
    rssi: e.data?.signal?.rssi_dbm ?? null, snr: e.data?.signal?.snr_db ?? null }]));
  const d = r.data;
  const cap = (k: string) => d?.capabilities?.[k] === true;
  const tx = txView(lv.status, lv.statusAt);
  const gate = lv.status?.radio.tx ?? d?.gate;
  const after = () => { r.reload(); live.refreshStatus(); };
  // "disarmed" for the Gateway's own gate; about the radio only what the radio said
  const stopRadio = async (path: string, ok: Key) => {
    const g = await run(() => api.post<TxGate & { radio_stop?: RadioStop | null }>(path));
    if (g) toast(!g.radio_stop || g.radio_stop.state === 'confirmed' ? 'ok' : 'bad', g.radio_stop ? `${t(ok)}. ${stopText(t, g.radio_stop)}` : t(ok));
    after();
  };
  const stop = lv.status?.radio.stop ?? d?.stop;
  const stateKey = `rstate.${d?.health.state}` as Key;

  return (
    <div className="space-y-3">
      <PageHeader title={t('nav.radio')} sub={t('radio.sub')} actions={d?.capabilities.simulated ? <SimBadge /> : undefined} />
      <ErrorNote error={r.error} />
      {d && (
        <>
          <div className="grid gap-3 lg:grid-cols-3">
            <Card title={t('radio.identity')}>
              <dl className="kv" data-testid="radio-identity">
                <dt>{t('radio.backend')}</dt><dd><Ltr className="font-mono">{d.identity.backend}</Ltr></dd>
                <dt>{t('radio.model')}</dt><dd><bdi>{d.identity.model || '—'}</bdi></dd>
                <dt>{t('radio.physical')}</dt><dd>{d.identity.physical ? <Chip tone="warn">{t('radio.physicalYes')}</Chip> : <Chip tone="sim">{t('radio.physicalNo')}</Chip>}</dd>
                <dt>{t('radio.driver')}</dt><dd><Ltr>{d.identity.driver || '—'}</Ltr></dd>
                <dt>{t('radio.serial')}</dt><dd><Ltr>{d.identity.serial || '—'}</Ltr></dd>
                <dt>{t('radio.firmware')}</dt><dd><Ltr>{d.identity.firmware || '—'}</Ltr></dd>
                <dt>{t('radio.device')}</dt><dd>{d.device_ready[0] ? <Chip tone="ok">{t('c.ready')}</Chip> : <Chip tone="bad" title={d.device_ready[1]}>{t('c.notReady')}</Chip>}</dd>
              </dl>
              <div className="mt-3 rounded-md border border-line bg-panel2 p-2 text-xs" data-testid="backend-readonly">
                <div className="mb-1 font-medium text-muted">{t('radio.configured')}: <Ltr className="font-mono text-fg">{d.configured_backend}</Ltr></div>
                <div className="flex flex-wrap gap-1">
                  {d.available_backends.map((b) => <Chip key={b.kind} tone={b.kind === d.configured_backend ? 'accent' : 'muted'}><Ltr>{b.kind}</Ltr>{b.physical ? ` · ${t('radio.hw')}` : ''}</Chip>)}
                </div>
                <p className="mt-1.5 text-faint">{t('radio.backendNote')}</p>
              </div>
            </Card>

            <Card title={t('radio.connection')} actions={cap('reconnect') && (
              <ActionButton className="btn-sm" data-cap="reconnect" onClick={() => run(() => api.post('/radio/reconnect').then(after), 'radio.reconnected')}>
                <Icon name="refresh" size={13} />{t('radio.reconnect')}</ActionButton>)}>
              <div className="mb-2 flex items-center gap-2 text-[15px] font-semibold"><Dot tone={radioTone(d.health.state)} />{t(stateKey) === stateKey ? d.health.state : t(stateKey)}</div>
              <dl className="kv">
                <dt>{t('radio.since')}</dt><dd>{fmtTime(d.health.since, locale)} <span className="text-faint">({fmtAgo(d.health.since, t)})</span></dd>
                <dt>{t('radio.frequency')}</dt><dd><Ltr className="font-mono">{fmtFreq(d.health.config?.frequency_hz ?? d.frequency_hz)}</Ltr>
                  {d.configured_backend === 'dm32' && <span className="block text-xs text-faint" data-testid="freq-from-config">{t('radio.freqConfig')}</span>}</dd>
                {d.can != null && <><dt>CAN</dt><dd><Ltr>{d.can}</Ltr></dd></>}
                {cap('channel_occupancy') && <><dt>{t('radio.channel')}</dt><dd data-cap="channel_occupancy">{d.health.channel_busy == null ? '—' : d.health.channel_busy ? <Chip tone="warn">{t('radio.busy')}</Chip> : <Chip tone="ok">{t('radio.clear')}</Chip>}</dd></>}
                <dt>{t('radio.lastError')}</dt><dd className={d.health.last_error ? 'text-bad' : 'text-faint'}><bdi>{d.health.last_error || t('c.none')}</bdi></dd>
              </dl>
              <div className="mt-2 flex flex-wrap gap-1" aria-label={t('radio.caps')}>
                {Object.entries(d.capabilities).filter(([k, v]) => typeof v === 'boolean' && k !== 'simulated').map(([k, v]) => (
                  <Chip key={k} tone={v ? 'ok' : 'muted'} className={v ? '' : 'line-through opacity-70'}><Ltr>{k}</Ltr></Chip>
                ))}
              </div>
            </Card>

            <Card title={t('radio.txGate')}>
              <div className="mb-2 flex items-center gap-2"><Chip tone={tx.tone} dot className="text-[13px]">{t(tx.key)}{tx.remaining != null && <span className="ms-1 font-mono" dir="ltr">{fmtClock(tx.remaining)}</span>}</Chip></div>
              {tx.key.startsWith('tx.sim') && <p className="mb-2 text-[12px] text-sim" data-testid="tx-sim-note">{t('tx.simNote')}</p>}
              <dl className="kv">
                <dt>{t('radio.txEnabled')}</dt><dd>{gate?.tx_enabled ? t('c.yes') : t('c.no')}</dd>
                <dt>{t('radio.armedBy')}</dt><dd><bdi>{gate?.armed_by || '—'}</bdi></dd>
                <dt>{t('radio.txHour')}</dt><dd><Ltr>{gate?.tx_last_hour ?? '—'} / {gate?.max_tx_per_hour ?? '—'}</Ltr></dd>
                <dt>{t('radio.txCheck')}</dt><dd>{d.tx_check.allowed ? <Chip tone="ok">{t('tx.allowed')}</Chip> : <Chip tone="bad" title={d.tx_check.reason}>{codeText(t, d.tx_check.reason)}</Chip>}</dd>
                {d.tx_check.detail && <><dt>{t('c.detail')}</dt><dd className="text-muted"><bdi>{d.tx_check.detail}</bdi></dd></>}
              </dl>
              {cap('rx_only') ? <p className="mt-3 text-xs text-warn" data-testid="radio-rx-only">{t('rxo.banner')}</p> : (<>
              <div className="mt-3 flex flex-wrap items-center gap-2">
                {gate?.armed ? (
                  <ActionButton className="btn-sm" onClick={() => stopRadio('/radio/disarm', 'radio.disarmed')} data-testid="disarm">{t('radio.disarm')}</ActionButton>
                ) : (
                  <ActionButton className="btn-sm btn-warn" onClick={() => setConfirmArm(true)} data-testid="arm">{t('radio.arm')}</ActionButton>
                )}
                <Toggle checked={!!gate?.inhibited} label={t('radio.inhibit')} disabled={false}
                  onChange={(on) => on ? stopRadio('/radio/inhibit?on=true', 'radio.inhibited') : run(() => api.post(`/radio/inhibit?on=${on}`).then(after), 'radio.uninhibited')} id="inhibit" />
              </div>
              {stop && (stop.state !== 'confirmed' || (stop.reason !== 'connected' && !gate?.armed)) && <p className={cls('mt-2 text-[12px]', stop.state === 'confirmed' ? 'text-muted' : 'font-medium text-bad')} role="status"
                data-testid="radio-stop" data-state={stop.state}>{stopText(t, stop)}{stop.ended_at && <span className="text-faint"> ({fmtAgo(stop.ended_at, t)})</span>}</p>}
              <p className="mt-2 text-[11px] text-faint">{t('radio.inhibitNote')}{cap('tx_inhibit') ? '' : ` ${t('radio.noDeviceInhibit')}`}</p>
              </>)}
            </Card>
          </div>

          {!cap('rx_only') && <AutonomyCard />}

          <div className="grid gap-3 lg:grid-cols-2">
            <Dm32Card />
            <ReceiversCard />
            <ChannelActivityCard d={d} />
            <TimingCard d={d} />
          </div>

          <div className="grid gap-3 lg:grid-cols-3">
            <RadioConfig d={d} onDone={after} />
            <Card title={t('radio.signal')}>
              {cap('signal_quality') ? (
                rx.length === 0 ? <Empty>{t('radio.waitRx')}</Empty> : (
                  <div className="space-y-2" data-cap="signal_quality">
                    <div className="grid grid-cols-2 gap-2">
                      <Stat label="RSSI" value={fmtDbm(rx[rx.length - 1].rssi)} />
                      <Stat label="SNR" value={fmtDb(rx[rx.length - 1].snr)} />
                    </div>
                    {/* G9: SDR receivers report SNR; RSSI stays empty unless the receiver is calibrated */}
                    {rx.some((x) => x.rssi != null)
                      ? <div className="text-accent"><Sparkline values={rx.map((x) => x.rssi)} width={300} height={36} className="w-full" label="RSSI" /></div>
                      : <div className="text-accent"><Sparkline values={rx.map((x) => x.snr)} width={300} height={36} className="w-full" label="SNR" /></div>}
                    <ul className="max-h-32 space-y-0.5 overflow-y-auto text-[12px]">
                      {[...rx].reverse().slice(0, 12).map((x, i) => (
                        <li key={i} className="flex gap-2"><span className="num text-faint">{fmtTime(x.at, locale)}</span><Ltr className="w-16 font-mono">{x.src}</Ltr><span className="text-muted">{x.kind}</span><Ltr className="ms-auto">{x.rssi != null ? fmtDbm(x.rssi) : `SNR ${fmtDb(x.snr)}`}</Ltr></li>
                      ))}
                    </ul>
                  </div>
                )
              ) : <Empty>{t('radio.noSignalCap')}</Empty>}
            </Card>
            <Card title={t('radio.counters')}>
              <Counters c={d.health.counters} />
              {d.health.modem && <details className="mt-2 text-xs"><summary className="cursor-pointer text-muted">{t('radio.modem')}</summary><pre className="mt-1 overflow-x-auto text-[11px] text-muted" dir="ltr">{JSON.stringify(d.health.modem, null, 1)}</pre></details>}
            </Card>
          </div>

          <ProtocolsCard />

          <Card title={t('radio.scheduler')} bodyClass="space-y-3">
            <div className="grid grid-cols-3 gap-3 sm:grid-cols-6">
              {Object.entries(d.scheduler.stats).map(([k, v]) => <Stat key={k} label={<Ltr>{k}</Ltr>} value={typeof v === 'number' && !Number.isInteger(v) ? v.toFixed(1) : v} />)}
            </div>
            <p className="text-[11px] text-faint">{t('radio.limits', { tx: d.scheduler.limits.max_tx_seconds, voice: d.scheduler.limits.max_voice_seconds, gap: d.scheduler.limits.min_gap_s })}</p>
            {d.scheduler.on_air && <p className="text-[13px] text-bad blink">{t('tx.onAir')}: <Ltr>{JSON.stringify(d.scheduler.on_air)}</Ltr></p>}
            {d.scheduler.queue.length === 0 ? <Empty>{t('radio.queueEmpty')}</Empty> : (
              <div className="overflow-x-auto"><table className="tbl" data-testid="radio-queue">
                <thead><tr><th>{t('radio.ref')}</th><th>{t('radio.kind')}</th><th>{t('radio.dst')}</th><th>{t('radio.airtime')}</th><th /></tr></thead>
                <tbody>{d.scheduler.queue.map((q) => (
                  <tr key={q.ref}><td><Ltr className="font-mono text-[11px]">{q.ref.slice(0, 10)}</Ltr></td><td>{q.kind}</td><td><Ltr className="font-mono">{q.dst ?? '—'}</Ltr></td>
                    <td className="num">{q.airtime_s != null ? `${q.airtime_s.toFixed(1)} s` : '—'}</td>
                    <td className="text-end"><ActionButton className="btn-sm" onClick={() => run(() => api.post(`/radio/queue/${encodeURIComponent(q.ref)}/cancel`).then(after), 'msg.cancelled')}>{t('c.cancel')}</ActionButton></td></tr>
                ))}</tbody>
              </table></div>
            )}
            {d.scheduler.last_result && <p className="text-[12px] text-muted">{t('radio.lastTx')}: {fmtTime(d.scheduler.last_result.at, locale)} · <span className={d.scheduler.last_result.ok ? 'text-ok' : 'text-bad'}>{d.scheduler.last_result.ok ? t('c.ok') : t('c.failed')}</span> · <bdi>{d.scheduler.last_result.detail}</bdi></p>}
          </Card>
        </>
      )}

      <Confirm open={confirmArm} title={t('radio.armTitle')} confirmLabel={t('radio.arm')} danger={!!d?.physical}
        onCancel={() => setConfirmArm(false)}
        onConfirm={() => { setConfirmArm(false); run(() => api.post('/radio/arm').then(after), 'radio.armed'); }}
        body={<>
          {d?.physical ? <p className="rounded border border-bad/50 bg-bad/10 p-2 font-semibold text-bad" data-testid="arm-physical-warning">{t(d.configured_backend === 'dm32' ? 'radio.armDm32' : 'radio.armPhysical')}</p>
            : <p className="rounded border border-sim/50 bg-sim/10 p-2 text-sim">{t('radio.armSim')}</p>}
          <p>{t('radio.armBody', { m: Math.round(((lv.status?.radio.tx.arm_remaining_s ?? 0) || 600) / 60) })}</p>
        </>} />
    </div>
  );
}

function Counters({ c }: { c: Record<string, number> }) {
  const { t } = usePrefs();
  const errs = ['rx_invalid', 'rx_duplicates', 'tx_failed', 'reconnects', 'crc_errors', 'sync_errors', 'decode_errors'];
  const entries = Object.entries(c ?? {});
  if (!entries.length) return <Empty>{t('c.none')}</Empty>;
  const dec = entries.filter(([k]) => !errs.includes(k)), er = entries.filter(([k]) => errs.includes(k));
  return (
    <div className="space-y-2" data-testid="radio-counters">
      <div><h3 className="mb-1 text-[11px] text-muted">{t('radio.decoder')}</h3>
        <dl className="kv">{dec.map(([k, v]) => <Fragment key={k}><dt><Ltr>{k}</Ltr></dt><dd>{v}</dd></Fragment>)}</dl></div>
      <div><h3 className="mb-1 text-[11px] text-muted">{t('radio.errors')}</h3>
        <dl className="kv">{er.map(([k, v]) => <Fragment key={k}><dt><Ltr>{k}</Ltr></dt><dd className={cls(v > 0 && 'text-warn')}>{v}</dd></Fragment>)}</dl></div>
    </div>
  );
}

const FIELDS: { cap: string; key: string; label: Key; unit: string; step: number; scale: number }[] = [
  { cap: 'frequency_control', key: 'frequency_hz', label: 'radio.frequency', unit: 'MHz', step: 0.0125, scale: 1e6 },
  { cap: 'gain_control', key: 'rx_gain_db', label: 'radio.rxGain', unit: 'dB', step: 1, scale: 1 },
  { cap: 'tx_power_control', key: 'tx_attenuation_db', label: 'radio.txAtt', unit: 'dB', step: 1, scale: 1 },
  { cap: 'frequency_correction', key: 'freq_correction_hz', label: 'radio.freqCorr', unit: 'Hz', step: 1, scale: 1 },
];

function RadioConfig({ d, onDone }: { d: R; onDone: () => void }) {
  const { t } = usePrefs();
  const run = useAction();
  const fields = FIELDS.filter((f) => d.capabilities[f.cap] === true);
  const [vals, setVals] = useState<Record<string, string>>({});
  return (
    <Card title={t('radio.config')}>
      {fields.length === 0 ? <Empty>{t('radio.noConfig')}</Empty> : (
        <div className="space-y-2" data-testid="radio-config">
          {fields.map((f) => {
            const cur = d.health.config?.[f.key];
            const shown = cur == null ? '' : String(f.scale === 1 ? cur : (cur / f.scale).toFixed(6));
            const v = vals[f.key] ?? shown;
            return (
              <form key={f.key} data-cap={f.cap} className="flex items-end gap-2" onSubmit={(e) => {
                e.preventDefault();
                const n = Number(v);
                if (!Number.isFinite(n)) return;
                const value = f.scale === 1 ? n : Math.round(n * f.scale);
                run(() => api.post('/radio/config', { values: { [f.key]: value } }).then(() => { setVals((x) => { const y = { ...x }; delete y[f.key]; return y; }); onDone(); }), 'radio.applied');
              }}>
                <label className="min-w-0 flex-1 space-y-0.5">
                  <span className="label">{t(f.label)} <span className="text-faint">({f.unit})</span></span>
                  <input className="input font-mono" inputMode="decimal" dir="ltr" value={v} step={f.step} onChange={(e) => setVals((x) => ({ ...x, [f.key]: e.target.value }))} />
                </label>
                <ActionButton type="submit" className="btn-sm h-[34px]" disabled={v === shown}>{t('c.apply')}</ActionButton>
              </form>
            );
          })}
          <p className="text-[11px] text-faint">{t('radio.configNote')}</p>
        </div>
      )}
    </Card>
  );
}
