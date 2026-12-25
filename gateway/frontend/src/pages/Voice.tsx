// SPDX-License-Identifier: MIT
// Voice Center: received and sent voice messages with waveform playback, browser recording (MediaRecorder) or file
// upload to a station, the outgoing queue with cancel/retry, and the conversion chain (ffmpeg, Codec 2) status.
import { useEffect, useMemo, useRef, useState } from 'react';
import { api, API } from '../api/client';
import { useLive, useResource, useTick } from '../api/live';
import type { Station, VoiceInfo, VoiceItem } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { useAuth } from '../lib/auth';
import { ActionButton, Card, Chip, Empty, ErrorNote, Ltr, PageHeader, Segmented, useAction, useToast } from '../components/ui';
import { StateChip, OriginBadge } from '../components/StateChip';
import { Waveform } from '../components/charts';
import { Icon } from '../components/Icon';
import { CODEC, ListenCard, PttCard } from '../components/LiveAudio';
import { ErrorLine } from './Messages';
import { cls, fmtAgo, fmtClock, fmtDateTime } from '../lib/format';

type Tab = 'in' | 'out';

export default function Voice() {
  const { t } = usePrefs();
  const rxOnly = !!useLive().status?.radio.rx_only;
  useTick(15000);
  const v = useResource<{ items: VoiceItem[]; info: VoiceInfo }>('/voice', { events: ['voice.'], debounce: 250 });
  const [tab, setTab] = useState<Tab>('in');
  const audio = useRef<HTMLAudioElement>(null);
  const [playing, setPlaying] = useState<string | null>(null);
  const [current, setCurrent] = useState<string | null>(null);
  const [progress, setProgress] = useState(0);
  const items = v.data?.items ?? [];
  const [who, setWho] = useState('');
  const callers = Array.from(new Set(items.map((i) => i.station_id))).sort();
  const list = items.filter((i) => i.direction === tab && (!who || i.station_id === who));
  const queue = items.filter((i) => i.direction === 'out' && ['CONVERTING', 'QUEUED', 'TRANSMITTING', 'DELIVERY_UNKNOWN'].includes(i.state));
  const info = v.data?.info;

  function play(item: VoiceItem, at?: number) {
    const a = audio.current;
    if (!a) return;
    if (current !== item.id) {
      a.src = `${API}/voice/${item.id}/audio`;
      setCurrent(item.id); setProgress(0);
    }
    if (at != null && Number.isFinite(a.duration)) a.currentTime = at * a.duration;
    if (playing === item.id && at == null) { a.pause(); return; }
    a.play().catch(() => setPlaying(null));
  }

  return (
    <div className="space-y-3">
      <PageHeader title={t('nav.voice')} sub={t('voice.sub')} />
      <ErrorNote error={v.error} />
      <audio ref={audio} preload="none" data-testid="voice-audio" className="hidden"
        onPlay={() => setPlaying(current)} onPause={() => setPlaying(null)} onEnded={() => { setPlaying(null); setProgress(1); }}
        onTimeUpdate={(e) => { const a = e.currentTarget; if (a.duration) setProgress(a.currentTime / a.duration); }} />

      <div className="grid gap-3 lg:grid-cols-3">
        <div className="space-y-3 lg:col-span-2">
          <ListenCard />
          <Card title={t('voice.messages')} actions={<>
            {callers.length > 1 && (
              <select className="input w-auto py-0.5 text-xs" value={who} onChange={(e) => setWho(e.target.value)} aria-label={t('st.callsign')} dir="ltr" data-testid="voice-filter">
                <option value="">{t('c.all')}</option>{callers.map((c) => <option key={c} value={c}>{c}</option>)}
              </select>
            )}
            <Segmented<Tab> value={tab} onChange={setTab} label={t('voice.messages')}
              options={[{ value: 'in', label: `${t('voice.incoming')} (${items.filter((i) => i.direction === 'in').length})` },
                { value: 'out', label: `${t('voice.outgoing')} (${items.filter((i) => i.direction === 'out').length})` }]} /></>} bodyClass="px-0 pb-1">
            {v.data && list.length === 0 && <Empty>{t('voice.none')}</Empty>}
            <ul className="divide-y divide-line/60" data-testid="voice-list">
              {list.map((i) => (
                <VoiceRow key={i.id} item={i} playing={playing === i.id} progress={current === i.id ? progress : 0}
                  onPlay={(at) => play(i, at)} onChanged={v.reload} rxOnly={rxOnly} />
              ))}
            </ul>
          </Card>
        </div>
        <div className="space-y-3">
          {!rxOnly && <PttCard />}
          {!rxOnly && <Recorder info={info} onSent={v.reload} />}
          {!rxOnly && <Card title={t('voice.queue')}>
            {queue.length === 0 ? <Empty>{t('voice.queueEmpty')}</Empty> : (
              <ul className="space-y-1.5 text-[13px]" data-testid="voice-queue">
                {queue.map((i) => (
                  <li key={i.id} className="flex items-center gap-2">
                    <Ltr className="font-mono font-semibold">{i.station_id}</Ltr>
                    <span className="num text-faint">{fmtClock(i.duration_s)}</span>
                    <StateChip state={i.state} held={i.held} />
                  </li>
                ))}
              </ul>
            )}
          </Card>}
          <Card title={t('voice.conversion')}>
            {info ? (
              <dl className="kv" data-testid="voice-info">
                <dt>Codec 2</dt><dd>{info.codec2 ? <Chip tone="ok">{t('c.available')}</Chip> : <Chip tone="bad" title={info.codec2_problem}>{t('c.unavailable')}</Chip>}</dd>
                {info.imbe != null && <><dt>IMBE (HD LIVE)</dt><dd data-testid="voice-imbe">{info.imbe ? <Chip tone="ok">{t('c.available')}</Chip> : <Chip tone="warn" title={info.imbe_problem}>{t('c.unavailable')}</Chip>}</dd></>}
                <dt>ffmpeg</dt><dd>{info.ffmpeg ? <Chip tone="ok">{t('c.available')}</Chip> : <Chip tone="bad">{t('c.unavailable')}</Chip>}</dd>
                {info.engine && <><dt>{t('voice.engine')}</dt><dd data-testid="voice-engine"><Ltr>{info.engine.active}</Ltr>{info.engine.requested !== info.engine.active && <span className="ms-1 text-warn"><bdi>{info.engine.note}</bdi></span>}</dd></>}
                <dt>{t('voice.mode')}</dt><dd><Ltr>Codec 2 {info.mode}</Ltr></dd>
                <dt>{t('voice.maxLen')}</dt><dd><Ltr>{fmtClock(info.max_seconds)}</Ltr></dd>
                <dt className="hidden" /><dd className="col-span-2 text-[11px] text-faint" style={{ whiteSpace: 'normal' }} data-testid="voice-noplayed">{t('voice.noPlayed')}</dd>
                {info.codec2_problem && <><dt>{t('c.problem')}</dt><dd className="text-bad"><bdi>{info.codec2_problem}</bdi></dd></>}
              </dl>
            ) : null}
          </Card>
        </div>
      </div>
    </div>
  );
}

