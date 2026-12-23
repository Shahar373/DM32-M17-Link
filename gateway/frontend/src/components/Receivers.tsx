// SPDX-License-Identifier: MIT
// Each receiver on its own, and what both heard. Lending the RSP1B to another program touches only the RSP1B.
import { Fragment } from 'react';
import { api } from '../api/client';
import { useResource } from '../api/live';
import type { Receivers } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { label } from '../lib/labels';
import { ActionButton, Card, Chip, Dot, Ltr, useAction } from './ui';
import { radioTone } from './StatusBar';

const PRIMARY = 'dm32', MONITOR = 'rsp1b';

export function ReceiversCard() {
  const { t } = usePrefs();
  const run = useAction();
  const r = useResource<Receivers>('/radio/receivers', { events: ['radio.', 'status'], debounce: 1500, interval: 15000 });
  const d = r.data;
  if (!d || !(d.monitor || d.primary.path === 'rsp1b')) return null;          // nothing to compare or to lend
  const sdr = d.monitor ? { state: d.monitor.state, released: d.monitor.released, error: d.monitor.last_error } : { state: d.primary.state, released: d.primary.released, error: '' };
  const v = d.diversity;
  const act = (what: 'release' | 'reclaim') => run(() => api.post(`/radio/rsp1b/${what}`).then(r.reload), what === 'release' ? 'rcv.lent' : 'rcv.back');
  return (
    <Card title={t('rcv.title')} actions={
      <ActionButton className="btn-sm" data-testid="sdr-lend" onClick={() => act(sdr.released ? 'reclaim' : 'release')}>{t(sdr.released ? 'rcv.reclaim' : 'rcv.release')}</ActionButton>}>
      <div className="space-y-2 text-[13px]" data-testid="receivers" data-monitor={sdr.state}>
        {d.monitor && <p className="flex flex-wrap items-center gap-2"><Dot tone={radioTone(d.primary.state)} /><b><Ltr>{d.primary.path.toUpperCase()}</Ltr></b>
          <span className="text-muted">{t('rcv.primary')}</span><Chip tone="muted">{label(t, 'rstate', d.primary.state)}</Chip></p>}
        <p className="flex flex-wrap items-center gap-2"><Dot tone={radioTone(sdr.state)} /><b><Ltr>RSP1B</Ltr></b><span className="text-muted">{t('rcv.monitor')}</span>
          <Chip tone="muted">{sdr.released ? t('rcv.released') : label(t, 'rstate', sdr.state)}</Chip>{sdr.error && !sdr.released && <bdi className="text-xs text-bad">{sdr.error}</bdi>}</p>
        {v && <>
          <div className="overflow-x-auto"><table className="tbl" data-testid="diversity">
            <thead><tr><th>{t('rcv.what')}</th><th><Ltr>DM32</Ltr></th><th><Ltr>RSP1B</Ltr></th></tr></thead>
            <tbody>{(['heard', 'delivered', 'duplicates', 'only_here'] as const).map((k) => (
              <Fragment key={k}><tr><td>{t(`rcv.${k}`)}</td><td className="num" data-k={`p-${k}`}>{v[PRIMARY]?.[k] ?? 0}</td><td className="num" data-k={`m-${k}`}>{v[MONITOR]?.[k] ?? 0}</td></tr></Fragment>))}</tbody>
          </table></div>
          <p className="text-xs text-faint">{t('rcv.both', { n: v.both })}</p></>}
        <p className="text-xs text-faint">{t('rcv.note')}</p>
      </div>
    </Card>
  );
}
