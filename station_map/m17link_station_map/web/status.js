// SPDX-License-Identifier: MIT
// Station display state. Mirrors engine.classify() in Python; tests/station_map/test_web_js.py checks both agree.

export const ORDER = ["current", "recent", "stale", "old", "no_fix", "never", "sharing_disabled"];

export function classify(st, now, thr) {
  if (st.consent_state === "withdrawn") return ["sharing_disabled", null];
  const p = st.position;
  if (!p) return [st.gps_valid_now === false ? "no_fix" : "never", null];
  const age = Math.max(0, now - p.time_t);
  if (st.gps_valid_now === false && (st.gps_state_time_t || 0) >= p.received_time_t) return ["no_fix", age];
  // No fix time: the age is only time since reception, so never "current" (see engine.classify).
  if (age < thr.current_s) return [p.fix_time_t == null ? "recent" : "current", age];
  if (age < thr.recent_s) return ["recent", age];
  if (age < thr.stale_s) return ["stale", age];
  return ["old", age];
}

export function onMap(status) {
  return status !== "never" && status !== "sharing_disabled";
}
