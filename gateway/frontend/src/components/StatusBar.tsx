// SPDX-License-Identifier: MIT
// Global status bar: WebSocket link, radio backend/state with live RX/TX activity, SIMULATION badge, TX gate with
// arm countdown, Telegram, Internet and the alert count. Values come from /status and the WebSocket only.
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { live, useLive, useTick } from '../api/live';
import { useT, usePrefs } from '../lib/prefs';
import { cls, fmtClock } from '../lib/format';
import { Chip, Dot, Modal, SimBadge, type Tone } from './ui';
import { Icon } from './Icon';
import type { Status } from '../api/types';
import type { Key } from '../i18n/en';
import { label } from '../lib/labels';
import { codeText } from '../lib/errors';

export function txView(s: Status | null, statusAt: number): { tone: Tone; key: Key; remaining: number | null } {
  if (!s) return { tone: 'idle', key: 'tx.unknown', remaining: null };
  const tx = s.radio.tx;
  // A non-physical backend (simulator) never reaches a transmitter: its "TX" is simulated, whatever the gate says.
  // "TX armed" is reserved for a physical backend that an administrator really armed.
  const physical = s.radio.physical && tx.physical !== false;
  if (s.radio.on_air) return { tone: physical ? 'bad' : 'sim', key: physical ? 'tx.onAir' : 'tx.simOnAir', remaining: null };
  if (s.radio.rx_only) return { tone: 'idle', key: 'tx.rxOnly', remaining: null };
  if (tx.inhibited) return { tone: 'bad', key: 'tx.inhibited', remaining: null };
  if (!physical) return { tone: 'sim', key: 'tx.simulated', remaining: null };
  if (!tx.tx_enabled) return { tone: 'idle', key: 'tx.disabled', remaining: null };
  if (tx.armed) {
    const rem = tx.arm_remaining_s == null ? null : Math.max(0, tx.arm_remaining_s - (Date.now() - statusAt) / 1000);
    return { tone: 'warn', key: 'tx.armed', remaining: rem };
  }
  return { tone: 'idle', key: 'tx.disarmed', remaining: null };
}

export function radioTone(state: string | undefined): Tone {
  switch (state) {
    case 'connected': case 'rx': case 'idle': case 'tx': return 'ok';
    case 'connecting': case 'reconnecting': case 'degraded': return 'warn';
    case undefined: return 'idle';
    default: return 'bad';
  }
}

export function svcTone(v: string | boolean | null | undefined): Tone {
  if (v === true || v === 'online' || v === 'ok') return 'ok';
  if (v === 'disabled' || v === 'off') return 'idle';
  if (v === 'degraded' || v === 'unknown' || v === 'starting' || v == null) return 'warn';
  return 'bad';
}

function Item({ children, title, className, testid }: { children: React.ReactNode; title?: string; className?: string; testid?: string }) {
  return <div className={cls('flex shrink-0 items-center gap-1.5 whitespace-nowrap', className)} title={title} data-testid={testid}>{children}</div>;
}

