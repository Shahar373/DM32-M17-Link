// SPDX-License-Identifier: MIT
// HD DATA: send and follow transfers, read what arrived. The four ways a transfer can end (delivered, interrupted, failed, unknown) differ in
// word, sign and colour, and each says in one sentence what it means and what to do. Receive only (a DM32): nothing can be sent.
import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { API, api } from '../api/client';
import { useResource } from '../api/live';
import type { HdData as Hd, HdReceived, HdTransfer } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { cls, fmtAgo, fmtBytes, fmtClock, fmtCoord, fmtDateTime, fmtDur } from '../lib/format';
import { label } from '../lib/labels';
import { toWav8k } from '../lib/wav';
import { ActionButton, Card, Chip, Confirm, Empty, ErrorNote, Ltr, PageHeader, Segmented, SimBadge, useAction, useToast, type Tone } from '../components/ui';
import { Icon } from '../components/Icon';
import { ProtocolsCard } from '../components/Protocols';
import type { Key } from '../i18n/en';

const LOOK: Record<string, [Tone, string, string?]> = {
  QUEUED: ['idle', '…'], HELD: ['warn', '‖'], SENDING: ['info', '▲'], WAITING: ['info', '◷'], DELIVERED: ['ok', '✓'],
  INTERRUPTED: ['accent', '!'], REJECTED: ['bad', '✕'], UNKNOWN: ['warn', '?', 'border-dashed'], CANCELLED: ['idle', '■'] };
const LEGEND = ['DELIVERED', 'INTERRUPTED', 'REJECTED', 'UNKNOWN'];
const CODECS: Record<string, string> = { imbe_4400: 'IMBE 4400', opus_6000: 'Opus 6000', opus_8000: 'Opus 8000', opus_12000: 'Opus 12000', opus_16000: 'Opus 16000' };
const EXAMPLES = ['text', 'position', 'telemetry', 'file', 'voice_imbe', 'voice_opus'];
const note = 'rounded border px-2.5 py-1.5 text-[13px]';

function HdState({ state }: { state: string }) {
  const { t } = usePrefs();
  const [tone, sign, extra] = LOOK[state] ?? ['idle', ''];
  return <span data-state={state}><Chip tone={tone} className={cls('!text-[12px]', extra)}><span aria-hidden className="w-3 text-center">{sign}</span>{label(t, 'hd.s', state)}</Chip></span>;
}

function Bar({ percent, tone, name }: { percent: number; tone: string; name: string }) {
  return (
    <div role="progressbar" aria-label={name} aria-valuenow={percent} aria-valuemin={0} aria-valuemax={100} className="h-2 overflow-hidden rounded-full bg-raised">
      <div className={cls('h-full rounded-full', tone)} style={{ width: `${percent}%` }} />
    </div>
  );
}

