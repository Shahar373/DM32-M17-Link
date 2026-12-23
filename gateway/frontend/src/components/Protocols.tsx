// SPDX-License-Identifier: MIT
// The five protocols side by side: which one is which, and what this gateway can do with each now. The answer comes from the gateway.
import { useResource } from '../api/live';
import type { ProtocolRow } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { label } from '../lib/labels';
import { Card, Chip, type Tone } from './ui';
import type { Key } from '../i18n/en';

const TONE: Record<string, Tone> = { ready: 'ok', simulated: 'sim', off: 'idle', no: 'muted' };

export function ProtocolsCard() {
  const { t } = usePrefs();
  const r = useResource<{ items: ProtocolRow[] }>('/protocols', { events: ['radio.state', 'radio.arm', 'hddata.state'], debounce: 1500, interval: 30000 });
  const cell = (d: 'rx' | 'tx', x: ProtocolRow) => (
    <div className="flex flex-wrap items-center gap-1.5" data-dir={d} data-state={x[d].state}>
      <span className="w-12 shrink-0 text-xs text-faint">{t(d === 'rx' ? 'pr.rx' : 'pr.tx')}</span>
      <Chip tone={TONE[x[d].state] ?? 'idle'}>{t(`pr.s.${x[d].state}` as Key)}</Chip>
      {x[d].why && <span className="text-xs text-muted">{label(t, 'pr.w', x[d].why)}</span>}
    </div>);
  return (
    <Card title={t('pr.title')}>
      <ul className="divide-y divide-line/60" data-testid="protocols">{(r.data?.items ?? []).map((x) => (
        <li key={x.id} className="grid gap-x-4 gap-y-1.5 py-2.5 md:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)_minmax(0,1fr)]" data-protocol={x.id}>
          <div><p className="text-[13px] font-medium">{t(`pr.n.${x.id}` as Key)}</p><p className="text-xs text-muted">{t(`pr.d.${x.id}` as Key)}</p></div>
          {cell('rx', x)}{cell('tx', x)}
        </li>))}</ul>
    </Card>
  );
}
