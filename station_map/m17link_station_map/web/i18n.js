// SPDX-License-Identifier: MIT
// English (LTR) and Hebrew (RTL) strings. Values that mix scripts (callsigns, numbers, units) are inserted by the
// caller inside <bdi dir="ltr"> so that "-95 dBm" never becomes "dBm 95-".

export const STRINGS = {
  en: {
    app_name: "M17Link Station Map", back_home: "← Home Station",
    mode_live: "LIVE", mode_replay: "REPLAY", mode_sim: "SIMULATION",
    sources: "Sources", active: "Active", with_gps: "With GPS", last_update: "Last update",
    connected: "Connected", disconnected: "Disconnected", connecting: "Connecting…",
    search: "Search callsign or name…", sort: "Sort", sort_callsign: "Callsign", sort_heard: "Last heard",
    sort_status: "Status", sort_distance: "Distance from reference",
    f_all: "All", f_active: "Active", f_gps: "With GPS", f_stale: "Stale/old", f_nofix: "No fix", f_fav: "Favorites",
    f_sim: "Simulated", stations_n: "{n} stations", no_stations: "No stations match.",
    current: "Current", recent: "Recent", stale: "Stale", old: "Old", no_fix: "No valid fix",
    never: "Never reported", sharing_disabled: "Sharing disabled",
    current_d: "Fix younger than {a}", recent_d: "{a} to {b}", stale_d: "{a} to {b}", old_d: "Older than {a}",
    no_fix_d: "Last report had no GPS fix; marker shows the last valid position",
    never_d: "Heard, but never sent a position", sharing_disabled_d: "The station withdrew location sharing",
    legend: "Legend", heading_ind: "Heading (when moving)", cluster_ind: "Group of stations",
    sim_ind: "Simulated station", ref_ind: "Reference point",
    last_heard: "Last heard", pos_received: "Position received", fix_time: "GPS fix time",
    fix_age: "Fix age", fix_unknown: "fix time unknown", position: "Last valid position", speed: "Speed",
    altitude: "Altitude", heading: "Heading", accuracy: "Accuracy (reported)", battery: "Battery",
    rssi: "RSSI", snr: "SNR", ber: "BER", lq: "Link quality", receiver: "Last receiver", receivers: "Receivers",
    channel: "Channel", channels: "Channels", frequency: "Frequency", protocol: "Protocol", source: "Source",
    consent: "Sharing", messages: "Recent messages", history: "History", history_points: "{n} points",
    history_off: "History is off for real stations (Settings).", restarts: "Restarts", duplicates: "Duplicates merged",
    late: "Late reports", reports: "Reports", station_id: "Station ID", callsign_history: "Earlier callsigns",
    distance_ref: "From reference", unavailable: "—", ago: "{t} ago", in_future: "in {t}",
    follow: "Follow", center: "Center", trail: "Track", copy: "Copy coordinates", set_ref: "Set as reference",
    measure_from: "Measure from here", delete_history: "Delete history", merge: "Merge into…",
    merge_prompt: "Same radio under a new id? Enter the callsign or station id to merge {s} into:",
    merge_confirm: "Merge {a} into {b}? Reports for {a} will then update {b}. This cannot be undone from the map.",
    merge_none: "No such station: {s}", favorite: "Favorite", close: "Close",
    copied: "Copied", fit_all: "Fit all stations", labels: "Labels", trails: "Tracks", clusters: "Grouping",
    grid: "Grid", ruler: "Measure distance", reference: "Reference point", bookmarks: "Bookmarks",
    fullscreen: "Full screen", replay: "Replay", simulation: "Simulation", settings: "Settings", help: "Keyboard",
    theme: "Theme", language: "עברית",
    map_source: "Map", offline: "Offline", offline_ok: "Offline map", no_map: "No offline map",
    db: "Database", last_event: "Last event", latency: "Latency", render: "Render", events_s: "events/s",
    cursor: "Cursor", measure_hint: "Click points on the map or on stations. Double-click or Esc to finish.",
    measure_total: "Total", bearing: "Bearing", reverse: "Reverse",
    measure_note: "Geodesic distance between reported coordinates. Not a radio range.",
    ref_hint: "Click the map to set the reference point.", ref_clear: "Clear reference",
    bm_add: "Save current view", bm_name: "Name", bm_empty: "No bookmarks yet.",
    play: "Play", pause: "Pause", prev_ev: "Previous event", next_ev: "Next event", jump: "Jump to",
    back_live: "Back to live", replay_speed: "Speed", replay_empty: "No stored history to replay.",
    replay_note: "Replay shows stored history only; live updates continue in the background.",
    sim_title: "Simulated GPS network", scenario: "Scenario", sim_stations: "Stations", interval: "Interval (s)",
    sim_speed: "Speed", start: "Start", resume: "Resume", reset: "Reset", stop: "Stop", sim_state: "State",
    sim_running: "running", sim_paused: "paused", sim_stopped: "stopped",
    sim_banner: "SIMULATION — synthetic stations, not real radios",
    s_thresholds: "Position age thresholds", s_current: "Current below (s)", s_recent: "Recent below (s)",
    s_stale: "Stale below (s)", s_display: "Display", s_coord: "Coordinates", s_dd: "Decimal degrees",
    s_dms: "Degrees, minutes, seconds", s_history: "History", s_hist_real: "Keep history of real stations",
    s_hist_sim: "Keep history of simulated stations", s_retention: "Keep for (hours)",
    s_privacy: "Privacy and sharing", s_sharing: "Share my own location",
    s_sharing_note: "Off at every start. This application transmits nothing; the setting is for a future, approved transport.",
    s_sharing_confirm: "Type \"share my location\" to confirm:", s_sources: "Allowed sources",
    s_maps: "Offline maps", s_coverage: "Show coverage", s_full_cov: "whole area", s_rescan: "Rescan map folder", s_import_map: "Import .mbtiles…",
    s_data: "Data", s_import: "Import locations (JSONL, JSON, CSV)…", s_export: "Export",
    s_export_confirm: "The export contains station locations. Export now?",
    s_delete_all: "Delete all location history", s_delete_confirm: "Delete ALL stored location history? This cannot be undone.",
    s_delete_one: "Delete the stored history of {s}?", s_diag: "Diagnostics (redacted)", s_save: "Save",
    s_archive: "Archived stations", s_archive_note: "Not heard for {d} days: kept in the database, not on the map. Favorites are never archived or deleted automatically.", s_archive_none: "No archived stations.", s_restore: "Restore", s_restored: "Restored to the map", s_archive_more: "{n} more",
    s_saved: "Saved", s_folder: "Map folder", s_cancel: "Cancel",
    keys_title: "Keyboard", k_search: "Search", k_fit: "Fit all", k_labels: "Labels", k_trails: "Tracks",
    k_measure: "Measure", k_replay: "Replay", k_nav: "Previous / next station", k_enter: "Center selected",
    k_esc: "Cancel / close", k_help: "This help", k_fs: "Full screen",
    km: "km", m: "m", kmh: "km/h", deg: "°", sim_tag: "SIM", stations_panel: "Stations", details: "Details",
    menu: "Menu", map: "Map", coverage: "Coverage", attribution: "Attribution", missing_tiles: "Outside the map's coverage tiles are blank.",
    layers: "Map layers", fit_track: "Fit track", more_tools: "More tools", more_actions: "More actions", select_first: "Select a station first",
    mode_recorded: "RECORDED", mode_stale: "STALE", mode_waiting: "NO DATA", rec_tag: "REC", online: "online",
    online_ok: "Online map", online_loading: "Loading online map", online_partial: "Some online tiles failed",
    online_failed: "Online map unreachable — showing offline map", online_failed_nofallback: "Online map unreachable",
    online_enable: "Enable online streets…", online_disable: "Disable online maps",
    online_note: "Tiles come from an external provider, which sees your network address and the map areas you view.",
    offline_note: "Served by this application, up to zoom {n}. Nothing leaves this device.",
    overzoom: "Offline map detail ends at zoom {n}: the picture is enlarged and is not street level.",
    online_confirm: "Enable OpenStreetMap online tiles for this Station Map?\n\nThe tile provider will receive your IP address, this page's address and the map areas you view, which can indicate where stations are. Station names, messages and telemetry are not sent.",
    track_stored: "From stored history.", track_session: "Only what this page has received since it was opened.",
    reconnecting: "Connection lost — reconnecting", err: "Error",
  },
  he: {
    app_name: "M17Link מפת תחנות", back_home: "→ תחנת הבית",
    mode_live: "חי", mode_replay: "הפעלה חוזרת", mode_sim: "סימולציה",
    sources: "מקורות", active: "פעילות", with_gps: "עם GPS", last_update: "עדכון אחרון",
    connected: "מחובר", disconnected: "מנותק", connecting: "מתחבר…",
    search: "חיפוש אות קריאה או שם…", sort: "מיון", sort_callsign: "אות קריאה", sort_heard: "נשמעה לאחרונה",
    sort_status: "מצב", sort_distance: "מרחק מנקודת הייחוס",
    f_all: "הכול", f_active: "פעילות", f_gps: "עם GPS", f_stale: "מיושנות", f_nofix: "ללא קיבוע", f_fav: "מועדפות",
    f_sim: "מדומות", stations_n: "{n} תחנות", no_stations: "אין תחנות מתאימות.",
    current: "עדכני", recent: "מהזמן האחרון", stale: "מיושן", old: "ישן", no_fix: "אין קיבוע GPS תקף",
    never: "לא דיווחה מיקום", sharing_disabled: "השיתוף כבוי",
    current_d: "קיבוע צעיר מ־{a}", recent_d: "{a} עד {b}", stale_d: "{a} עד {b}", old_d: "ישן מ־{a}",
    no_fix_d: "בדיווח האחרון לא היה קיבוע GPS; הסמן מראה את המיקום התקף האחרון",
    never_d: "נשמעה, אך מעולם לא שלחה מיקום", sharing_disabled_d: "התחנה ביטלה את שיתוף המיקום",
    legend: "מקרא", heading_ind: "כיוון תנועה (בזמן תנועה)", cluster_ind: "קבוצת תחנות",
    sim_ind: "תחנה מדומה", ref_ind: "נקודת ייחוס",
    last_heard: "נשמעה לאחרונה", pos_received: "המיקום התקבל", fix_time: "זמן קיבוע GPS",
    fix_age: "גיל הקיבוע", fix_unknown: "זמן הקיבוע לא ידוע", position: "המיקום התקף האחרון", speed: "מהירות",
    altitude: "גובה", heading: "כיוון", accuracy: "דיוק (מדווח)", battery: "סוללה",
    rssi: "RSSI", snr: "SNR", ber: "BER", lq: "איכות קישור", receiver: "המקלט האחרון", receivers: "מקלטים",
    channel: "ערוץ", channels: "ערוצים", frequency: "תדר", protocol: "פרוטוקול", source: "מקור",
    consent: "שיתוף", messages: "הודעות אחרונות", history: "היסטוריה", history_points: "{n} נקודות",
    history_off: "ההיסטוריה של תחנות אמיתיות כבויה (הגדרות).", restarts: "הפעלות מחדש", duplicates: "כפילויות שאוחדו",
    late: "דיווחים מאוחרים", reports: "דיווחים", station_id: "מזהה תחנה", callsign_history: "אותות קריאה קודמים",
    distance_ref: "מנקודת הייחוס", unavailable: "—", ago: "לפני {t}", in_future: "בעוד {t}",
    follow: "מעקב", center: "מרכוז", trail: "מסלול", copy: "העתקת קואורדינטות", set_ref: "קבע כנקודת ייחוס",
    measure_from: "מדידה מכאן", delete_history: "מחיקת היסטוריה", merge: "מיזוג לתחנה…",
    merge_prompt: "אותו מכשיר תחת מזהה חדש? הזינו את אות הקריאה או מזהה התחנה שאליה למזג את {s}:",
    merge_confirm: "למזג את {a} לתוך {b}? דיווחים של {a} יעדכנו מעתה את {b}. אי אפשר לבטל זאת מהמפה.",
    merge_none: "אין תחנה כזו: {s}", favorite: "מועדפת", close: "סגירה",
    copied: "הועתק", fit_all: "הצג את כל התחנות", labels: "תוויות", trails: "מסלולים", clusters: "קיבוץ",
    grid: "רשת", ruler: "מדידת מרחק", reference: "נקודת ייחוס", bookmarks: "סימניות",
    fullscreen: "מסך מלא", replay: "הפעלה חוזרת", simulation: "סימולציה", settings: "הגדרות", help: "מקלדת",
    theme: "ערכת צבעים", language: "English",
    map_source: "מפה", offline: "לא מקוון", offline_ok: "מפה לא מקוונת", no_map: "אין מפה לא מקוונת",
    db: "מסד נתונים", last_event: "אירוע אחרון", latency: "השהיה", render: "ציור", events_s: "אירועים/שנ׳",
    cursor: "סמן", measure_hint: "לחצו על נקודות במפה או על תחנות. לחיצה כפולה או Esc לסיום.",
    measure_total: "סה״כ", bearing: "כיוון", reverse: "כיוון חוזר",
    measure_note: "מרחק גאודטי בין קואורדינטות מדווחות. אין זה טווח קשר.",
    ref_hint: "לחצו על המפה כדי לקבוע נקודת ייחוס.", ref_clear: "ניקוי נקודת הייחוס",
    bm_add: "שמירת התצוגה הנוכחית", bm_name: "שם", bm_empty: "אין סימניות עדיין.",
    play: "ניגון", pause: "השהיה", prev_ev: "האירוע הקודם", next_ev: "האירוע הבא", jump: "מעבר אל",
    back_live: "חזרה לחי", replay_speed: "מהירות", replay_empty: "אין היסטוריה שמורה להפעלה חוזרת.",
    replay_note: "ההפעלה החוזרת מציגה היסטוריה שמורה בלבד; העדכונים החיים ממשיכים ברקע.",
    sim_title: "רשת GPS מדומה", scenario: "תרחיש", sim_stations: "תחנות", interval: "מרווח (שנ׳)",
    sim_speed: "מהירות", start: "התחלה", resume: "המשך", reset: "איפוס", stop: "עצירה", sim_state: "מצב",
    sim_running: "פועלת", sim_paused: "מושהית", sim_stopped: "עצורה",
    sim_banner: "סימולציה — תחנות מלאכותיות, לא מכשירים אמיתיים",
    s_thresholds: "ספי גיל המיקום", s_current: "עדכני מתחת ל־(שנ׳)", s_recent: "מהזמן האחרון מתחת ל־(שנ׳)",
    s_stale: "מיושן מתחת ל־(שנ׳)", s_display: "תצוגה", s_coord: "קואורדינטות", s_dd: "מעלות עשרוניות",
    s_dms: "מעלות, דקות, שניות", s_history: "היסטוריה", s_hist_real: "שמירת היסטוריה של תחנות אמיתיות",
    s_hist_sim: "שמירת היסטוריה של תחנות מדומות", s_retention: "משך שמירה (שעות)",
    s_privacy: "פרטיות ושיתוף", s_sharing: "שיתוף המיקום שלי",
    s_sharing_note: "כבוי בכל הפעלה. היישום אינו משדר דבר; ההגדרה מיועדת לערוץ עתידי מאושר.",
    s_sharing_confirm: "הקלידו \"share my location\" לאישור:", s_sources: "מקורות מורשים",
    s_maps: "מפות לא מקוונות", s_coverage: "הצגת הכיסוי", s_full_cov: "כל השטח", s_rescan: "סריקה מחדש של תיקיית המפות", s_import_map: "ייבוא ‎.mbtiles…",
    s_data: "נתונים", s_import: "ייבוא מיקומים (JSONL, JSON, CSV)…", s_export: "ייצוא",
    s_export_confirm: "הקובץ המיוצא מכיל מיקומי תחנות. לייצא עכשיו?",
    s_delete_all: "מחיקת כל היסטוריית המיקומים", s_delete_confirm: "למחוק את כל היסטוריית המיקומים השמורה? אי אפשר לבטל.",
    s_delete_one: "למחוק את ההיסטוריה השמורה של {s}?", s_diag: "אבחון (ללא פרטים מזהים)", s_save: "שמירה",
    s_archive: "תחנות בארכיון", s_archive_note: "לא נשמעו {d} ימים: נשמרות במסד הנתונים ולא מוצגות במפה. מועדפים לעולם לא עוברים לארכיון ולא נמחקים אוטומטית.", s_archive_none: "אין תחנות בארכיון.", s_restore: "שחזור", s_restored: "שוחזרה למפה", s_archive_more: "עוד {n}",
    s_saved: "נשמר", s_folder: "תיקיית המפות", s_cancel: "ביטול",
    keys_title: "מקלדת", k_search: "חיפוש", k_fit: "הצג הכול", k_labels: "תוויות", k_trails: "מסלולים",
    k_measure: "מדידה", k_replay: "הפעלה חוזרת", k_nav: "התחנה הקודמת / הבאה", k_enter: "מרכוז הנבחרת",
    k_esc: "ביטול / סגירה", k_help: "עזרה זו", k_fs: "מסך מלא",
    km: "ק״מ", m: "מ׳", kmh: "קמ״ש", deg: "°", sim_tag: "מדומה", stations_panel: "תחנות", details: "פרטים",
    menu: "תפריט", map: "מפה", coverage: "כיסוי", attribution: "ייחוס", missing_tiles: "מחוץ לכיסוי המפה האריחים ריקים.",
    layers: "שכבות מפה", fit_track: "התאמה למסלול", more_tools: "כלים נוספים", more_actions: "פעולות נוספות", select_first: "בחרו תחנה תחילה",
    mode_recorded: "מוקלט", mode_stale: "מיושן", mode_waiting: "אין נתונים", rec_tag: "מוקלט", online: "מקוונת",
    online_ok: "מפה מקוונת", online_loading: "טוען מפה מקוונת", online_partial: "חלק מהאריחים המקוונים נכשלו",
    online_failed: "המפה המקוונת אינה זמינה — מוצגת המפה המקומית", online_failed_nofallback: "המפה המקוונת אינה זמינה",
    online_enable: "הפעלת מפת רחובות מקוונת…", online_disable: "כיבוי מפות מקוונות",
    online_note: "האריחים מגיעים מספק חיצוני, שרואה את כתובת הרשת שלכם ואת אזורי המפה שאתם צופים בהם.",
    offline_note: "מוגשת מהיישום עצמו, עד זום {n}. שום מידע לא יוצא מהמכשיר.",
    overzoom: "פירוט המפה המקומית מסתיים בזום {n}: התמונה מוגדלת ואינה ברמת רחוב.",
    online_confirm: "להפעיל אריחים מקוונים של OpenStreetMap במפת התחנות?\n\nספק האריחים יקבל את כתובת ה־IP שלכם, את כתובת הדף ואת אזורי המפה שאתם צופים בהם, ומהם אפשר להסיק היכן נמצאות התחנות. שמות תחנות, הודעות וטלמטריה אינם נשלחים.",
    track_stored: "מההיסטוריה השמורה.", track_session: "רק מה שהתקבל בדף הזה מאז שנפתח.",
    reconnecting: "החיבור נותק — מתחבר מחדש", err: "שגיאה",
  },
};

