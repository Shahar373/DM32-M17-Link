// SPDX-License-Identifier: MIT
// Firmware update of radio B over the Pi's USB cable. Hebrew and right to left whatever the application's language is.
// Registered by the application shell (features/update-shell).
import { useCallback, useEffect, useState } from 'react';
import { ApiError } from '../../api/client';
import { ActionButton, Card, Chip, Empty, Modal } from '../../components/ui';
import { updateApi, type Answer, type Kind, type Status } from './api';

type Ask = { title: string; digits: string; run: (typed: string) => Promise<Answer> };

const Code = ({ children }: { children: string }) => <bdi dir="ltr" className="num">{children}</bdi>;

function errorText(e: unknown) {
  // for a refusal of the updater, ``detail`` is its Hebrew sentence
  return e instanceof ApiError ? e.detail || e.code : String(e);
}

export default function UpdatePage() {
  const [s, setS] = useState<Status | null>(null);
  const [problem, setProblem] = useState('');
  const [target, setTarget] = useState('');
  const [ask, setAsk] = useState<Ask | null>(null);
  const [typed, setTyped] = useState('');
  const [starting, setStarting] = useState(false);

  const load = useCallback(() => updateApi.status().then(setS).catch((e) => setProblem(errorText(e))), []);
  useEffect(() => {
    load();
    const t = window.setInterval(load, 1000);
    return () => window.clearInterval(t);
  }, [load]);

  const act = async (run: () => Promise<Answer>) => {
    setProblem('');
    try {
      const r = await run();
      if (r.ok === null) setProblem('שירות העדכון לא ענה בזמן. לא ידוע אם הבקשה התקבלה: המצב שלמטה יראה.');
    } catch (e) { setProblem(errorText(e)); }
    load();
  };

  const d = s?.device;
  const job = s?.job;
  const chosen = s?.artifacts?.find((a) => a.sha256 === target) ?? s?.artifacts?.[0];
  const ready = !!(s?.online && d && s.tool?.available && !s.busy);
  const write = (kind: Kind, title: string) => chosen && d &&
    setAsk({ title, digits: chosen.confirm, run: (c) => updateApi.start(kind, d.device_id, chosen.sha256, c) });

  return (
    <div className="space-y-3" dir="rtl" lang="he" data-testid="update-page">
      <h1 className="text-lg font-semibold text-fg">עדכון קושחה למכשיר B</h1>
      {problem && <p role="alert" className="rounded border border-bad/40 bg-bad/10 px-2.5 py-1.5 text-[13px] text-bad"><bdi>{problem}</bdi></p>}
      {!s ? <Empty>טוען…</Empty> : !s.installed ? <Empty>שירות העדכון לא מותקן בשער הזה.</Empty>
        : !s.online ? <Empty>שירות העדכון לא פועל. אי אפשר להתחיל עדכון ולא ידוע המצב הנוכחי.</Empty> : !d ? <Empty>מכשיר B עוד לא רשום בשירות העדכון.</Empty> : (
          <div className="grid gap-3 lg:grid-cols-2">
            <Card title="המכשיר">
              <dl className="grid grid-cols-[7rem_1fr] gap-y-1 text-[13px]">
                <dt className="text-muted">מכשיר</dt><dd><Code>{`${d.label} · ${d.callsign}`}</Code></dd>
                <dt className="text-muted">גרסה נוכחית</dt>
                <dd><bdi>{d.current_he}</bdi>{d.current.commit && <> · קומיט <Code>{d.current.commit.slice(0, 8)}</Code></>}
                  {d.current.seen && <> · נקרא בתאריך <Code>{d.current.seen}</Code></>}</dd>
                <dt className="text-muted">עבדה לאחרונה</dt><dd><bdi>{d.working_he}</bdi></dd>
                {d.unconfirmed_he && <><dt className="text-warn">לא אושרה</dt><dd className="text-warn"><bdi>{d.unconfirmed_he}</bdi></dd></>}
                <dt className="text-muted">גיבוי</dt><dd>{d.backup_he}</dd>
              </dl>
              {!s.tool?.available && <p className="mt-2 text-[13px] text-bad">{s.tool?.problem_he}</p>}
              <div className="mt-3 flex flex-wrap gap-1.5">
                <ActionButton className="btn-sm" disabled={!ready} onClick={() => act(() => updateApi.start('identify', d.device_id))}>זיהוי המכשיר</ActionButton>
                <ActionButton className="btn-sm" disabled={!ready} onClick={() => act(() => updateApi.start('config_backup', d.device_id))}>גיבוי זיכרון הנתונים (ארוך)</ActionButton>
              </div>
            </Card>

            <Card title="גרסת יעד">
              {!chosen ? <Empty>אין חבילה מקומית. מעתיקים חבילה לתיקיית הקליטה של שירות העדכון.</Empty> : (
                <div className="space-y-2 text-[13px]">
                  <select className="input" value={chosen.sha256} onChange={(e) => setTarget(e.target.value)} aria-label="גרסה" data-testid="update-target">
                    {s.artifacts!.map((a) => <option key={a.sha256} value={a.sha256}>{`${a.name} · ${a.label_he}${a.previous ? ' · הותקנה בעבר' : ''}`}</option>)}
                  </select>
                  <p>קומיט <Code>{chosen.commit.slice(0, 8)}</Code> · <Code>{`SHA-256 …${chosen.confirm}`}</Code></p>
                  <p><Chip tone={chosen.compatible ? 'ok' : 'bad'}>{chosen.compatibility_he}</Chip>{' '}
                    <Chip tone={chosen.authorized ? 'ok' : 'warn'}>{chosen.authorized ? 'אושרה להתקנה' : 'עוד לא אושרה'}</Chip></p>
                  {chosen.no_answer_he && <p className="font-semibold text-warn">{chosen.no_answer_he}</p>}
                  <div className="flex flex-wrap gap-1.5">
                    <ActionButton className="btn-sm" disabled={!ready || chosen.authorized || !chosen.compatible}
                      onClick={() => setAsk({ title: 'אישור הגרסה', digits: chosen.confirm, run: (c) => updateApi.authorize(d.device_id, chosen.sha256, c) })}>אישור הגרסה…</ActionButton>
                    <ActionButton className="btn-sm btn-primary" disabled={!ready || !chosen.authorized || !chosen.compatible || s.needs_recovery}
                      onClick={() => setStarting(true)}>עדכון…</ActionButton>
                  </div>
                </div>
              )}
            </Card>

            <Card title="התקדמות" className="lg:col-span-2">
              {!job ? <Empty>עוד לא בוצעה פעולה.</Empty> : (
                <div className="space-y-2 text-[13px]" aria-live="polite" data-testid="update-job">
                  <p className="font-semibold">{job.kind_he}: {job.state_he}</p>
                  {job.step_he && <p>{job.step_he}</p>}
                  {job.percent !== null && <progress className="w-full" max={100} value={job.percent} />}
                  {job.action_he && <p className="whitespace-pre-line rounded border border-warn/45 bg-warn/10 px-2.5 py-2 text-[15px] font-semibold text-warn">{job.action_he}</p>}
                  {job.waiting_off && (
                    <ActionButton className="btn-sm btn-primary" onClick={() => act(() => updateApi.radioOff(job.job_id, true))}>המכשיר כבוי</ActionButton>
                  )}
                  {job.waiting_restart && (
                    <div className="flex flex-wrap gap-1.5">
                      <ActionButton className="btn-sm btn-primary" onClick={() => act(() => updateApi.restarted(job.job_id, true))}>עלה תקין</ActionButton>
                      <ActionButton className="btn-sm btn-danger" onClick={() => act(() => updateApi.restarted(job.job_id, false))}>לא עלה</ActionButton>
                    </div>
                  )}
                  {job.can_cancel && <ActionButton className="btn-sm" onClick={() => act(() => updateApi.cancel(job.job_id))}>ביטול</ActionButton>}
                  {job.running && !job.can_cancel && <p className="text-muted">הכתיבה התחילה: אי אפשר לבטל. לא לנתק את הכבל ולא לכבות.</p>}
                  {job.error_he && <p className="text-bad">{job.error_he}</p>}
                  {job.error_detail && <p className="text-faint"><Code>{job.error_detail}</Code></p>}
                  {job.success_he && <p className="font-semibold text-ok">{job.success_he}</p>}
                  {job.installed_he && <p className="rounded border border-warn/45 bg-warn/10 px-2.5 py-2 text-[15px] font-semibold text-ok">{job.installed_he}</p>}
                  {job.lines.length > 0 && (
                    <dl className="grid grid-cols-[7rem_1fr] gap-y-1" data-testid="update-lines">
                      {job.lines.map((l) => (
                        <div key={l.key} className="contents" data-line={l.key} data-state={l.state}>
                          <dt className="text-muted">{l.label_he}</dt>
                          <dd className={{ ok: 'text-ok', bad: 'text-bad', warn: 'text-warn', none: '' }[l.tone]}>{l.text_he}</dd>
                        </div>
                      ))}
                    </dl>
                  )}
                  {job.warning_he && <p className="rounded border border-warn/45 bg-warn/10 px-2.5 py-2 font-semibold text-warn">{job.warning_he}</p>}
                  {job.gateway_next_he && <p className="font-semibold text-warn">{job.gateway_next_he}</p>}
                </div>
              )}
              {s.can_give_back && (
                <div className="mt-2 text-[13px]">
                  {s.gateway?.text_he && <p className="mb-1 font-semibold text-warn">{s.gateway.text_he}</p>}
                  <ActionButton className="btn-sm" onClick={() => act(() => updateApi.giveBack(d.device_id))}>החזרת הכבל ל־Gateway</ActionButton>
                </div>
              )}
            </Card>

            {s.offer_recovery !== false && <Card title="שחזור" className="lg:col-span-2">
              <div className="space-y-2 text-[13px]">
                {s.needs_recovery && <p className="text-bad">{s.needs_recovery_he}</p>}
                {s.no_way_back_he && <p className="text-warn">{s.no_way_back_he}</p>}
                {job && job.recovery !== 'none' && <p>{job.recovery_he}</p>}
                {s.can_check && !s.busy && (
                  <ActionButton className="btn-sm btn-primary" onClick={() => act(() => updateApi.start('check', d.device_id))}>בדיקת ההתקנה</ActionButton>
                )}{' '}
                {d.recovery_confirm && (
                  <ActionButton className="btn-sm" disabled={!ready}
                    onClick={() => setAsk({ title: 'שחזור לגרסה האחרונה שעבדה', digits: d.recovery_confirm!, run: (c) => updateApi.start('recover', d.device_id, undefined, c) })}>שחזור לגרסה האחרונה שעבדה…</ActionButton>
                )}{' '}
                {d.saved_confirm && (<>
                  <ActionButton className="btn-sm" disabled={!ready}
                    onClick={() => setAsk({ title: 'שחזור לתוכנה שהייתה במכשיר לפני העדכון', digits: d.saved_confirm!, run: (c) => updateApi.start('recover', d.device_id, 'saved', c) })}>שחזור לתוכנה שהייתה במכשיר לפני העדכון…</ActionButton>
                  <p className="text-warn">{d.saved_warning_he}</p>
                </>)}
                <ActionButton className="btn-sm" disabled={!ready || !chosen || !chosen.compatible} onClick={() => write('recover', 'שחזור לגרסה שנבחרה')}>שחזור לגרסה שנבחרה…</ActionButton>
                <p className="text-muted">חזרה לקושחת היצרן נעשית רק מהמחשב. זיכרון הנתונים אינו משוחזר בשום מסלול.</p>
              </div>
            </Card>}
          </div>
        )}
      <Modal open={starting} onClose={() => setStarting(false)} title="התחלת עדכון">
        {d && chosen && (
          <div dir="rtl" className="space-y-3 text-[13px]" data-testid="update-start">
            <dl className="grid grid-cols-[7rem_1fr] gap-y-1">
              <dt className="text-muted">מכשיר</dt><dd><Code>{`${d.label} · ${d.callsign}`}</Code></dd>
              <dt className="text-muted">גרסה מותקנת</dt><dd><bdi>{d.current_he}</bdi></dd>
              <dt className="text-muted">גרסה חדשה</dt><dd><bdi>{chosen.name}</bdi></dd>
              <dt className="text-muted">SHA-256</dt><dd className="break-all"><Code>{chosen.sha256}</Code></dd>
            </dl>
            <p className="font-semibold text-warn">המכשיר לא יעבוד בזמן העדכון.</p>
            {d.first_update_he && <p className="text-warn">{d.first_update_he}</p>}
            <div className="flex justify-end gap-2">
              <button type="button" className="btn" onClick={() => setStarting(false)}>ביטול</button>
              <button type="button" className="btn btn-primary" disabled={!ready}
                onClick={() => { setStarting(false); act(() => updateApi.start('update', d.device_id, chosen.sha256, chosen.confirm)); }}>
                עדכן את מכשיר <Code>{`${d.label} · ${d.callsign}`}</Code>
              </button>
            </div>
          </div>
        )}
      </Modal>
      <Modal open={!!ask} onClose={() => { setAsk(null); setTyped(''); }} title={ask?.title ?? ''}>
        {ask && d && (
          <form dir="rtl" className="space-y-3 text-[13px]" onSubmit={(e) => { e.preventDefault(); const a = ask; const c = typed; setAsk(null); setTyped(''); act(() => a.run(c)); }}>
            <p>מכשיר <Code>{`${d.label} · ${d.callsign}`}</Code>. לאישור מקלידים את 8 התווים <Code>{ask.digits}</Code>.</p>
            <input className="input font-mono" dir="ltr" maxLength={8} autoComplete="off" value={typed} onChange={(e) => setTyped(e.target.value)} aria-label="8 התווים" />
            <div className="flex justify-end gap-2">
              <button type="button" className="btn" onClick={() => { setAsk(null); setTyped(''); }}>ביטול</button>
              <button type="submit" className="btn btn-primary" disabled={typed.trim().toLowerCase() !== ask.digits}>אישור</button>
            </div>
          </form>
        )}
      </Modal>
    </div>
  );
}
