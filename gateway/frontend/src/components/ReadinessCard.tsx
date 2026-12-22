// SPDX-License-Identifier: MIT
// GET /readiness on the dashboard. Five separate answers: a working web page is not a working radio, samples or an
// answering cable are not a station heard, and none of them is permission to transmit.
import { type ReactNode } from 'react';
import { useResource, useTick } from '../api/live';
import type { Readiness } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { ageOf, fmtAgo, fmtDur } from '../lib/format';
import { heardState, HEARD_TONE } from '../lib/station';
import { useThresholds } from '../lib/useThresholds';
import { Card, Dot, Ltr, type Tone } from './ui';
import type { Key } from '../i18n/en';

function Row({ id, name, tone, value, sub, state }: { id: string; name: string; tone: Tone; value: ReactNode; sub?: ReactNode; state: string }) {
  return (
    <div className="min-w-0 px-3 py-1.5" data-testid={`ready-${id}`} data-state={state}>
      <dt className="text-[11px] text-muted">{name}</dt>
      <dd className="flex items-center gap-1.5 text-[13px] font-semibold"><Dot tone={tone} /><span className="min-w-0">{value}</span></dd>
      {sub && <dd className="text-[11px] leading-4 text-faint">{sub}</dd>}
    </div>
  );
}

export function ReadinessCard() {
  const { t } = usePrefs();
  useTick(5000);
  const th = useThresholds();
  const r = useResource<Readiness>('/readiness', { events: ['status', 'radio.arm'], debounce: 1000, interval: 10000 });
  const x = r.data;
  if (r.error?.status === 404) return null;                  // an older gateway
  // after a failed request the last answer is old news: say only that the gateway does not answer
  if (r.error || !x) {
    return <Card title={t('rd.title')}><dl><Row id="gateway" name={t('rd.gateway')} tone={r.error ? 'bad' : 'idle'} state={r.error ? 'unreachable' : 'loading'}
      value={t(r.error ? 'rd.unreachable' : 'c.loading')} /></dl></Card>;
  }
  const heard = heardState(ageOf(x.heard?.at), th);
  const rx = x.receive;
  const radioKey = `rstate.${x.radio.state}` as Key;
  const tx = x.tx.enabled ? (x.tx.ready ? 'ready' : 'blocked') : 'off';
  return (
    <Card title={t('rd.title')} bodyClass="px-0 pb-1">
      <dl className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5" data-testid="readiness">
        <Row id="gateway" name={t('rd.gateway')} tone={x.web.ok ? 'ok' : 'bad'} state={x.web.ok ? 'ok' : 'down'}
          value={t(x.web.ok ? 'rd.running' : 'rd.stopping')} sub={t('rd.up', { d: fmtDur(x.web.uptime_s, t) })} />
        <Row id="link" name={t('rd.link')} tone={x.radio.link_ok ? 'ok' : 'bad'} state={x.radio.link_ok ? 'ok' : 'down'}
          value={t(radioKey) === radioKey ? x.radio.state : t(radioKey)}
          sub={<><bdi dir="ltr">{x.radio.backend}</bdi>{x.radio.simulated && ` · ${t('c.simulated')}`}{x.radio.detail && <> · <bdi>{x.radio.detail}</bdi></>}</>} />
        <Row id="data" name={t('rd.data')} tone={rx.ok ? 'ok' : 'bad'} state={rx.ok ? 'ok' : 'none'}
          value={t(rx.ok ? 'rd.arriving' : 'rd.notArriving')}
          sub={<>{t(`rd.basis.${rx.basis}`)}{rx.age_s != null && <> · {t('rd.ago', { d: fmtDur(rx.age_s, t) })}</>}</>} />
        <Row id="heard" name={t('rd.heard')} tone={HEARD_TONE[heard]} state={heard}
          value={x.heard ? fmtAgo(x.heard.at, t) : t('cc.heard.never')} sub={x.heard ? <Ltr>{x.heard.station}</Ltr> : undefined} />
        <Row id="tx" name={t('rd.tx')} tone={tx === 'ready' ? 'warn' : 'idle'} state={tx} value={t(`rd.tx.${tx}`)}
          sub={tx === 'ready' ? t('rd.txReadyHint') : x.tx.why ? <bdi dir="ltr">{x.tx.why}</bdi> : undefined} />
      </dl>
    </Card>
  );
}
