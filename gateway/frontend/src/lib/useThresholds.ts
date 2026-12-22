// SPDX-License-Identifier: MIT
import { useResource } from '../api/live';
import type { SettingsResp } from '../api/types';
import { DEFAULT_THRESHOLDS, type Thresholds } from './station';

export function useThresholds(): Thresholds {
  const s = useResource<SettingsResp>('/settings');
  const c = s.data?.config;
  return {
    staleS: c?.location?.stale_after_s ?? DEFAULT_THRESHOLDS.staleS,
    lostS: c?.location?.lost_after_s ?? DEFAULT_THRESHOLDS.lostS,
    telemetryStaleS: c?.telemetry?.stale_after_s ?? DEFAULT_THRESHOLDS.telemetryStaleS,
  };
}
