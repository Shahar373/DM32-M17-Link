// SPDX-License-Identifier: MIT
// Reading the radio's stored configuration: progress, what was read, verified snapshots. Nothing here writes to a radio.
import { useCallback, useEffect, useState } from 'react';
import { he } from './he';
import type { CpsClient, Diff, Draft, Issue } from './client';
import { Card, DiffView, Ltr, Select } from './parts';
import type { Call, Msg } from './Tools';

type Job = { state: 'idle' | 'running' | 'done' | 'failed'; step?: string; done?: number; total?: number; message_he?: string | null; snapshot?: string | null };
type Row = { id: string; ok: boolean; created?: string; channels?: number };
type Status = { available: boolean; reason: string | null; simulated: boolean; job: Job; snapshots: Row[] };
type Note = { code: string; params: Record<string, unknown> };
type Report = { digest: string; counts: Record<string, number>; m17_channels: number; callsign: string | null; zone_channels_max: number; notes: Note[]; issues: Issue[] };
type Change = { id: number; name: string; fields?: { field: string; old: unknown; new: unknown }[] };
type Compared = { empty: boolean; bytes_identical: boolean; settings: { field: string; old: unknown; new: unknown }[]; kinds: Record<string, { added: Change[]; removed: Change[]; changed: Change[] }> };
type Preview = { diff: Diff; notes: Note[]; issues: Issue[] };

const t_ = he.stored;
const show = (v: unknown) => (v === null || v === undefined ? '—' : String(v));
const kinds: Record<string, string> = { channels: he.channels, zones: he.zones, contacts: he.contacts, rx_lists: t_.rxLists };