function VoiceRow({ item, playing, progress, onPlay, onChanged, rxOnly }: { item: VoiceItem; playing: boolean; progress: number;
  onPlay: (at?: number) => void; onChanged: () => void; rxOnly: boolean }) {
  const { t, locale } = usePrefs();
  const run = useAction();
  const fromTg = item.origin === 'telegram';
  // HD LIVE: units the radio replaced with silence (a recording: filled_units; spoken in the browser: the radio's own count)
  const filled = Number(item.evidence?.filled_units ?? (item.evidence?.radio as { filled?: number } | undefined)?.filled ?? 0);
  return (
    <li className="px-3 py-2" data-testid="voice-item" data-id={item.id} data-state={item.state}>
      <div className="flex flex-wrap items-center gap-1.5 text-[12px]">
        <Ltr className="font-mono text-[13px] font-semibold">{item.station_id}</Ltr>
        {item.protocol === 'hd_live' && <Chip tone="accent">HD LIVE</Chip>}
        <OriginBadge origin={item.origin} />
        <StateChip state={item.state} held={item.held} />
        {item.dst && <span className="text-[11px] text-muted"><Ltr>→ {item.dst}</Ltr></span>}
        {item.codec && <span className="text-[11px] text-faint" data-testid="voice-codec"><Ltr>{CODEC[item.codec] ?? item.codec}</Ltr></span>}
        {item.simulated && <Chip tone="sim">{t('sim.short')}</Chip>}
        {fromTg && <span className="text-[11px] text-info">{t('voice.fromTelegram')}</span>}
        <span className="ms-auto text-[11px] text-faint">{fmtDateTime(item.created_at, locale)} · {fmtAgo(item.created_at, t)}</span>
      </div>
      <div className="mt-1.5 flex items-center gap-2.5">
        <button className={cls('btn h-8 w-8 shrink-0 rounded-full p-0', playing && 'btn-primary')} disabled={!item.has_audio}
          onClick={() => onPlay()} aria-label={playing ? t('voice.pause') : t('voice.play')} title={item.has_audio ? undefined : t(item.protocol === 'hd_live' ? 'voice.needImbe' : 'voice.noAudio')} data-testid="voice-play">
          <Icon name={playing ? 'pause' : 'play'} size={14} />
        </button>
        <div className="min-w-0 flex-1">
          {item.peaks?.length ? <Waveform peaks={item.peaks} progress={progress} onSeek={item.has_audio ? (f) => onPlay(f) : undefined} label={t('voice.waveform')} />
            : <div className="h-8 rounded bg-panel2 text-center text-[11px] leading-8 text-faint">{t('voice.noWave')}</div>}
        </div>
        <span className="num w-10 shrink-0 text-end text-[12px] text-muted" dir="ltr">{fmtClock(item.duration_s)}</span>
        {item.has_audio && <a className="btn btn-sm shrink-0" href={`${API}/voice/${item.id}/audio?format=wav`} download data-testid="voice-wav">{t('voice.wav')}</a>}
      </div>
      {item.loss && (
        <p className="mt-1 text-[11px] text-muted" data-testid="voice-loss" data-valid={item.loss.metadata_valid ? '1' : '0'}>
          {item.loss.metadata_valid
            ? <>{t('voice.loss.measured')}: <bdi>{item.loss.measured_frames ?? '—'}</bdi> · </>
            : <span className="text-warn">{t('voice.loss.refused')} · </span>}
          {t('voice.loss.inferred')}: <bdi>{item.loss.inferred_frames ?? '—'}</bdi>
          {item.loss.lead_missing_frames ? <> · {t('voice.loss.lead')}: ≥<bdi>{item.loss.lead_missing_frames}</bdi></> : null}
          {item.loss.tail_unknown && <> · <span data-testid="voice-tail-unknown">{t('voice.loss.tailUnknown')}</span></>}
          {item.loss.clamped_frames > 0 && <> · <span className="text-warn">{t('voice.loss.clamped')}: <bdi>{item.loss.clamped_frames}</bdi></span></>}
        </p>
      )}
      {filled > 0 && <p className="mt-1 text-[11px] text-warn" data-testid="voice-filled">{t('voice.filled', { n: filled, s: (filled * 0.04).toFixed(1) })}</p>}
      <ErrorLine error={item.error} />
      {item.state === 'DELIVERY_UNKNOWN' && <p className="mt-1 text-[11px] text-warn" data-testid="unknown-note">{t('msg.unknownNote')}</p>}
      {item.direction === 'out' && !rxOnly && (
        <div className="mt-1.5 flex gap-1.5">
          {['QUEUED', 'TRANSMITTING', 'DELIVERY_UNKNOWN'].includes(item.state) && <ActionButton className="btn-sm" onClick={() => run(() => api.post(`/voice/${item.id}/cancel`).then(onChanged), item.state === 'TRANSMITTING' ? 'msg.stopping' : 'msg.cancelled')}>{t('c.cancel')}</ActionButton>}
          {['FAILED', 'EXPIRED', 'CANCELLED', 'DELIVERY_UNKNOWN'].includes(item.state) && <ActionButton className="btn-sm" onClick={() => run(() => api.post(`/voice/${item.id}/retry`).then(onChanged), 'msg.retried')}>{t('msg.retry')}</ActionButton>}
        </div>
      )}
    </li>
  );
}