export function StatusBar() {
  const t = useT();
  const { locale } = usePrefs();
  const lv = useLive();
  const [alertsOpen, setAlertsOpen] = useState(false);
  useTick(1000);
  const s = lv.status;
  const tx = txView(s, lv.statusAt);
  const recent = lv.activityAt && Date.now() - lv.activityAt < 2500 ? lv.activity : '';
  const act = recent === 'tx' ? 'TX' : recent === 'rx' ? 'RX' : '';
  const connTone: Tone = lv.conn === 'open' ? 'ok' : lv.conn === 'connecting' ? 'warn' : 'bad';
  const connLabel = lv.conn === 'open' ? t('ws.open') : lv.conn === 'connecting' ? t('ws.connecting')
    : lv.conn === 'unauthorized' ? t('ws.unauthorized') : t('ws.closed', { n: lv.retryIn });
  const alerts = s?.alerts ?? [];
  const worst: Tone = alerts.some((a) => a.level === 'error' || a.level === 'critical') ? 'bad'
    : alerts.some((a) => a.level === 'warning') ? 'warn' : alerts.length ? 'info' : 'idle';
  const radioState = s?.radio.state;
  const radioKey = `rstate.${radioState}` as Key;

  return (
    <header className="sticky top-0 z-[1000] border-b border-line bg-panel/95 backdrop-blur" data-testid="statusbar">
      <div className="flex h-11 items-center gap-x-2.5 overflow-x-auto px-2 text-xs sm:gap-x-3 sm:px-3 md:gap-x-4 md:px-4">
        <Link to="/" className="flex shrink-0 items-center gap-1.5 font-semibold text-fg md:hidden" aria-label="M17Link Gateway">
          <img src="/icons/icon.svg" alt="" width={22} height={22} className="rounded" />
        </Link>

        <Item title={t('ws.title')} testid="ws-state">
          <button onClick={() => live.reconnectNow()} className="flex items-center gap-1.5" aria-label={`${t('ws.title')}: ${connLabel}`}>
            <Dot tone={connTone} pulse={lv.conn === 'connecting'} />
            <span className={cls('hidden sm:inline', lv.conn !== 'open' && 'text-warn')} data-conn={lv.conn}>{connLabel}</span>
          </button>
        </Item>

        {s?.radio.simulated && <Link to="/simulator" data-testid="sim-badge" className="shrink-0"><span className="hidden sm:inline"><SimBadge /></span><span className="sm:hidden"><SimBadge small /></span></Link>}

        <Item title={`${t('sb.radio')}: ${s?.radio.backend ?? '—'} · ${radioState ?? '—'}`} testid="radio-state">
          <Icon name="radio" size={15} className="hidden text-muted sm:block" />
          <Dot tone={radioTone(radioState)} />
          <span className="hidden xl:inline text-muted"><bdi dir="ltr">{s?.radio.backend ?? '—'}</bdi></span>
          <span className="hidden sm:inline">{t(radioKey) === radioKey ? radioState ?? '—' : t(radioKey)}</span>
          <span className={cls('w-6 rounded px-1 text-center font-mono text-[10px] font-bold', act === 'TX' ? 'bg-bad/25 text-bad' : act === 'RX' ? 'bg-ok/20 text-ok' : 'text-faint')}
            data-testid="activity" aria-live="off">{act || '··'}</span>
        </Item>

        <Item testid="tx-state" title={s?.radio.tx_check && !s.radio.tx_check.allowed ? `${t(tx.key)} · ${t('tx.blocked')}: ${codeText(t, s.radio.tx_check.reason)}` : t(tx.key)}>
          <Chip tone={tx.tone} className={tx.key === 'tx.onAir' || tx.key === 'tx.simOnAir' ? 'blink' : ''} dot>
            {/* phones: a short "TX" for every state; the chip's colour, its blinking while on air and the SIM badge tell the
                state, and the full label is in the title */}
            <span className="hidden sm:inline">{t(tx.key)}</span><span className="sm:hidden">TX</span>{tx.remaining != null && <span className="num ms-1 font-mono" dir="ltr">{fmtClock(tx.remaining)}</span>}
          </Chip>
        </Item>

        <Item title={`${t('sb.telegram')}: ${s?.telegram ?? '—'}`} testid="telegram-state">
          <Icon name="telegram" size={15} className="text-muted" />
          <Dot tone={svcTone(s?.telegram)} />
          <span className="hidden sm:inline">{svcLabel(t, s?.telegram)}</span>
          {s?.telegram_simulated && <Chip tone="sim" className="hidden md:inline-flex">{t('tg.mock')}</Chip>}
        </Item>

        <Item title={`${t('sb.internet')}: ${s?.internet ?? '—'}`} testid="internet-state">
          <Icon name="globe" size={15} className="text-muted" />
          <Dot tone={svcTone(s?.internet)} />
          <span className="hidden sm:inline" data-value={s?.internet}>{svcLabel(t, s?.internet)}</span>
        </Item>

        <div className="ms-auto flex shrink-0 items-center gap-2">
          {s && <span className="hidden xl:inline text-faint" title={t('sb.updated')}>{new Date(lv.statusAt).toLocaleTimeString(locale, { hour12: false })}</span>}
          <button onClick={() => setAlertsOpen(true)} data-testid="alerts-button"
            className={cls('btn btn-sm gap-1', alerts.length ? (worst === 'bad' ? 'btn-danger' : worst === 'warn' ? 'btn-warn' : '') : 'btn-ghost')}
            aria-label={t('alerts.title')}>
            <Icon name="alert" size={14} />
            <span className="num" data-testid="alerts-count">{alerts.length}</span>
          </button>
        </div>
      </div>
      <Modal open={alertsOpen} onClose={() => setAlertsOpen(false)} title={t('alerts.title')}>
        {alerts.length === 0 ? <p className="text-[13px] text-muted">{t('alerts.none')}</p> : (
          <ul className="space-y-2" data-testid="alerts-list">
            {alerts.map((a, i) => (
              <li key={i} className="flex items-start gap-2 text-[13px]">
                <Chip tone={a.level === 'error' || a.level === 'critical' ? 'bad' : a.level === 'warning' ? 'warn' : 'info'}>{levelLabel(t, a.level)}</Chip>
                <AlertText code={a.code} text={a.text} />
                <code className="text-[11px] text-faint">{a.code}</code>
              </li>
            ))}
          </ul>
        )}
      </Modal>
    </header>
  );
}

export function svcLabel(t: ReturnType<typeof useT>, v: string | null | undefined): string {
  if (!v) return '—';
  const k = `svc.${v}` as Key;
  return t(k) === k ? v : t(k);
}

/** The gateway's alert texts are English; the code gives a translated headline, the text stays as the detail. */
export function AlertText({ code, text }: { code: string; text: string }) {
  const { t, level } = usePrefs();
  const known = label(t, 'al', code);
  if (level === 'normal') return <span className="min-w-0 flex-1 font-medium">{known !== code ? known : t('err.alert', { c: code })}</span>;
  return (
    <span className="min-w-0 flex-1">
      {known !== code && <span className="block font-medium">{known}</span>}
      <span className={cls('bidi block', known !== code && 'text-[11px] text-faint')} dir="auto">{text}</span>
    </span>
  );
}

export function levelLabel(t: ReturnType<typeof useT>, v: string): string {
  const k = `level.${v}` as Key;
  return t(k) === k ? v : t(k);
}