function Notes({ notes, msg }: { notes: Note[]; msg: Msg }) {
  return <ul className="text-sm text-warn">{notes.slice(0, 40).map((n, i) => (
    <li key={i}>{msg[n.code] ?? n.code} {n.params.name !== undefined && <bdi>{String(n.params.shown ?? n.params.name)}</bdi>} {n.params.number !== undefined && <Ltr>#{String(n.params.number)}</Ltr>} {n.params.tone !== undefined && <Ltr>{String(n.params.tone)}</Ltr>}</li>))}</ul>;
}

export function StoredConfig({ client, draft, call, msg, fail }: { client: CpsClient; draft: Draft; call: Call; msg: Msg; fail: (e: unknown) => void }) {
  const [status, setStatus] = useState<Status | null>(null);
  const [picked, setPicked] = useState('');
  const [older, setOlder] = useState('');
  const [report, setReport] = useState<Report | null>(null);
  const [compared, setCompared] = useState<Compared | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const t = draft.target;
  const base = `/cps/targets/${t}/codeplug`;
  const load = useCallback(() => client.get<Status>(base).then(setStatus).catch(fail), [client, base, fail]);
  useEffect(() => { setStatus(null); setPicked(''); setOlder(''); void load(); }, [load]);
  const running = status?.job.state === 'running';
  useEffect(() => {
    if (!running) return;
    const timer = window.setInterval(() => void load(), 300);
    return () => window.clearInterval(timer);
  }, [running, load]);
  const newest = status?.snapshots.find((s) => s.ok)?.id ?? '';
  useEffect(() => { if (newest) setPicked(newest); }, [newest]);
  useEffect(() => {
    setReport(null); setCompared(null); setPreview(null);
    if (picked) client.get<{ report: Report }>(`${base}/snapshots/${picked}`).then((r) => setReport(r.report)).catch(fail);
  }, [client, base, picked, fail]);
  useEffect(() => { setPreview(null); }, [draft.version]);
  if (!status) return null;
  const post = async (path: string) => { try { await client.post(path, {}); await load(); } catch (e) { fail(e); } };
  const exp = () => client.text(`${base}/snapshots/${picked}/export`).then((text) => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text], { type: 'application/json' }));
    a.download = `m17link-radio-${t}-${picked}`;
    document.body.append(a); a.click(); a.remove(); URL.revokeObjectURL(a.href);
  }).catch(fail);
  const job = status.job;
  const options = status.snapshots.filter((s) => s.ok).map((s) => [s.id, `${s.created} (${s.channels})`] as [string, string]);
  return (
    <Card title={t_.title}>
      <p className="text-xs text-muted">{t_.hint}</p>
      {!status.available && <p className="mt-2 text-sm text-warn">{msg[String(status.reason)] ?? status.reason}</p>}
      {status.available && (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <button className="btn" data-action="codeplug-read" disabled={!client.canEdit || running} onClick={() => void post(`${base}/read`)}>{t_.read}</button>
          {running && <button className="btn" onClick={() => void post(`${base}/cancel`)}>{he.cancel}</button>}
          {status.simulated && <span className="text-sm text-sim">{t_.synthetic}</span>}
        </div>
      )}
      {running && (
        <div className="mt-2" role="status">
          <p className="text-sm">{t_.steps[job.step ?? ''] ?? job.step} <Ltr>{job.done}/{job.total}</Ltr></p>
          <progress className="w-full" max={job.total || 1} value={job.done || 0} />
        </div>
      )}
      {job.state === 'failed' && <p role="alert" className="mt-2 text-sm font-semibold text-bad">{job.message_he}</p>}
      {job.state === 'done' && <p role="status" className="mt-2 text-sm font-semibold text-ok">{t_.done}</p>}
      {status.snapshots.some((s) => !s.ok) && <p className="mt-2 text-sm text-bad">{t_.damaged}</p>}
      {options.length > 0 && <div className="mt-3 max-w-md"><span className="label">{t_.snapshot}</span><Select value={picked} onChange={setPicked} options={options} /></div>}
      {report && (
        <div className="mt-2 space-y-2" data-section="codeplug-report">
          <p className="text-sm">{he.channels} <Ltr>{report.counts.channels}</Ltr> (M17 <Ltr>{report.m17_channels}</Ltr>) · {he.zones} <Ltr>{report.counts.zones}</Ltr> (<Ltr>{report.zone_channels_max}</Ltr> {t_.perZone}) · {he.contacts} <Ltr>{report.counts.contacts}</Ltr> · {he.station} <Ltr>{report.callsign ?? '—'}</Ltr> · {t_.fingerprint} <Ltr>{report.digest.slice(0, 16)}</Ltr></p>
          {report.notes.length > 0 && <details open><summary className="text-sm">{t_.notes} (<Ltr>{report.notes.length}</Ltr>)</summary><Notes notes={report.notes} msg={msg} /></details>}
          {report.issues.length > 0 && <details><summary className="text-sm">{he.issues} (<Ltr>{report.issues.length}</Ltr>)</summary><ul className="text-sm">{report.issues.slice(0, 40).map((i, n) => <li key={n} className={i.level === 'error' ? 'text-bad' : 'text-warn'}>{msg[i.code] ?? i.code} <bdi>{String(i.params.name ?? '')}</bdi></li>)}</ul></details>}
          <p className="text-xs text-muted">{t_.private}</p>
          <div className="flex flex-wrap items-end gap-2">
            <button className="btn" disabled={!client.canEdit} onClick={() => void exp()}>{t_.export}</button>
            <button className="btn" data-action="codeplug-preview" disabled={!client.canEdit} onClick={async () => setPreview(await call<Preview>(`${base}/load`, { version: draft.version, snapshot: picked }))}>{t_.toEditor}</button>
            {options.length > 1 && <>
              <div className="w-64"><span className="label">{t_.compareWith}</span><Select value={older} onChange={(v) => { setOlder(v); setCompared(null); if (v) client.get<Compared>(`${base}/compare?old=${v}&new=${picked}`).then(setCompared).catch(fail); }} options={[['', he.none], ...options.filter(([id]) => id !== picked)]} /></div>
            </>}
          </div>
          {compared && (
            <div className="border-t border-line pt-2 text-sm">
              {compared.bytes_identical ? <p className="text-ok">{t_.identical}</p> : compared.empty ? <p className="text-warn">{t_.otherBytes}</p> : null}
              {compared.settings.map((s) => <p key={s.field}>{he.settings}: <Ltr>{s.field} {show(s.old)} → {show(s.new)}</Ltr></p>)}
              {Object.entries(compared.kinds).flatMap(([k, v]) => [
                ...v.added.map((c) => <p key={`${k}+${c.id}`} className="text-ok">{he.added}: {kinds[k]} <Ltr>#{c.id}</Ltr> <bdi>{c.name}</bdi></p>),
                ...v.removed.map((c) => <p key={`${k}-${c.id}`} className="text-bad">{he.removed}: {kinds[k]} <Ltr>#{c.id}</Ltr> <bdi>{c.name}</bdi></p>),
                ...v.changed.map((c) => <p key={`${k}~${c.id}`}>{he.changed}: {kinds[k]} <Ltr>#{c.id}</Ltr> <bdi>{c.name}</bdi> {c.fields?.map((f) => <span key={f.field} className="me-3 inline-block text-muted"><Ltr>{f.field === 'other_bytes' ? t_.otherField : `${f.field}: ${show(f.old)} → ${show(f.new)}`}</Ltr></span>)}</p>),
              ])}
            </div>
          )}
          {preview && (
            <div className="space-y-2 border-t border-line pt-2">
              <p className="text-sm text-info">{he.preview}</p>
              <DiffView diff={preview.diff} />
              <button className="btn btn-primary" data-action="codeplug-apply" onClick={async () => { if (await call(`${base}/load`, { version: draft.version, snapshot: picked, apply: true })) setPreview(null); }}>{t_.apply}</button>
            </div>
          )}
        </div>
      )}
    </Card>
  );
}
