// SPDX-License-Identifier: MIT
// The four location switches (contract C13). One change per request; switching on storing, sharing or export is confirmed.
import { useState } from 'react';
import { api } from '../api/client';
import { live } from '../api/live';
import type { LocationState, LocationSwitch } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { useAuth } from '../lib/auth';
import { fmtDateTime } from '../lib/format';
import { Confirm, Toggle, useAction } from './ui';

const ROWS = [
  { key: 'local_display', id: 'loc-display', label: 'loc.display', note: 'loc.displayNote' },
  { key: 'store_history', id: 'loc-store', label: 'loc.store', note: 'loc.storeNote' },
  { key: 'external_sharing', id: 'share-toggle', label: 'loc.share', note: 'loc.shareNote' },
  { key: 'export_coordinates', id: 'loc-export', label: 'loc.export', note: 'loc.exportNote' },
] as const;

export default function LocationSwitches({ state, reload }: { state?: LocationState; reload: () => void }) {
  const { t, lang } = usePrefs();
  const { isAdmin } = useAuth();
  const run = useAction();
  const [ask, setAsk] = useState<LocationSwitch | null>(null);
  const set = (k: LocationSwitch, value: boolean) => run(() => api.post('/settings/location', { switch: k, value, confirm: value })
    .then(() => { reload(); live.refreshStatus(); }), 'st.saved');
  const until = state?.kept_until ? fmtDateTime(state.kept_until, lang === 'he' ? 'he-IL' : 'en-GB') : '';
  const asked = ROWS.find((r) => r.key === ask);
  return (
    <div className="space-y-3" data-testid="location-switches">
      {ROWS.map((r) => (
        <div key={r.key}>
          <Toggle checked={state?.[r.key] ?? false} disabled={!isAdmin || !state} title={isAdmin ? undefined : t('auth.adminOnly')}
            label={t(r.label)} id={r.id} onChange={(v) => (v && r.key !== 'local_display' ? setAsk(r.key) : set(r.key, v))} />
          <p className="text-[11px] text-faint">{t(r.note, { d: state?.retention_days ?? '—' })}</p>
          {r.key === 'store_history' && state && !state.store_history && state.kept_points > 0 &&
            <p className="text-[11px] text-warn" data-testid="history-off">{t('loc.historyOff', { n: state.kept_points, d: until })}</p>}
        </div>
      ))}
      <Confirm open={ask !== null} title={asked ? t(asked.label) : ''} confirmLabel={t('set.enable')} danger
        body={<p>{ask === 'external_sharing' ? t('set.privacy') : asked ? t(asked.note, { d: state?.retention_days ?? '—' }) : ''}</p>}
        onCancel={() => setAsk(null)} onConfirm={() => { if (ask) set(ask, true); setAsk(null); }} />
    </div>
  );
}
