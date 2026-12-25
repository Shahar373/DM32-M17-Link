// SPDX-License-Identifier: MIT
// Live listening (what the receiver decodes now) and live push-to-talk. Talking works only when the gateway says that this radio connection can
// carry it (today: the simulator). Audio that cannot be sent at once is dropped, never kept for later.
import { useCallback, useEffect, useRef, useState } from 'react';
import { useResource } from '../api/live';
import type { AudioInfo, LiveCall, Station } from '../api/types';
import { useAuth } from '../lib/auth';
import { usePrefs } from '../lib/prefs';
import { cls, fmtClock } from '../lib/format';
import { label } from '../lib/labels';
import { ActionButton, Card, Chip, Ltr, SimBadge } from './ui';
import { Icon } from './Icon';

const wsUrl = (p: string) => `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/v1/audio/${p}`;
export const CODEC: Record<string, string> = { codec2_3200: 'Codec 2 3200', codec2_1600: 'Codec 2 1600', imbe_4400: 'IMBE 4400' };
const LEAD_S = 0.25, LATE_S = 1.5;                                  // play this long behind; further behind than that: skip ahead

interface Heard extends LiveCall { units: number; lost: number; ended?: string }

function useListen() {
  const [on, setOn] = useState(false);
  const [state, setState] = useState<'off' | 'connecting' | 'on' | 'retry'>('off');
  const [call, setCall] = useState<Heard | null>(null);
  const [volume, setVolume] = useState(1);
  const gain = useRef<GainNode | null>(null);
  const ctx = useRef<AudioContext | null>(null);
  useEffect(() => { if (gain.current) gain.current.gain.value = volume; }, [volume]);
  // created in the click, or the browser keeps it silent
  const start = useCallback(() => { ctx.current = new AudioContext(); void ctx.current.resume(); setOn(true); }, []);
  const stop = useCallback(() => setOn(false), []);
  useEffect(() => {
    const c = ctx.current;
    if (!on || !c) return;
    const g = c.createGain();
    g.connect(c.destination);
    gain.current = g;
    const at = new Map<number, number>();
    let ws: WebSocket | null = null, timer = 0, gone = false;
    const connect = () => {
      setState('connecting');
      ws = new WebSocket(wsUrl('live'));
      ws.binaryType = 'arraybuffer';
      ws.onopen = () => setState('on');
      ws.onclose = () => { if (!gone) { setState('retry'); timer = window.setTimeout(connect, 2000); } };
      ws.onmessage = (m) => {
        if (typeof m.data === 'string') {
          const e = JSON.parse(m.data);
          if (e.type === 'start') setCall({ ...e, units: 0, lost: 0 });
          if (e.type === 'problem') setCall((x) => (x && x.id === e.id ? { ...x, problem: e.problem } : x));
          if (e.type === 'end') { at.delete(e.id); setCall((x) => (x && x.id === e.id ? { ...x, ended: e.why || 'end', seconds: e.seconds } : x)); }
          return;
        }
        const h = new Uint8Array(m.data, 0, 2), pcm = new Int16Array(m.data.slice(2)), b = c.createBuffer(1, pcm.length, 8000), f = b.getChannelData(0);
        for (let i = 0; i < pcm.length; i++) f[i] = pcm[i] / 32768;
        let t = at.get(h[0]) ?? 0;
        if (t < c.currentTime || t > c.currentTime + LATE_S) t = c.currentTime + LEAD_S;
        const s = c.createBufferSource();
        s.buffer = b; s.connect(g); s.start(t);
        at.set(h[0], t + b.duration);
        setCall((x) => (x && x.id === h[0] ? { ...x, units: x.units + 1, lost: x.lost + h[1] } : x));
      };
    };
    connect();
    return () => { gone = true; window.clearTimeout(timer); ws?.close(); g.disconnect(); void c.close(); ctx.current = null; setState('off'); setCall(null); };
  }, [on]);
  return { on, state, call, volume, setVolume, start, stop };
}