export default function HdData() {
  const { t } = usePrefs();
  const r = useResource<Hd>('/hddata', { events: ['hddata.'], debounce: 200, interval: 5000 });
  const run = useAction();
  const d = r.data;
  const act = (path: string, ok?: Key) => run(() => api.post(path).then(() => r.reload()), ok);
  const rxOnly = d?.info.stage === 'receive_only';
  return (
    <div className="space-y-3">
      <PageHeader title={t('nav.hddata')} sub={t('hd.sub')}
        actions={d?.info.running && <>{d.info.simulated && <SimBadge />}{rxOnly && <Chip tone="warn" className="uppercase">{t('hd.rxOnly')}</Chip>}</>} />
      <ErrorNote error={r.error} />
      {d && !d.info.running && (
        <Card title={t(d.info.enabled ? 'hd.notRunning' : 'hd.off')}>
          <p className="text-[13px]" data-testid="hd-off">{t(d.info.enabled ? 'hd.notRunningWhy' : 'hd.offWhy')}</p>
          {d.info.reason && <p className="mt-1 text-xs text-faint"><bdi>{d.info.reason}</bdi></p>}
        </Card>
      )}
      {d?.info.running && (
        <>
          <p className={cls(note, d.info.simulated ? 'border-sim/40 bg-sim/10 text-sim' : 'border-warn/40 bg-warn/10 text-warn')} data-testid="hd-stage">
            {d.info.simulated && t('hd.stageSim')} {rxOnly ? t('hd.stageRx') : d.info.real_transmission ? t('hd.stageReal') : ''}
          </p>
          {!rxOnly && !d.info.tx.possible && <p className={cls(note, 'border-warn/40 bg-warn/10 text-warn')} role="status" data-testid="hd-tx-problem" data-problem={d.info.tx.problem}>
            <b>{t(d.info.tx.locked ? 'hd.txLocked' : 'hd.txNow')}</b> {label(t, 'hd.tx', d.info.tx.problem)}</p>}
          {rxOnly && d.radio && (
            <p className="flex flex-wrap items-center gap-2 text-[13px]" data-testid="hd-radio">
              <Chip tone={d.radio.state === 'listening' ? 'ok' : d.radio.state === 'waiting' ? 'info' : 'warn'} dot>{label(t, 'hd.r', d.radio.state)}</Chip>
              <span className="text-muted">{label(t, 'hd.rw', d.radio.state)}</span>
              {d.radio.rx_gaps > 0 && <span className="text-xs text-faint">{t('hd.gaps', { n: d.radio.rx_gaps })}</span>}
            </p>
          )}
          <div className={cls('grid items-start gap-3', !rxOnly && 'lg:grid-cols-[minmax(0,22rem)_minmax(0,1fr)]')}>
            {!rxOnly && <Compose d={d} onSent={r.reload} />}
            <div className="min-w-0 space-y-3">
              {!rxOnly && (
                <Card title={t('hd.transfers')}>
                  {d.transfers.length === 0 ? <Empty>{t('hd.none')}</Empty> :
                    <ul className="divide-y divide-line/60" data-testid="hd-transfers">{[...d.transfers].reverse().map((x) => <Transfer key={x.id} x={x} act={act} />)}</ul>}
                </Card>
              )}
              <Received d={d} rxOnly={rxOnly} reload={r.reload} />
            </div>
          </div>
          <ProtocolsCard />
          <p className="text-xs text-faint" data-testid="hd-store">{t('hd.stored')} <Ltr>{fmtBytes(d.info.stored_bytes)} / {fmtBytes(d.info.max_store_bytes)}</Ltr></p>
          {!rxOnly && <Legend />}
          {d.info.simulated && <SimTools d={d} rxOnly={rxOnly} act={act} />}
        </>
      )}
    </div>
  );
}

function Legend() {
  const { t } = usePrefs();
  return (
    <Card title={t('hd.legend')}>
      <dl className="grid gap-2 sm:grid-cols-2">{LEGEND.map((s) => (
        <div key={s} className="flex gap-2 text-[13px]"><dt className="shrink-0"><HdState state={s} /></dt><dd className="text-muted">{t(`hd.m.${s}` as Key)}</dd></div>))}
      </dl>
    </Card>
  );
}

function SimTools({ d, rxOnly, act }: { d: Hd; rxOnly: boolean; act: (p: string, ok?: Key) => void }) {
  const { t } = usePrefs();
  return (
    <Card title={<>{t('hd.simTools')} <SimBadge small /></>}>
      <div className="flex flex-wrap items-center gap-1.5 text-[13px]" data-testid="hd-sim">
        <span className="text-muted">{t('hd.simReceive')}</span>
        {EXAMPLES.map((k) => <ActionButton key={k} className="btn-sm" data-testid={`hd-sim-${k}`} onClick={() => act(`/hddata/sim/${k}`, 'hd.simStarted')}>{t(`hd.x.${k}` as Key)}</ActionButton>)}
      </div>
      {!rxOnly && (
        <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[13px]">
          <span className="text-muted">{t('hd.link')}</span>
          {[...(d.links ?? []), 'off', 'refusing'].map((l) => (
            <ActionButton key={l} aria-pressed={d.link === l} className={cls('btn-sm', d.link === l && 'btn-primary')} data-testid={`hd-link-${l}`}
              onClick={() => act(`/hddata/link/${l}`)}>{t(`hd.l.${l}` as Key)}</ActionButton>))}
        </div>
      )}
    </Card>
  );
}

