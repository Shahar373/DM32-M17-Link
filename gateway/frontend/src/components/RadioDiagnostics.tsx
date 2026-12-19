// SPDX-License-Identifier: MIT
// Channel activity, receiver selection and half-duplex timing, read from GET /radio (display only). Everything here is a
// measurement or a status the gateway already holds; nothing changes the radio.
import type { Radio as R } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { Card, Chip, Dot, Empty, Ltr, type Tone } from './ui';

type Rec = Record<string, unknown>;
const rec = (v: unknown): Rec => (v && typeof v === 'object' ? (v as Rec) : {});
const num = (v: unknown): number | null => (typeof v === 'number' && Number.isFinite(v) ? v : null);

export function ChannelActivityCard({ d }: { d: R }) {
  const { t } = usePrefs();
  const modem = rec(d.health.modem);
  const act = rec(modem.activity);
  const afc = rec(modem.afc);
  const sel = rec(modem.receiver_selection);
  const state = typeof act.state === 'string' ? act.state : null;           // UNKNOWN | IDLE | ENERGY | M17 | OTHER
  const busy = act.busy === true || d.health.channel_busy === true;
  const known = state ? state !== 'UNKNOWN' : d.health.channel_busy != null;
  const tone: Tone = !known ? 'warn' : busy ? 'bad' : 'ok';
  const reliable = afc.floor_reliable;
  const line = rec(d.health['line' as never]);
  const sess = rec(d.health['session' as never]);
  const hasAny = state || d.health.channel_busy != null || Object.keys(sel).length > 0 || Object.keys(line).length > 0;
  return (
    <Card title={t('radio.activity')} id="channel-activity">
      {!hasAny ? <Empty>{t('radio.activityNone')}</Empty> : (
        <div className="space-y-3" data-testid="channel-activity">
          <div className="flex flex-wrap items-center gap-2 text-[15px] font-semibold">
            <Dot tone={tone} />
            <span data-testid="channel-state">{!known ? t('radio.chUnknown') : busy ? t('radio.busy') : t('radio.clear')}</span>
            {state && <Chip tone="muted"><Ltr>{state}</Ltr></Chip>}
          </div>
          <p className="text-[12px] text-muted">{t('radio.chUnknownNote')}</p>
          <dl className="kv">
            {typeof sel.active === 'string' && <><dt>{t('radio.receiver')}</dt><dd data-testid="receiver-active"><Ltr>{String(sel.active)}</Ltr>
              {sel.requested !== sel.active && <span className="ms-1 text-warn">({t('radio.requested')}: <Ltr>{String(sel.requested)}</Ltr>)</span>}
              {num(sel.fallbacks) ? <Chip tone="warn" className="ms-1">{t('radio.fallbacks')} {String(sel.fallbacks)}</Chip> : null}</dd></>}
            {reliable != null && <><dt>{t('radio.floor')}</dt><dd><Chip tone={reliable === true ? 'ok' : 'warn'}>{reliable === true ? t('radio.floorOk') : t('radio.floorNo')}</Chip>
              {typeof afc.floor_estimator === 'string' && <span className="ms-1 text-faint"><Ltr>{afc.floor_estimator}</Ltr></span>}</dd></>}
            {num(afc.floor_resets_unexplained) != null && <><dt>{t('radio.floorResets')}</dt><dd><Ltr>{String(afc.floor_resets_unexplained)}</Ltr></dd></>}
            {num(afc.cnr_est_db) != null && <><dt>CNR</dt><dd><Ltr>{`${num(afc.cnr_est_db)!.toFixed(1)} dB`}</Ltr></dd></>}
            {num(afc.noise_floor_dbfs) != null && <><dt>{t('radio.noiseFloor')}</dt><dd><Ltr>{`${num(afc.noise_floor_dbfs)!.toFixed(1)} dBFS`}</Ltr></dd></>}
            {typeof line.mode === 'string' && <><dt>{t('radio.line')}</dt><dd data-testid="line-mode"><Ltr>{String(line.mode)}</Ltr>{line.may_write === false && <span className="ms-1 text-warn">{t('radio.lineQuiet')}</span>}</dd></>}
            {typeof sess.lapsed === 'boolean' && <><dt>{t('radio.session')}</dt><dd>{sess.lapsed ? <Chip tone="warn">{t('radio.rightsLapsed')}</Chip> : <Chip tone="ok">{t('radio.rightsOk')}</Chip>}
              {num(sess.calls_seen) != null && <span className="ms-1 text-faint">{t('radio.calls')} <Ltr>{String(sess.calls_seen)}</Ltr></span>}</dd></>}
          </dl>
          {typeof sess.warning === 'string' && sess.warning && <p className="text-[12px] text-warn">{sess.warning}</p>}
        </div>
      )}
    </Card>
  );
}

const PHASES = ['queue_wait_s', 'encoding_s', 'radio_config_s', 'waveform_s', 'receiver_blind_s', 'full_rx_recovery_s', 'end_to_end_s'] as const;

export function TimingCard({ d }: { d: R }) {
  const { t } = usePrefs();
  const tm = rec(rec(d.scheduler).timing);
  const sum = rec(tm.summary);
  const count = num(tm.count) ?? 0;
  return (
    <Card title={t('radio.timing')} id="half-duplex-timing">
      {count === 0 ? <Empty>{t('radio.timingNone')}</Empty> : (
        <div className="space-y-2" data-testid="timing">
          <div className="overflow-x-auto"><table className="tbl">
            <thead><tr><th>{t('radio.phase')}</th><th>n</th><th>{t('radio.min')}</th><th>{t('radio.mean')}</th><th>{t('radio.max')}</th></tr></thead>
            <tbody>{PHASES.map((p) => { const r = rec(sum[p]); const f = (k: string) => (num(r[k]) != null ? `${num(r[k])!.toFixed(2)} s` : '—');
              return <tr key={p}><td><Ltr className="font-mono text-[12px]">{p}</Ltr></td><td className="num">{String(r.n ?? 0)}</td><td className="num"><Ltr>{f('min')}</Ltr></td><td className="num"><Ltr>{f('mean')}</Ltr></td><td className="num"><Ltr>{f('max')}</Ltr></td></tr>; })}</tbody>
          </table></div>
          <p className="text-[11px] text-faint">{t('radio.timingNote')}</p>
        </div>
      )}
    </Card>
  );
}
