// SPDX-License-Identifier: MIT
// Said once after an upgrade to the four location switches (contract C13): what is off now, what is kept, where to switch on.
import { Link } from 'react-router-dom';
import { api } from '../api/client';
import { useLive, useResource } from '../api/live';
import type { LocationState } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { useAuth } from '../lib/auth';
import { useAction } from './ui';

/** Asks for its details only when the status says there is something to say. */
export default function LocationNotice() {
  return useLive().status?.location_notice ? <Notice /> : null;
}

function Notice() {
  const { t } = usePrefs();
  const { isAdmin } = useAuth();
  const run = useAction();
  const s = useResource<LocationState>('/settings/location');
  const d = s.data;
  if (!d?.notice) return null;
  const off = ([['store_history', 'loc.store'], ['external_sharing', 'loc.share'], ['export_coordinates', 'loc.export']] as const)
    .filter(([k]) => !d[k]).map(([, label]) => t(label));
  return (
    <div role="status" data-testid="location-notice" className="space-y-1 rounded border border-warn/40 bg-warn/10 p-3 text-[13px]">
      <p className="font-medium">{t('loc.noticeTitle')}</p>
      {off.length > 0 && <p>{t('loc.noticeOff')} {off.join(' · ')}</p>}
      <p>{t('loc.noticeKept', { n: d.kept_points })}</p>
      <div className="flex flex-wrap gap-2 pt-1">
        <Link className="btn btn-sm btn-primary" to="/settings">{t('loc.noticeWhere')}</Link>
        {isAdmin && <button className="btn btn-sm" onClick={() => run(() => api.post('/settings/location/notice', {}).then(() => s.reload()))}>{t('loc.noticeSeen')}</button>}
      </div>
    </div>
  );
}