let lang = "en";

export function setLang(l) {
  lang = STRINGS[l] ? l : "en";
  document.documentElement.lang = lang;
  document.documentElement.dir = lang === "he" ? "rtl" : "ltr";
  document.querySelectorAll("[data-i18n]").forEach((el) => { el.textContent = t(el.dataset.i18n); });
  document.querySelectorAll("[data-i18n-title]").forEach((el) => {
    el.title = t(el.dataset.i18nTitle);
    el.setAttribute("aria-label", t(el.dataset.i18nTitle));
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((el) => { el.placeholder = t(el.dataset.i18nPlaceholder); });
}

export function getLang() { return lang; }

export function t(key, vars) {
  let s = (STRINGS[lang] && STRINGS[lang][key]) ?? STRINGS.en[key] ?? key;
  if (vars) for (const [k, v] of Object.entries(vars)) s = s.replaceAll(`{${k}}`, v);
  return s;
}

export function fmtDuration(sec) {
  if (sec == null || !isFinite(sec)) return t("unavailable");
  const he = lang === "he";
  const s = Math.max(0, Math.round(sec));
  if (s < 60) return he ? `${s} שנ׳` : `${s}s`;
  if (s < 3600) return he ? `${Math.floor(s / 60)} דק׳ ${s % 60} שנ׳` : `${Math.floor(s / 60)}m ${s % 60}s`;
  if (s < 86400) return he ? `${Math.floor(s / 3600)} שע׳ ${Math.floor((s % 3600) / 60)} דק׳` : `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
  return he ? `${Math.floor(s / 86400)} ימים` : `${Math.floor(s / 86400)}d ${Math.floor((s % 86400) / 3600)}h`;
}

export function fmtAgo(sec) {
  if (sec == null) return t("unavailable");
  return sec < -1 ? t("in_future", { t: fmtDuration(-sec) }) : t("ago", { t: fmtDuration(sec) });
}