function pickMime(): string {
  const M = (window as unknown as { MediaRecorder?: typeof MediaRecorder }).MediaRecorder;
  if (!M) return '';
  for (const m of ['audio/webm;codecs=opus', 'audio/ogg;codecs=opus', 'audio/webm', 'audio/mp4']) if (M.isTypeSupported?.(m)) return m;
  return '';
}

function Recorder({ info, onSent }: { info?: VoiceInfo; onSent: () => void }) {
  const { t } = usePrefs();
  const { isAdmin } = useAuth();
  const toast = useToast();
  const stations = useResource<Station[]>('/stations', { events: ['station.update'], debounce: 5000 });
  const [station, setStation] = useState('');
  const [rec, setRec] = useState<MediaRecorder | null>(null);
  const [elapsed, setElapsed] = useState(0);
  const [blob, setBlob] = useState<Blob | null>(null);
  const [fileName, setFileName] = useState('');
  const [as, setAs] = useState('');
  const [busy, setBusy] = useState(false);
  const chunks = useRef<Blob[]>([]);
  const started = useRef(0);
  const preview = useMemo(() => (blob ? URL.createObjectURL(blob) : ''), [blob]);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview); }, [preview]);
  const max = info?.max_seconds ?? 30;
  const secure = window.isSecureContext;
  const canRecord = secure && !!navigator.mediaDevices?.getUserMedia && typeof window.MediaRecorder !== 'undefined';
  const hdLive = info?.hd_live === '' && !!info.imbe;                   // this radio connection can send HD LIVE
  const codec = as || info?.outbound || 'codec2';
  const ready = info ? info.ffmpeg && (codec === 'imbe_4400' ? !!info.imbe : info.codec2) : false;

  useEffect(() => {
    if (!rec) return;
    const tm = window.setInterval(() => {
      const s = (Date.now() - started.current) / 1000;
      setElapsed(s);
      if (s >= max) rec.stop();
    }, 200);
    return () => window.clearInterval(tm);
  }, [rec, max]);

  async function start() {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } });
      const mime = pickMime();
      const r = new MediaRecorder(stream, mime ? { mimeType: mime, audioBitsPerSecond: 32000 } : undefined);
      chunks.current = [];
      r.ondataavailable = (e) => { if (e.data.size) chunks.current.push(e.data); };
      r.onstop = () => {
        stream.getTracks().forEach((tr) => tr.stop());
        const b = new Blob(chunks.current, { type: r.mimeType || 'audio/webm' });
        setBlob(b); setFileName(''); setRec(null);
      };
      started.current = Date.now(); setElapsed(0); setBlob(null);
      r.start(250);
      setRec(r);
    } catch (e) {
      toast('bad', `${t('voice.micError')}: ${(e as Error).message}`);
    }
  }

  async function send() {
    if (!blob || !station) return;
    setBusy(true);
    const fd = new FormData();
    fd.append('station', station);
    if (as) fd.append('codec', as);
    const ext = blob.type.includes('ogg') ? 'ogg' : blob.type.includes('mp4') ? 'm4a' : blob.type.includes('wav') ? 'wav' : 'webm';
    fd.append('audio', blob, fileName || `recording.${ext}`);
    try {
      await api.post('/voice', fd);
      toast('ok', t('voice.queued'));
      setBlob(null); setFileName(''); onSent();
    } catch (e) {
      const x = e as { detail?: string; code?: string };
      toast('bad', x.code === 'disk_full' ? t('voice.diskFull') : `${t('voice.sendFailed')}: ${x.detail || x.code}`);
    } finally { setBusy(false); }
  }

  const known = stations.data ?? [];
  return (
    <Card title={t('voice.record')}>
      <div className="space-y-2.5" data-testid="recorder">
        <label className="block space-y-0.5">
          <span className="label">{t('voice.to')}</span>
          <select className={cls('input', station && 'font-mono')} value={station} onChange={(e) => setStation(e.target.value)} dir={station ? 'ltr' : undefined} data-testid="voice-station" disabled={!isAdmin}>
            <option value="">{t('voice.chooseStation')}</option>
            {known.map((s) => <option key={s.id} value={s.id}>{s.callsign}{s.display_name ? ` — ${s.display_name}` : ''}</option>)}
            <option value="@ALL">@ALL</option>
          </select>
        </label>
        {hdLive && (
          <label className="block space-y-0.5"><span className="label">{t('voice.sendAs')}</span>
            <select className="input" value={codec} onChange={(e) => setAs(e.target.value)} disabled={!isAdmin} data-testid="voice-as">
              <option value="codec2">{t('voice.asM17')}</option><option value="imbe_4400">{t('voice.asHd')}</option></select></label>)}
        {!canRecord && (
          <p className="rounded border border-warn/40 bg-warn/10 px-2 py-1.5 text-xs text-warn" data-testid="mic-unsupported">
            {!secure ? t('voice.insecure') : t('voice.unsupported')}
          </p>
        )}
        {info && !ready && <p className="rounded border border-bad/40 bg-bad/10 px-2 py-1.5 text-xs text-bad">{t('voice.chainMissing')}</p>}
        <div className="flex flex-wrap items-center gap-2">
          {rec ? (
            <button className="btn btn-danger" onClick={() => rec.stop()} data-testid="rec-stop"><Icon name="stop" size={14} />{t('voice.stop')}</button>
          ) : (
            <ActionButton className="btn-primary" onClick={start} disabled={!canRecord || !ready} data-testid="rec-start"><Icon name="mic" size={15} />{t('voice.recordBtn')}</ActionButton>
          )}
          {rec && <span className="num font-mono text-sm text-bad blink" dir="ltr">● {fmtClock(elapsed)} / {fmtClock(max)}</span>}
          <label className={cls('btn', (!isAdmin || !!rec) && 'pointer-events-none opacity-45')}>
            <Icon name="upload" size={14} />{t('voice.file')}
            <input type="file" accept="audio/*" className="sr-only" data-testid="voice-file" disabled={!isAdmin || !!rec}
              onChange={(e) => { const f = e.target.files?.[0]; if (f) { setBlob(f); setFileName(f.name); } e.target.value = ''; }} />
          </label>
        </div>
        {blob && (
          <div className="space-y-2 rounded-md border border-line bg-panel2 p-2">
            <div className="flex items-center gap-2 text-xs text-muted"><bdi>{fileName || t('voice.recording')}</bdi><span className="num" dir="ltr">{(blob.size / 1024).toFixed(0)} KB</span></div>
            <audio controls src={preview} className="h-8 w-full" />
            <div className="flex gap-2">
              <ActionButton className="btn-primary" onClick={send} disabled={!station || busy || !ready} data-testid="voice-send"><Icon name="send" size={14} flip />{busy ? t('voice.converting') : t('voice.send')}</ActionButton>
              <button className="btn" onClick={() => { setBlob(null); setFileName(''); }}>{t('voice.discard')}</button>
            </div>
            {!station && <p className="text-[11px] text-warn">{t('voice.pickStation')}</p>}
          </div>
        )}
        <p className="text-[11px] text-faint">{t('voice.note', { s: Math.round(max) })}</p>
      </div>
    </Card>
  );
}
