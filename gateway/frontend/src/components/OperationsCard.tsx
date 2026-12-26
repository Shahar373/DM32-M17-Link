// SPDX-License-Identifier: MIT
// The operator's answer to "can I talk, and to whom": both radios, the active role, the mode, why nothing can be sent,
// and how old what we know is. Values come from GET /operations only.
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import { useResource, useTick } from '../api/live';
import type { Operations } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { codeText } from '../lib/errors';
import { fmtAgo } from '../lib/format';
import type { Key } from '../i18n/en';
import type { RadioLease } from '../features/types';
import { ActionButton, Card, Chip, ErrorNote, Ltr, Modal, useAction } from './ui';

export function OperationsCard() {
  const { t, level } = usePrefs();
  useTick(5000);
  const r = useResource<Operations>('/operations', { events: ['status', 'radio.', 'message.', 'voice.', 'position.', 'lease.'], debounce: 700 });
  const o = r.data;
  const word = (prefix: string, v: string) => { const s = t(`${prefix}.${v}` as Key); return s === `${prefix}.${v}` ? v : s; };
  const age = (s: number | null) => (s == null ? t('ops.neverHeard') : fmtAgo(Date.now() / 1000 - s, t));
  return (
    <Card title={t('ops.title')}>
      <ErrorNote error={r.error} />
      {o && (
        <div className="space-y-2" data-testid="operations">
          <div className="flex flex-wrap items-center gap-2" data-testid="ops-tx">
            {o.tx_refusal
              ? (<><Chip tone="bad" dot>{t('ops.txNo')}</Chip><span role="status" data-code={o.tx_refusal.code}>{codeText(t, o.tx_refusal.code)}</span></>)
              : <Chip tone="ok" dot>{t('ops.txOk')}</Chip>}
            {level === 'advanced' && o.tx_refusal?.detail && <bdi dir="ltr" className="text-xs text-faint">{o.tx_refusal.detail}</bdi>}
          </div>
          <LeaseNotice />
          <div className="grid gap-2 sm:grid-cols-2">
            {o.radios.map((x) => (
              <div key={x.id} className="rounded-md border border-line bg-panel2 p-2 text-[13px]" data-testid={`ops-radio-${x.id}`}>
                <div className="flex flex-wrap items-center gap-2"><Ltr className="font-mono font-semibold">{x.callsign}</Ltr><span className="text-muted">{t(x.id === 'vehicle' ? 'ops.vehicle' : 'ops.field')}</span></div>
                {x.id === 'vehicle' ? (
                  <div className="mt-1">{t('ops.role')}: {word('ops.role', o.role.effective)}
                    {o.role.evidence.host_role_declared && <span className="block text-xs text-faint">{t('ops.hostRole')}</span>}</div>
                ) : (
                  <div className="mt-1 text-xs">
                    <div>{t('ops.heard')}: {age(x.heard_age_s)}</div>
                    <div data-position={x.position_status}>{t('ops.position')}: <span className={x.position_status === 'valid' ? '' : 'text-warn'}>{word('ops.pos', x.position_status ?? 'missing')}</span>
                      {x.position_age_s != null && <span className="text-faint"> · {age(x.position_age_s)}</span>}</div>
                  </div>
                )}
              </div>
            ))}
          </div>
          <dl className="kv">
            <dt>{t('ops.mode')}</dt>
            <dd><span className="block">{t('ops.requested')}: <bdi>{word('ops.mode', o.link_mode.requested)}</bdi></span>
              <span className="block">{t('ops.effective')}: <bdi>{word('ops.mode', o.link_mode.effective)}</bdi></span></dd>
            <dt>{t('ops.data')}</dt><dd>{word('ops.data', o.link_mode.data)}</dd>
            {(['messages', 'voice'] as const).map((k) => (
              <PendingRow key={k} name={t(k === 'messages' ? 'nav.messages' : 'ops.voice')} to={k === 'messages' ? '/messages' : '/voice'} p={o.pending[k]} />
            ))}
          </dl>
          <p className="text-[11px] text-faint">{t('ops.ptt')}</p>
        </div>
      )}
    </Card>
  );
}

function PendingRow({ name, to, p }: { name: string; to: string; p: { queued: number; held: number; unknown: number } }) {
  const { t } = usePrefs();
  return (
    <>
      <dt><Link to={to} className="text-accent">{name}</Link></dt>
      <dd>{t('ops.queued')}: <bdi>{p.queued}</bdi>
        {p.held > 0 && <span className="text-warn"> · {t('ops.held')}: <bdi>{p.held}</bdi></span>}
        {p.unknown > 0 && <span className="block text-warn">{t('ops.unknownDelivery')}: <bdi>{p.unknown}</bdi></span>}</dd>
    </>
  );
}

// The cable was lent to another program (updater, CPS). Nothing takes it back by itself: after a crash, a failed update
// or an unclear hand-over, this is the operator's way back.
function LeaseNotice() {
  const { t } = usePrefs();
  const r = useResource<RadioLease>('/radio/lease', { events: ['lease.', 'status'], debounce: 300 });
  const [ask, setAsk] = useState(false);
  const act = useAction();
  const l = r.data;
  if (!l || l.state === 'gateway') return null;
  const canTake = ['released', 'returned', 'expired'].includes(l.state) || !!l.problem;
  const state = t(`lease.${l.state}` as Key);
  return (
    <div role="status" data-testid="ops-lease" data-state={l.state} className="space-y-1.5 rounded-md border border-warn/45 bg-warn/10 p-2.5 text-[13px]">
      <p className="font-semibold text-warn">{t('lease.title')} <bdi dir="ltr">{l.owner}</bdi></p>
      <p>{l.problem ? t('lease.stuck') : state === `lease.${l.state}` ? l.state : state}</p>
      {canTake && <ActionButton className="btn-sm" onClick={() => setAsk(true)}>{t('lease.take')}</ActionButton>}
      <Modal open={ask} onClose={() => setAsk(false)} title={t('lease.take')}>
        <div className="space-y-3 text-[13px]">
          <p>{t('lease.check')}</p>
          <div className="flex justify-end gap-2">
            <button type="button" className="btn" onClick={() => setAsk(false)}>{t('c.cancel')}</button>
            <ActionButton className="btn-primary" onClick={() => { setAsk(false); act(() => api.post('/radio/lease/resume', { generation: l.generation })); }}>{t('lease.confirm')}</ActionButton>
          </div>
        </div>
      </Modal>
    </div>
  );
}