function Transfer({ x, act }: { x: HdTransfer; act: (p: string, ok?: Key) => void }) {
  const { t } = usePrefs();
  const [cancel, setCancel] = useState(false);
  const state = x.state === 'SENDING' && x.blocked && !x.bursts ? 'QUEUED' : x.state;      // nothing of it was on air yet
  const known = t(`hd.m.${state}` as Key);
  const tone = x.state === 'DELIVERED' ? 'bg-ok' : x.state === 'REJECTED' ? 'bg-bad' : x.state === 'UNKNOWN' ? 'bg-warn' : 'bg-accent';
  return (
    <li className="space-y-1.5 py-2.5" data-testid="hd-transfer" data-id={x.id}>
      <div className="flex flex-wrap items-center gap-2 text-[13px]">
        <HdState state={state} />
        <span className="font-medium">{label(t, 'hd.k', x.kind)}</span>
        <span className="text-muted">{t('hd.to')} <Ltr className="font-mono">{x.peer}</Ltr></span>
        <span className="ms-auto text-[11px] text-faint">{fmtAgo(x.updated, t)}</span>
      </div>
      {x.title && <p className="truncate text-[13px] text-muted"><bdi>{x.title}</bdi></p>}
      <Bar percent={x.percent} tone={tone} name={t('hd.progress')} />
      <p className="flex flex-wrap gap-x-3 gap-y-0.5 text-xs text-muted">
        <span className="font-semibold text-fg"><Ltr>{x.percent}%</Ltr></span>
        <span>{t('hd.frames')} <Ltr>{x.confirmed}/{x.frames}</Ltr></span>
        {x.blocks > 1 && <span>{t('hd.block')} <Ltr>{x.block}/{x.blocks}</Ltr></span>}
        <span><Ltr>{fmtBytes(x.bytes_confirmed)} / {fmtBytes(x.bytes)}</Ltr></span>
        {x.rate_bps > 0 && <span><Ltr>{(x.rate_bps / 1000).toFixed(1)} kbit/s</Ltr></span>}
        {!!x.bursts && <span>{t('hd.bursts')} <Ltr>{x.bursts}</Ltr></span>}
        {!!x.repeats && <span>{t('hd.repeats')} <Ltr>{x.repeats}</Ltr></span>}
        {!x.final && !!x.missing?.length && <span>{t('hd.missing')} <Ltr>{x.missing.length}{x.missing.length <= 6 ? ` (${x.missing.map((n) => n + 1).join(', ')})` : ''}</Ltr></span>}
        {!x.final && x.eta_s != null && <span>{t('hd.eta')} {fmtDur(Math.ceil(x.eta_s), t)}</span>}
        {x.stage && !x.final && <span data-testid="hd-stage-of" data-stage={x.stage}>{label(t, 'hd.st', x.stage)}</span>}
      </p>
      <p className="text-[13px]" data-testid="hd-meaning">{known}{' '}
        {x.reason && <span className="text-muted">({label(t, 'hd.w', x.reason)})</span>}
        {x.blocked && <span className="text-warn"> {t('hd.blocked')}: {label(t, 'hd.w', x.blocked)}</span>}</p>
      <div className="flex flex-wrap gap-1.5">
        {x.state === 'HELD' && <ActionButton className="btn-sm btn-primary" data-testid="hd-release" onClick={() => act(`/hddata/${x.id}/release`)}>{t('hd.release')}</ActionButton>}
        {x.can_resume && <ActionButton className="btn-sm btn-primary" data-testid="hd-resume" onClick={() => act(`/hddata/${x.id}/resume`)}>{t('hd.resume')}</ActionButton>}
        {x.can_send_again && <ActionButton className="btn-sm" data-testid="hd-again" title={t('hd.againHint')} onClick={() => act(`/hddata/${x.id}/send-again`)}>{t('hd.again')}</ActionButton>}
        {!x.final && <ActionButton className="btn-sm" data-testid="hd-cancel" onClick={() => setCancel(true)}>{t('hd.cancel')}</ActionButton>}
      </div>
      <Confirm open={cancel} title={t('hd.cancelTitle')} body={<p>{t('hd.cancelBody')}</p>} confirmLabel={t('hd.cancel')} danger
        onCancel={() => setCancel(false)} onConfirm={() => { setCancel(false); act(`/hddata/${x.id}/cancel`); }} />
    </li>
  );
}