export function ListenCard() {
  const { t } = usePrefs();
  const l = useListen(), c = l.call;
  const talking = c && !c.ended;
  return (
    <Card title={t('la.title')}>
      <div className="flex flex-wrap items-center gap-3" data-testid="listen" data-state={l.state} data-units={c?.units ?? 0}>
        <button className={cls('btn', l.on ? 'btn-danger' : 'btn-primary')} onClick={l.on ? l.stop : l.start} data-testid="listen-toggle" aria-pressed={l.on}>
          <Icon name={l.on ? 'stop' : 'play'} size={14} />{t(l.on ? 'la.stop' : 'la.start')}</button>
        <div className="min-w-0 flex-1 text-[13px]" aria-live="polite">
          {!l.on ? <span className="text-muted">{t('la.off')}</span> : l.state !== 'on' ? <span className="text-warn">{t(l.state === 'retry' ? 'la.retry' : 'la.connecting')}</span>
            : !c ? <span className="text-muted">{t('la.quiet')}</span> : (
              <span className="flex flex-wrap items-center gap-x-2 gap-y-1">
                <Chip tone={talking ? 'ok' : 'idle'} dot>{t(talking ? 'la.talking' : 'la.ended')}</Chip>
                <Ltr className="font-mono font-semibold">{c.src} → {c.dst}</Ltr>
                <span className="text-muted"><Ltr>{CODEC[c.codec] ?? c.codec}</Ltr></span>
                <span className="num font-mono text-xs" dir="ltr">{fmtClock(c.units * 0.04 || c.seconds || 0)}</span>
                {c.lost > 0 && <span className="text-xs text-warn">{t('la.lost', { n: c.lost })}</span>}
                {c.simulated && <SimBadge small />}
              </span>)}
        </div>
        {l.on && <label className="flex items-center gap-2 text-xs text-muted">{t('la.volume')}
          <input type="range" min={0} max={2} step={0.1} value={l.volume} onChange={(e) => l.setVolume(+e.target.value)} className="w-24 accent-accent" /></label>}
      </div>
      {c?.problem && <p className="mt-2 text-xs text-warn" data-testid="listen-problem">{t('la.noCodec', { codec: CODEC[c.codec] ?? c.codec })}</p>}
    </Card>
  );
}

type Phase = 'closed' | 'ready' | 'asking' | 'air';

