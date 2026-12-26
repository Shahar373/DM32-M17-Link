// SPDX-License-Identifier: MIT
export const st = {
  overview: 'סקירה', radios: 'ניהול מכשירים', editor: 'עורך ערוצים', update: 'עדכון קושחה', gateway: 'שער (Gateway)',
  tools: 'מפה ומעבדה', advanced: 'מצב מתקדם (הנדסי)', quit: 'יציאה', closed: 'התוכנה נסגרה. אפשר לסגור את החלון.',
  demo: 'מצב הדגמה: מכשירים מדומים (SIMULATION). דבר לא נקרא ממכשיר אמיתי ולא נכתב אליו.',
  noGateway: 'לא הוגדר שער', setup: 'הגדרה', system: 'מערכת', version: 'גרסה', folder: 'תיקיית נתונים', ports: 'יציאות טוריות (ללא פתיחה)',
  noPorts: 'לא נמצאו יציאות', address: 'כתובת השער', test: 'שמירה ובדיקה', reachable: 'השער זמין, גרסה', unreachable: 'השער לא עונה',
  badUrl: 'הכתובת חייבת להתחיל ב-\u2066http://\u2069 או \u2066https://\u2069, ללא שם משתמש', openWeb: 'פתיחת ממשק השער',
  gatewayHint: 'העורך פועל גם ללא שער וללא אינטרנט. הכניסה לשער נעשית בממשק שלו.', updateBackup: 'לפני עדכון יש ליצור גיבוי תצורה (לשונית גיבויים).',
  open: 'פתיחה',   launch: 'פתיחת חלון העדכון', launched: 'חלון העדכון נפתח בנפרד.',
  features: { firmware_update: 'עדכון קושחה', version_history: 'היסטוריית גרסאות', recovery: 'שחזור', mapping: 'מפה', rf_lab: 'מעבדת RF', experiment_reports: 'דוחות ניסויים' } as Record<string, string>,
  states: { unavailable: 'לא זמין', installed: 'מותקן במחשב', simulated: 'מדומה', connected: 'מחובר לשער', unknown: 'לא ידוע' } as Record<string, string>,
  reasons: { needs_gateway: 'יש להגדיר שער ולבדוק אותו', sign_in_at_gateway: 'השער דורש כניסה; בדקו בממשק שלו', updater_not_installed: 'כלי העדכון לא מותקן במחשב זה', gateway_lacks_module: 'בשער הזה הרכיב לא מותקן', demo_mode: 'בהדגמה לא מפעילים את כלי העדכון האמיתי' } as Record<string, string>,
} as const;