// ---- received ------------------------------------------------------------------------------------------------------------
function Received({ d, rxOnly, reload }: { d: Hd; rxOnly: boolean; reload: () => void }) {
  const { t, lang } = usePrefs();
  const run = useAction();
  const [del, setDel] = useState<HdReceived | null>(null);
  const loc = lang === 'he' ? 'he-IL' : 'en-GB';
  return (
    <Card title={t('hd.received')}>
      {(d.receiving ?? []).map((p, i) => (
        <div key={i} className="space-y-1 py-2 text-xs text-muted" data-testid="hd-receiving">
          <p>{t('hd.partial')} <Ltr className="font-mono">{p.peer}</Ltr> · <Ltr>{fmtBytes(p.held)} / {fmtBytes(p.bytes)}</Ltr> · {fmtAgo(Date.now() / 1000 - p.age_s, t)}</p>
          <Bar percent={p.percent} tone="bg-info" name={t('hd.partial')} />
        </div>))}
      {d.received.length === 0 ? <Empty>{t('hd.noneReceived')}</Empty> : (
        <ul className="divide-y divide-line/60" data-testid="hd-received">{[...d.received].reverse().map((o) => (
          <li key={o.id} className="space-y-1.5 py-2.5" data-testid="hd-object" data-kind={o.kind}>
            <div className="flex flex-wrap items-center gap-2 text-[13px]">
              <Chip tone="info">{label(t, 'hd.k', o.kind)}</Chip>
              <span className="text-muted">{t('hd.from')} <Ltr className="font-mono text-fg">{o.from}</Ltr></span>
              <span className="text-xs text-faint">{fmtDateTime(o.received, loc)} · <Ltr>{fmtBytes(o.bytes)}</Ltr></span>
              <ActionButton className="btn-sm btn-ghost ms-auto" title={t('hd.delete')} aria-label={t('hd.delete')} onClick={() => setDel(o)}><Icon name="x" size={14} /></ActionButton>
            </div>
            <Content o={o} codecs={d.info.voice_codecs} />
            {(rxOnly || !d.receipts) && <p className="text-[11px] text-warn" data-testid="hd-noreceipt">{t('hd.noReceipt')}</p>}
          </li>))}</ul>
      )}
      <Confirm open={!!del} title={t('hd.delete')} body={<p>{t('hd.deleteBody')}</p>} confirmLabel={t('hd.delete')} danger onCancel={() => setDel(null)}
        onConfirm={() => { const i = del?.id; setDel(null); run(() => api.del(`/hddata/received/${i}`).then(reload)); }} />
    </Card>
  );
}