export function PttCard() {
  const { t } = usePrefs();
  const { isAdmin } = useAuth();
  const a = useResource<AudioInfo>('/audio', { events: ['radio.state', 'radio.arm', 'audio.'], debounce: 500, interval: 30000 });
  const stations = useResource<Station[]>('/stations', { events: ['station.update'], debounce: 5000 });
  const [dst, setDst] = useState('');
  const [phase, setPhase] = useState<Phase>('closed');
  const [note, setNote] = useState<{ bad: boolean; text: string } | null>(null);
  const [secs, setSecs] = useState(0);
  const [level, setLevel] = useState(0);
  const io = useRef<{ ws: WebSocket; mic: MediaStream; ctx: AudioContext } | null>(null);
  const live = useRef(false), t0 = useRef(0);
  const p = a.data?.ptt;
  const secure = window.isSecureContext && !!navigator.mediaDevices?.getUserMedia && typeof AudioWorkletNode !== 'undefined';

  const release = useCallback(() => {
    if (!live.current) return;
    live.current = false;
    if (io.current?.ws.readyState === WebSocket.OPEN) io.current.ws.send(JSON.stringify({ type: 'stop' }));
  }, []);
  const close = useCallback(() => {
    release();
    const x = io.current;
    io.current = null;
    x?.mic.getTracks().forEach((m) => m.stop());
    x?.ws.close();
    void x?.ctx.close();
    setPhase('closed'); setLevel(0);
  }, [release]);
  useEffect(() => close, [close]);
  useEffect(() => {                                                  // a hidden page or a lost window lets go of the key
    const hide = () => { if (document.hidden) release(); };
    window.addEventListener('blur', release);
    document.addEventListener('visibilitychange', hide);
    return () => { window.removeEventListener('blur', release); document.removeEventListener('visibilitychange', hide); };
  }, [release]);
  useEffect(() => {
    if (phase !== 'air') return;
    const tm = window.setInterval(() => setSecs((Date.now() - t0.current) / 1000), 200);
    return () => window.clearInterval(tm);
  }, [phase]);

  async function openMic() {
    setNote(null);
    let mic: MediaStream;
    try { mic = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true } }); }
    catch (e) { setNote({ bad: true, text: t((e as Error).name === 'NotAllowedError' ? 'ptt.micDenied' : 'ptt.micMissing') }); return; }
    const ctx = new AudioContext(), ws = new WebSocket(wsUrl('ptt'));
    ws.binaryType = 'arraybuffer';
    io.current = { ws, mic, ctx };
    const opened = new Promise<void>((ok, no) => { ws.onopen = () => ok(); ws.onerror = ws.onclose = () => no(new Error('socket')); });
    try { await Promise.all([ctx.audioWorklet.addModule('/mic-worklet.js'), opened]); } catch { close(); setNote({ bad: true, text: t('ptt.noLink') }); return; }
    const src = ctx.createMediaStreamSource(mic), low = [0, 1].map(() => { const f = ctx.createBiquadFilter(); f.type = 'lowpass'; f.frequency.value = 3300; return f; });
    const node = new AudioWorkletNode(ctx, 'm17-mic', { numberOfOutputs: 0 });
    src.connect(low[0]).connect(low[1]).connect(node);
    node.port.onmessage = (e: MessageEvent<ArrayBuffer>) => {
      const x = new Int16Array(e.data);
      setLevel(Math.min(1, Math.sqrt(x.reduce((s, v) => s + v * v, 0) / x.length) / 8000));
      if (!live.current || ws.readyState !== WebSocket.OPEN) return;
      if (ws.bufferedAmount > 6400) { release(); setNote({ bad: true, text: t('ptt.slow') }); return; }
      ws.send(e.data);
    };
    mic.getAudioTracks()[0].onended = () => { close(); setNote({ bad: true, text: t('ptt.micMissing') }); };
    ws.onclose = () => { if (io.current?.ws === ws) { close(); setNote({ bad: true, text: t('ptt.noLink') }); } };
    ws.onmessage = (m) => {
      const e = JSON.parse(m.data);
      if (e.type === 'state' && e.state === 'on_air') { t0.current = Date.now(); setSecs(0); setPhase('air'); }
      if (e.type === 'refused') { live.current = false; setPhase('ready'); setNote({ bad: true, text: `${t('ptt.refused')}: ${label(t, 'ptt.w', e.reason)}` }); }
      if (e.type === 'end') {
        live.current = false; setPhase('ready');
        setNote({ bad: e.why !== 'released', text: `${e.why.startsWith('gate:') ? `${t('ptt.e.gate')} (${label(t, 'why', e.why.slice(5))})` : label(t, 'ptt.e', e.why)} · ${fmtClock(e.seconds)}` });
      }
    };
    setPhase('ready');
  }
  const press = () => {
    if (phase !== 'ready' || !dst || live.current) return;
    setNote(null); live.current = true; setPhase('asking');
    io.current?.ws.send(JSON.stringify({ type: 'start', dst, codec: p?.codecs[0] }));
  };

  if (!p) return null;
  return (
    <Card title={<>{t('ptt.title')} {p.available && p.simulated && <SimBadge small />}</>}>
      <div className="space-y-2.5" data-testid="ptt" data-phase={phase} data-available={p.available ? '1' : '0'}>
        {!p.available ? (
          <div className="rounded border border-line bg-panel2 px-2.5 py-2 text-[13px]" data-testid="ptt-unavailable">
            <p className="font-medium text-warn">{t('ptt.unavailable')}</p><p className="mt-0.5 text-xs text-muted">{label(t, 'why', p.reason) !== p.reason && <>{label(t, 'why', p.reason)}. </>}{t('ptt.unavailableWhy')}</p></div>
        ) : !secure ? <p className="text-xs text-warn">{t('voice.insecure')}</p> : <>
          <label className="block"><span className="label">{t('voice.to')}</span>
            <select className={cls('input', dst && 'font-mono')} dir={dst ? 'ltr' : undefined} value={dst} disabled={!isAdmin || phase === 'air' || phase === 'asking'} onChange={(e) => setDst(e.target.value)} data-testid="ptt-dst">
              <option value="">{t('voice.chooseStation')}</option>
              {(stations.data ?? []).map((s) => <option key={s.id} value={s.id}>{s.callsign}</option>)}<option value="@ALL">@ALL</option></select></label>
          {p.now && phase !== 'air' && phase !== 'asking' && <p className="text-xs text-warn" data-testid="ptt-now" data-why={p.now}>{t('ptt.now')} {label(t, 'why', p.now)}</p>}
          {phase === 'closed' ? <ActionButton onClick={openMic} data-testid="ptt-mic"><Icon name="mic" size={15} />{t('ptt.openMic')}</ActionButton> : <>
            <button className={cls('btn h-16 w-full touch-none select-none justify-center text-base', phase === 'air' ? 'btn-danger' : 'btn-primary')} disabled={!dst}
              data-testid="ptt-key" aria-pressed={phase === 'air'}
              onPointerDown={(e) => { e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); press(); }} onPointerUp={release} onPointerCancel={release}
              onContextMenu={(e) => e.preventDefault()}
              onKeyDown={(e) => { if (e.key === ' ' || e.key === 'Enter') { e.preventDefault(); if (!e.repeat) press(); } }} onKeyUp={(e) => { if (e.key === ' ' || e.key === 'Enter') release(); }}>
              <Icon name="mic" size={20} />{phase === 'air' ? <>{t('ptt.onAir')} <span className="num font-mono" dir="ltr">{fmtClock(secs)}</span></> : t(phase === 'asking' ? 'ptt.asking' : 'ptt.hold')}</button>
            <div className="h-1.5 overflow-hidden rounded-full bg-raised" role="meter" aria-label={t('ptt.level')} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(level * 100)}>
              <div className="h-full rounded-full bg-ok" style={{ width: `${level * 100}%` }} /></div>
            <div className="flex items-center justify-between text-[11px] text-faint"><span>{t('ptt.limit', { s: p.max_seconds })} · {t('ptt.codec')}: <Ltr>{CODEC[p.codecs[0]] ?? p.codecs[0]}</Ltr></span>
              <button className="btn btn-sm btn-ghost" onClick={close}>{t('ptt.closeMic')}</button></div>
          </>}
        </>}
        {p.available && <p className="text-[11px] text-faint" data-testid="ptt-radio-key">{t('ptt.radioKey')}</p>}
        {note && <p className={cls('text-xs', note.bad ? 'text-warn' : 'text-muted')} role="status" data-testid="ptt-note">{note.text}</p>}
      </div>
    </Card>
  );
}
