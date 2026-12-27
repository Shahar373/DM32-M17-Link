// SPDX-License-Identifier: MIT
// Download buttons for position files, and what the location switches (contract C13) mean for the page they are on.
// GPX and GeoJSON hold nothing but coordinates: with the export switch off they cannot be asked for. A table can, without.
import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useLive, useResource } from '../api/live';
import type { LocationState } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { fmtDateTime } from '../lib/format';
import { Icon } from './Icon';

const FORMATS = ['gpx', 'geojson', 'csv'] as const;

export function LocationExport({ url, id, label, stationAllows = true }: { url: (fmt: string) => string; id: string; label: string; stationAllows?: boolean }) {
  const { t } = usePrefs();
  const loc = useLive().status?.location_policy;
  const [include, setInclude] = useState(false);
  const on = !!loc?.export_coordinates && stationAllows;
  return (
    <div className="space-y-1">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-xs text-muted">{label}:</span>
        {FORMATS.map((f) => {
          const inner = <><Icon name="download" size={13} />{f.toUpperCase()}</>;
          return f !== 'csv' && !on
            ? <button key={f} className="btn btn-sm" disabled data-testid={`${id}-${f}`}>{inner}</button>
            : <a key={f} className="btn btn-sm" download data-testid={`${id}-${f}`}
                href={url(f) + (f === 'csv' && on && include ? '&include_positions=true' : '')}>{inner}</a>;
        })}
        {on && <label className="inline-flex items-center gap-1 text-xs"><input type="checkbox" checked={include} data-testid={`${id}-include`}
          onChange={(e) => setInclude(e.target.checked)} />{t('loc.includePositions')} (CSV)</label>}
      </div>
      {loc && !on && <p className="text-[11px] text-warn" data-testid={`${id}-off`}>
        {t(loc.export_coordinates ? 'loc.exportStation' : 'loc.exportOff')} {!loc.export_coordinates && <Link className="underline" to="/settings">{t('loc.noticeWhere')}</Link>}</p>}
    </div>
  );
}

/** Why there is no track to show, where one could be expected. */
export function HistoryOff({ stationAllows = true }: { stationAllows?: boolean }) {
  const { t, locale } = usePrefs();
  const sw = useLive().status?.location_policy;
  // how many points are kept from before is asked for only where it is said
  const loc = useResource<LocationState>(sw && !sw.store_history && stationAllows ? '/settings/location' : null).data;
  if (!sw || (sw.store_history && stationAllows)) return null;
  return (
    <p className="text-[11px] text-warn" data-testid="history-off">
      {!stationAllows ? t('loc.stationOff') : loc && loc.kept_points > 0 && loc.kept_until
        ? t('loc.historyOff', { n: loc.kept_points, d: fmtDateTime(loc.kept_until, locale) }) : t('loc.storeOff')}
    </p>
  );
}