function Content({ o, codecs }: { o: HdReceived; codecs: Record<string, boolean> }) {
  const { t, lang } = usePrefs();
  const v = o.value, codec = v.codec ?? '';
  const url = `${API}/hddata/received/${o.id}/content`;
  if (o.kind === 'text') return <p className="whitespace-pre-wrap break-words text-sm" dir="auto">{v.text}</p>;
  if (o.kind === 'file') return <a className="btn btn-sm max-w-full" href={url} download data-testid="hd-download"><Icon name="download" size={14} /><bdi className="truncate">{v.name}</bdi></a>;
  if (o.kind === 'voice') {
    return codecs[codec] ? (
      <div className="space-y-1">
        <audio controls preload="none" src={url} className="h-9 w-full max-w-md" data-testid="hd-play" />
        <p className="text-xs text-faint"><Ltr>{CODECS[codec] ?? codec} · {(v.duration_s ?? 0).toFixed(1)} s</Ltr></p>
      </div>) : <p className="text-xs text-warn">{t('hd.noCodec')} <Ltr>{CODECS[codec] ?? codec}</Ltr></p>;
  }
  if (o.kind === 'position') {
    return (
      <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px]">
        {v.latitude == null || v.longitude == null ? <span className="text-faint">{t('loc.hidden')}</span>
          : <Ltr className="font-mono">{fmtCoord(v.latitude, v.longitude)}</Ltr>}
        {v.altitude_m != null && <span><Ltr>{v.altitude_m} m</Ltr></span>}
        <span className="text-muted">{label(t, 'hd.p', v.position_source)}</span>
        <span className="text-muted">{v.fix_time ? `${t('hd.fixAt')} ${fmtDateTime(v.fix_time, lang === 'he' ? 'he-IL' : 'en-GB')}` : t('hd.fixUnknown')}</span>
        <Link className="btn btn-sm" to={`/map?station=${encodeURIComponent(o.from)}`} data-testid="hd-map"><Icon name="map" size={14} />{t('hd.onMap')}</Link>
      </p>);
  }
  if (o.kind === 'telemetry') {
    const rows: [Key, string][] = [['hd.t.battery', v.battery_pct != null ? `${v.battery_pct}%${v.battery_mv != null ? ` · ${(v.battery_mv / 1000).toFixed(2)} V` : ''}` : v.battery_mv != null ? `${(v.battery_mv / 1000).toFixed(2)} V` : ''],
      ['hd.t.sats', v.satellites != null ? String(v.satellites) : ''], ['hd.t.rssi', v.rssi_dbm != null ? `${v.rssi_dbm} dBm` : '']];
    return (
      <p className="flex flex-wrap gap-x-4 gap-y-1 text-[13px]">
        {rows.filter(([, x]) => x).map(([k, x]) => <span key={k}><span className="text-muted">{t(k)}</span> <Ltr>{x}</Ltr></span>)}
        {v.gps != null && <span><span className="text-muted">GPS</span> {label(t, 'hd.g', v.gps)}</span>}
        {v.uptime_s != null && <span><span className="text-muted">{t('hd.t.uptime')}</span> {fmtDur(v.uptime_s, t)}</span>}
      </p>);
  }
  return <p className="text-xs text-faint">{t('hd.otherKind')}</p>;
}

// ---- sending --------------------------------------------------------------------------------------------------------------
type Kind = 'text' | 'voice' | 'file' | 'position' | 'telemetry';

