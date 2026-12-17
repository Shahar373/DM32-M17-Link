// SPDX-License-Identifier: MIT
// G16 autonomous session: status, explicit activation (terms shown, callsign typed), and STOP for everyone.
// Physical unattended transmission is not authorized: the server refuses it; this card only shows why.
import { useState } from 'react';
import { api } from '../api/client';
import { live, useLive, useResource } from '../api/live';
import type { AutonomyStatus } from '../api/types';
import { useT } from '../lib/prefs';
import { fmtClock, fmtFreq } from '../lib/format';
import { ActionButton, Card, Chip, Modal, useAction } from './ui';
import { Icon } from './Icon';

export function AutonomyCard() {
  const t = useT();
  const run = useAction();
  const r = useResource<AutonomyStatus>('/autonomy', { events: ['autonomy', 'radio.arm'], debounce: 300 });
  const [open, setOpen] = useState(false);
  const [hours, setHours] = useState('2');
  const [typed, setTyped] = useState('');
  const d = r.data;
  if (!d) return null;
  const s = d.session;
  const after = () => { r.reload(); live.refreshStatus(); };
  const terms = d.terms;
  return (
    <Card title={t('auto.title')} actions={d.simulated ? <Chip tone="sim">{t('auto.sim')}</Chip> : undefined}>
      <div data-testid="autonomy-card" className="space-y-2 text-[13px]">
        {s ? (
          <>
            <Chip tone="warn" dot className="text-[13px]">{t('auto.active')} <span className="ms-1 font-mono" dir="ltr">{fmtClock(s.remaining_s)}</span></Chip>
            <dl className="kv">
              <dt>{t('auto.by')}</dt><dd><bdi>{s.by}</bdi> ({s.source})</dd>
              <dt>{t('auto.tx')}</dt><dd><span dir="ltr">{s.tx} / {s.tx_failed}</span></dd>
              <dt>{t('auto.airtime')}</dt><dd><span dir="ltr">{s.airtime_s.toFixed(0)} / {s.max_airtime_s.toFixed(0)} s</span></dd>
            </dl>
            <button className="btn btn-danger btn-sm" data-testid="autonomy-stop"
              onClick={() => run(() => api.post('/autonomy/stop').then(after), 'auto.stopped')}>{t('auto.stop')}</button>
          </>
        ) : (
          <>
            <p className="text-muted">{d.available ? t('auto.available') : t('auto.unavailable')}</p>
            {!d.available && <p className="rounded border border-line p-2 text-[12px]" data-testid="autonomy-unavailable"><code>{d.unavailable_reason}</code> · <bdi>{d.unavailable_detail}</bdi></p>}
            {!d.physical_authorized && <p className="text-[11px] text-faint">{t('auto.physicalNo')}</p>}
            <ActionButton className="btn-sm btn-warn" disabled={!d.available} onClick={() => { setTyped(''); setOpen(true); }} data-testid="autonomy-open">{t('auto.start')}</ActionButton>
          </>
        )}
        {d.last && <p className="text-[11px] text-faint">{t('auto.last')}: <code>{d.last.end_reason}</code>{d.last.held ? ` · ${t('auto.held', { n: d.last.held })}` : ''}</p>}
      </div>
      <Modal open={open} onClose={() => setOpen(false)} title={t('auto.confirmTitle')}>
        <div className="space-y-2 text-[13px]" data-testid="autonomy-terms">
          {terms.simulated && <p className="rounded border border-sim/50 bg-sim/10 p-2 text-sim">{t('auto.simNote')}</p>}
          <dl className="kv">
            <dt>{t('auto.callsign')}</dt><dd><span dir="ltr" className="font-mono">{terms.callsign}</span></dd>
            <dt>{t('radio.frequency')}</dt><dd><span dir="ltr" className="font-mono">{fmtFreq(terms.frequency_hz)}</span> · {terms.backend}</dd>
            <dt>{t('auto.budgets')}</dt><dd><span dir="ltr">{terms.max_tx_per_hour} TX/h · {terms.max_airtime_s_per_hour} s/h · {terms.max_airtime_s_per_session} s</span></dd>
            <dt>{t('auto.voice')}</dt><dd><span dir="ltr">{terms.max_voice_per_hour}/h</span>{terms.voice_admin_only ? ` · ${t('auto.adminsOnly')}` : ''}</dd>
            <dt>{t('auto.ends')}</dt><dd>{t('auto.endsList', { s: terms.radio_down_s, n: terms.max_consecutive_tx_failures, c: terms.max_temp_c })}</dd>
          </dl>
          <label className="block">{t('auto.hours', { m: terms.max_session_h })}
            <input className="input mt-1 w-24" type="number" min={0.25} max={terms.max_session_h} step={0.25} value={hours} onChange={(e) => setHours(e.target.value)} data-testid="autonomy-hours" />
          </label>
          <label className="block">{t('auto.typeCallsign', { c: terms.callsign })}
            <input className="input mt-1 w-40 font-mono" dir="ltr" value={typed} onChange={(e) => setTyped(e.target.value)} data-testid="autonomy-confirm-callsign" autoComplete="off" />
          </label>
        </div>
        <div className="mt-4 flex justify-end gap-2">
          <button className="btn" onClick={() => setOpen(false)}>{t('c.cancel')}</button>
          <button className="btn btn-danger" data-testid="autonomy-start"
            disabled={typed.trim().toUpperCase() !== terms.callsign.toUpperCase() || !(Number(hours) > 0 && Number(hours) <= terms.max_session_h)}
            onClick={() => { setOpen(false); run(() => api.post('/autonomy/start', { hours: Number(hours), terms_digest: terms.digest, confirm: typed }).then(after), 'auto.started'); }}>
            {t('auto.start')}
          </button>
        </div>
      </Modal>
    </Card>
  );
}

/** Shown on every page while a session runs, with a STOP that any signed-in user may press. */
export function AutonomyBanner() {
  const t = useT();
  const { status } = useLive();
  const run = useAction();
  const a = status?.autonomy;
  if (!a?.active) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-warn/40 bg-warn/15 px-3 py-2 text-[13px] text-warn md:px-5" role="status" data-testid="autonomy-banner">
      <Icon name="alert" size={16} />
      <span className="min-w-0 flex-1">{t('auto.banner', { m: a.remaining_min ?? 0 })}{status?.radio.simulated ? ` · ${t('auto.sim')}` : ''}</span>
      <button className="btn btn-danger btn-sm" onClick={() => run(async () => { await api.post('/autonomy/stop'); live.refreshStatus(); }, 'auto.stopped')}>{t('auto.stop')}</button>
    </div>
  );
}