function Compose({ d, onSent }: { d: Hd; onSent: () => void }) {
  const { t } = usePrefs();
  const run = useAction();
  const [kind, setKind] = useState<Kind>('text');
  const [to, setTo] = useState('');
  const fixed = d.info.source === 'simulator', dest = fixed ? '' : to.trim().toUpperCase();
  const allowed = d.info.tx.possible && (fixed || !dest || /^[A-Z0-9/.-]{3,9}$/.test(dest));
  const [text, setText] = useState('');
  const [lat, setLat] = useState(''), [lon, setLon] = useState('');
  const [bat, setBat] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [working, setBusy] = useState(false);
  const busy = working || !allowed;
  const send = async (path: string, body: FormData | Record<string, unknown>, done: () => void) => {
    if (dest) { if (body instanceof FormData) body.append('to', dest); else body = { ...body, to: dest }; }
    setBusy(true);
    const ok = await run(() => api.post(`/hddata/${path}`, body), 'hd.queued');
    setBusy(false);
    if (ok) { done(); onSent(); }
  };
  const form = (name: string, b: Blob, fn: string, extra: Record<string, string> = {}) => {
    const f = new FormData();
    f.append(name, b, fn);
    Object.entries(extra).forEach(([k, v]) => f.append(k, v));
    return f;
  };
  const num = (s: string, max: number) => s.trim() !== '' && Number.isFinite(+s) && Math.abs(+s) <= max;
  const go = 'btn-primary', icon = <Icon name="send" size={14} flip />;
  return (
    <Card title={<>{t('hd.send')} {t('hd.to')} <Ltr className="font-mono normal-case">{dest || d.partner}</Ltr></>}>
      <div className="space-y-2.5" data-testid="hd-compose">
        {!fixed && <label className="block"><span className="label">{t('hd.dest')}</span><input className="input font-mono" dir="ltr" maxLength={9} value={to} placeholder={d.partner}
          onChange={(e) => setTo(e.target.value)} data-testid="hd-to" /></label>}
        <div className="overflow-x-auto"><Segmented<Kind> value={kind} onChange={setKind} label={t('hd.what')}
          options={(['text', 'voice', 'file', 'position', 'telemetry'] as Kind[]).map((k) => ({ value: k, label: t(`hd.k.${k}` as Key) }))} /></div>
        {kind === 'text' && <>
          <textarea className="input min-h-[96px]" dir="auto" value={text} onChange={(e) => setText(e.target.value)} placeholder={t('hd.textHint')} aria-label={t('hd.k.text')} data-testid="hd-text" />
          <ActionButton className={go} disabled={!text.trim() || busy} data-testid="hd-send-text" onClick={() => send('text', { text }, () => setText(''))}>{icon}{t('hd.sendBtn')}</ActionButton>
        </>}
        {kind === 'position' && <>
          <div className="grid grid-cols-2 gap-2">
            <label><span className="label">{t('hd.lat')}</span><input className="input font-mono" dir="ltr" inputMode="decimal" value={lat} onChange={(e) => setLat(e.target.value)} data-testid="hd-lat" /></label>
            <label><span className="label">{t('hd.lon')}</span><input className="input font-mono" dir="ltr" inputMode="decimal" value={lon} onChange={(e) => setLon(e.target.value)} data-testid="hd-lon" /></label>
          </div>
          <p className="text-[11px] text-faint">{t('hd.posNote')}</p>
          <ActionButton className={go} disabled={!num(lat, 90) || !num(lon, 180) || busy} data-testid="hd-send-position" onClick={() => send('position', { lat: +lat, lon: +lon }, () => {})}>{icon}{t('hd.sendBtn')}</ActionButton>
        </>}
        {kind === 'telemetry' && <>
          <label className="block"><span className="label">{t('hd.t.battery')} (%)</span><input className="input font-mono" dir="ltr" inputMode="numeric" value={bat} onChange={(e) => setBat(e.target.value)} data-testid="hd-bat" /></label>
          <ActionButton className={go} disabled={!/^\d{1,3}$/.test(bat) || +bat > 100 || busy} data-testid="hd-send-telemetry" onClick={() => send('telemetry', { battery_pct: +bat }, () => {})}>{icon}{t('hd.sendBtn')}</ActionButton>
        </>}
        {kind === 'file' && <>
          <label className="btn w-full justify-center"><Icon name="upload" size={14} /><bdi className="truncate">{file ? `${file.name} (${fmtBytes(file.size)})` : t('hd.pickFile')}</bdi>
            <input type="file" className="sr-only" data-testid="hd-file" onChange={(e) => { setFile(e.target.files?.[0] ?? null); e.target.value = ''; }} /></label>
          <p className={cls('text-[11px]', file && file.size > d.info.max_file_bytes ? 'text-bad' : 'text-faint')}>{t('hd.fileMax')} <Ltr>{fmtBytes(d.info.max_file_bytes)}</Ltr></p>
          <ActionButton className={go} disabled={!file || !file.size || file.size > d.info.max_file_bytes || busy} data-testid="hd-send-file"
            onClick={() => file && send('file', form('file', file, file.name), () => setFile(null))}>{icon}{t('hd.sendBtn')}</ActionButton>
        </>}
        {kind === 'voice' && <Voice d={d} busy={busy} send={(wav, codec, done) => send('voice', form('audio', wav, 'voice.wav', { codec }), done)} />}
      </div>
    </Card>
  );
}

function Voice({ d, busy, send }: { d: Hd; busy: boolean; send: (wav: Blob, codec: string, done: () => void) => void }) {
  const { t } = usePrefs();
  const toast = useToast();
  const usable = Object.keys(CODECS).filter((c) => d.info.voice_codecs[c]);
  const [codec, setCodec] = useState(usable[0] ?? '');
  const [rec, setRec] = useState<MediaRecorder | null>(null);
  const [secs, setSecs] = useState(0);
  const [wav, setWav] = useState<Blob | null>(null);
  const alive = useRef(true);
  const url = useMemo(() => (wav ? URL.createObjectURL(wav) : ''), [wav]);
  useEffect(() => () => { if (url) URL.revokeObjectURL(url); }, [url]);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  useEffect(() => () => { if (rec && rec.state !== 'inactive') rec.stop(); }, [rec]);
  const max = d.info.max_voice_s;
  const canRecord = window.isSecureContext && !!navigator.mediaDevices?.getUserMedia && typeof window.MediaRecorder !== 'undefined';
  const take = async (b: Blob) => {
    try { const w = await toWav8k(b, max); if (alive.current) setWav(w); } catch { toast('bad', t('hd.badAudio')); }
  };
  useEffect(() => {
    if (!rec) return;
    const t0 = Date.now();
    const tm = window.setInterval(() => { const s = (Date.now() - t0) / 1000; setSecs(s); if (s >= max) rec.stop(); }, 200);
    return () => window.clearInterval(tm);
  }, [rec, max]);
  const start = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } });
      const m = new MediaRecorder(stream), parts: Blob[] = [];
      m.ondataavailable = (e) => { if (e.data.size) parts.push(e.data); };
      m.onstop = () => { stream.getTracks().forEach((x) => x.stop()); if (alive.current) { setRec(null); void take(new Blob(parts, { type: m.mimeType })); } };
      setWav(null); setSecs(0); m.start(250); setRec(m);
    } catch (e) { toast('bad', `${t('voice.micError')}: ${(e as Error).message}`); }
  };
  if (!usable.length) return <p className="text-xs text-warn">{t('hd.noCodecs')}</p>;
  return (
    <div className="space-y-2.5">
      <label className="block"><span className="label">{t('hd.codec')}</span>
        <select className="input" dir="ltr" value={codec} onChange={(e) => setCodec(e.target.value)} data-testid="hd-codec">{Object.keys(CODECS).map((c) =>
          <option key={c} value={c} disabled={!d.info.voice_codecs[c]}>{CODECS[c]}</option>)}</select></label>
      <div className="flex flex-wrap items-center gap-2">
        {rec ? <button className="btn btn-danger" onClick={() => rec.stop()} data-testid="hd-rec-stop"><Icon name="stop" size={14} />{t('voice.stop')}</button>
          : <ActionButton disabled={!canRecord} title={canRecord ? undefined : t('voice.insecure')} onClick={start} data-testid="hd-rec"><Icon name="mic" size={15} />{t('voice.recordBtn')}</ActionButton>}
        {rec && <span className="num font-mono text-sm text-bad" dir="ltr">● {fmtClock(secs)} / {fmtClock(max)}</span>}
        <label className={cls('btn', rec && 'pointer-events-none opacity-45')}><Icon name="upload" size={14} />{t('voice.file')}
          <input type="file" accept="audio/*" className="sr-only" data-testid="hd-voice-file" onChange={(e) => { const f = e.target.files?.[0]; if (f) void take(f); e.target.value = ''; }} /></label>
      </div>
      {wav && <audio controls src={url} className="h-9 w-full" />}
      <p className="text-[11px] text-faint">{t('hd.voiceNote', { s: max })}</p>
      <ActionButton className="btn-primary" disabled={!wav || !codec || !!rec || busy} data-testid="hd-send-voice"
        onClick={() => wav && send(wav, codec, () => setWav(null))}><Icon name="send" size={14} flip />{t('hd.sendBtn')}</ActionButton>
    </div>
  );
}
