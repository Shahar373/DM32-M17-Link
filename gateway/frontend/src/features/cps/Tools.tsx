// SPDX-License-Identifier: MIT
// Compare, import and export, A/B copy, backups, and the radio itself.
import { useCallback, useEffect, useState } from 'react';
import { he } from './he';
import type { CpsClient, Diff, Draft, Issue, Target } from './client';
import { Card, DiffView, Ltr, Select } from './parts';

export type Call = <T>(path: string, body?: Record<string, unknown>) => Promise<T | null>;
export type Msg = Record<string, string>;
type Preview = { applied: boolean; diff: Diff; issues: Issue[]; row_errors?: string[]; warnings?: { code: string; params: Record<string, string> }[] };

function download(name: string, text: string, type: string) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.download = name;
  document.body.append(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(a.href);
}

export function Compare({ client, draft, fail }: { client: CpsClient; draft: Draft; fail: (e: unknown) => void }) {
  const [against, setAgainst] = useState('head');
  const [diff, setDiff] = useState<Diff | null>(null);
  const t = draft.target, other = t === 'a' ? 'b' : 'a';
  useEffect(() => {
    setDiff(null);
    client.get<Diff>(`/cps/targets/${t}/diff?against=${encodeURIComponent(against)}`).then(setDiff).catch(fail);
  }, [client, t, against, draft.version, fail]);
  return (
    <Card title={he.against} actions={<div className="w-52"><Select value={against} onChange={setAgainst} options={[['head', he.head], [`radio:${other}`, he.otherRadio], ['device', he.onDevice]]} /></div>}>
      {diff ? <DiffView diff={diff} /> : <p className="text-sm text-muted">{he.loading}</p>}
    </Card>
  );
}

function Warnings({ p, msg }: { p: Preview; msg: Msg }) {
  return <>
    {p.warnings?.map((w, i) => <p key={i} className="text-sm text-warn">{msg[w.code] ?? w.code} <bdi>{w.params.channel ?? w.params.name}</bdi></p>)}
    {p.issues.filter((i) => i.level === 'error').slice(0, 10).map((i, n) => <p key={n} className="text-sm text-bad">{msg[i.code] ?? i.code} <bdi>{String(i.params.name ?? '')}</bdi></p>)}
  </>;
}

export function Transfer({ client, draft, call, msg, fail, sourceSelection }: { client: CpsClient; draft: Draft; call: Call; msg: Msg; fail: (e: unknown) => void; sourceSelection: string[] }) {
  const [file, setFile] = useState<{ format: string; text: string } | null>(null);
  const [imp, setImp] = useState<Preview | null>(null);
  const [copy, setCopy] = useState<Preview | null>(null);
  const [contacts, setContacts] = useState(false);
  const [only, setOnly] = useState(false);
  const [skip, setSkip] = useState(false);
  const t = draft.target, other = t === 'a' ? 'b' : 'a';
  useEffect(() => { setImp(null); setCopy(null); setFile(null); }, [t]);
  const exp = (format: string, name: string) => client.text(`/cps/targets/${t}/export?format=${format}`).then((x) => download(name, x, format === 'csv' ? 'text/csv;charset=utf-8' : 'application/json')).catch(fail);
  const choose = async (f: File | undefined) => {
    if (!f) return;
    const next = { format: f.name.toLowerCase().endsWith('.csv') ? 'csv' : 'json', text: new TextDecoder('utf-8').decode(await f.arrayBuffer()) };
    setFile(next); setSkip(false);
    setImp(await call<Preview>(`/cps/targets/${t}/import`, { version: draft.version, ...next }));
  };
  const copyBody = { version: draft.version, source: other, include_contacts: contacts, names: only ? sourceSelection : null };
  return (
    <div className="grid gap-3 lg:grid-cols-2">
      <Card title={he.transfer}>
        <div className="flex flex-wrap gap-2">
          <button className="btn" onClick={() => void exp('csv', `m17link-radio-${t}-channels.csv`)}>{he.exportCsv}</button>
          <button className="btn" onClick={() => void exp('json', `m17link-radio-${t}.json`)}>{he.exportJson}</button>
          <button className="btn" onClick={() => void exp('backup', `m17link-radio-${t}.m17bak.json`)}>{he.exportBackup}</button>
        </div>
        {/* the browser's own picker button is not in Hebrew: it is hidden behind this one */}
        <label className={`btn mt-3 cursor-pointer [fieldset:disabled_&]:pointer-events-none [fieldset:disabled_&]:opacity-45 ${client.canEdit ? '' : 'pointer-events-none opacity-45'}`}>{he.importFile}
          <input type="file" accept=".csv,.json" className="sr-only" disabled={!client.canEdit} onChange={(e) => { void choose(e.target.files?.[0]); e.target.value = ''; }} /></label>
        {imp && file && (
          <div className="mt-3 space-y-2 border-t border-line pt-2">
            <p className="text-sm text-info">{he.preview}</p>
            <DiffView diff={imp.diff} />
            <Warnings p={imp} msg={msg} />
            {!!imp.row_errors?.length && <div className="text-sm text-bad">{he.rowErrors}:<ul dir="ltr" className="text-xs">{imp.row_errors.slice(0, 10).map((e) => <li key={e}>{e}</li>)}</ul>
              <label className="flex gap-2"><input type="checkbox" checked={skip} onChange={(e) => setSkip(e.target.checked)} />{he.skipRows}</label></div>}
            <button className="btn btn-primary" disabled={!!imp.row_errors?.length && !skip} onClick={async () => { if (await call(`/cps/targets/${t}/import`, { version: draft.version, ...file, apply: true, accept_errors: skip })) { setImp(null); setFile(null); } }}>{he.applyImport}</button>
          </div>
        )}
      </Card>
      <Card title={he.copyTitle}>
        <p className="mb-2 text-xs text-muted">{he.copyHint}</p>
        <label className="flex gap-2 text-sm"><input type="checkbox" checked={contacts} onChange={(e) => { setContacts(e.target.checked); setCopy(null); }} />{he.copyContacts}</label>
        <label className="flex gap-2 text-sm"><input type="checkbox" checked={only} disabled={!sourceSelection.length} onChange={(e) => { setOnly(e.target.checked); setCopy(null); }} />{he.copySelected} (<Ltr>{sourceSelection.length}</Ltr>)</label>
        <button className="btn mt-2" disabled={!client.canEdit} onClick={async () => setCopy(await call<Preview>(`/cps/targets/${t}/copy`, copyBody))}>{he.copyPreview}</button>
        {copy && (
          <div className="mt-3 space-y-2 border-t border-line pt-2">
            <DiffView diff={copy.diff} />
            <Warnings p={copy} msg={msg} />
            <button className="btn btn-primary" disabled={copy.diff.empty} onClick={async () => { if (await call(`/cps/targets/${t}/copy`, { ...copyBody, apply: true })) setCopy(null); }}>{he.apply}</button>
          </div>
        )}
      </Card>
    </div>
  );
}

type Backup = { id: string; ok: boolean; created?: string; note?: string; channels?: number };
type Rev = { revision_id: string; created: string; origin: string; note: string };

export function Backups({ client, draft, call, fail }: { client: CpsClient; draft: Draft; call: Call; fail: (e: unknown) => void }) {
  const [rows, setRows] = useState<Backup[]>([]);
  const [revs, setRevs] = useState<Rev[]>([]);
  const t = draft.target;
  const load = useCallback(() => {
    client.get<Backup[]>(`/cps/targets/${t}/backups`).then(setRows).catch(fail);
    client.get<Rev[]>(`/cps/targets/${t}/history`).then(setRevs).catch(fail);
  }, [client, t, fail]);
  useEffect(load, [load, draft.version]);
  const restore = (source: string) => void call(`/cps/targets/${t}/restore`, { version: draft.version, source });
  return (
    <div className="grid gap-3 lg:grid-cols-2">
      <Card title={he.backups} actions={<button className="btn btn-sm" disabled={!client.canEdit} onClick={async () => { await call(`/cps/targets/${t}/backups`, {}); load(); }}>{he.newBackup}</button>}>
        <ul className="divide-y divide-line/60 text-sm">{rows.map((b) => (
          <li key={b.id} className="flex items-center gap-2 py-1">{b.ok ? <><Ltr>{b.created}</Ltr><span className="text-muted">{he.channels}: <Ltr>{b.channels}</Ltr></span><span className="flex-1" />
            <button className="btn btn-sm" disabled={!client.canEdit} onClick={() => restore(`backup:${b.id}`)}>{he.restore}</button></> : <span className="text-bad">{he.damaged}: <Ltr>{b.id}</Ltr></span>}</li>))}</ul>
      </Card>
      <Card title={he.history}>
        <ul className="divide-y divide-line/60 text-sm">{revs.map((r) => (
          <li key={r.revision_id} className="flex items-center gap-2 py-1"><Ltr>{r.created}</Ltr><span>{he.origins[r.origin] ?? r.origin}</span><bdi className="text-muted">{r.note}</bdi><span className="flex-1" />
            <button className="btn btn-sm" disabled={!client.canEdit} onClick={() => restore(`revision:${r.revision_id}`)}>{he.restore}</button></li>))}</ul>
      </Card>
    </div>
  );
}

type Plan = { device_id: string; device_digest: string; token: string | null; simulated: boolean; diff: Diff; issues: Issue[]; local_only: Record<string, number> };

export function Device({ draft, target, call, msg, canEdit }: { draft: Draft; target: Target; call: Call; msg: Msg; canEdit: boolean }) {
  const [plan, setPlan] = useState<Plan | null>(null);
  const [result, setResult] = useState<{ outcome: string; code: string | null } | null>(null);
  const d = target.device, t = draft.target;
  useEffect(() => { setPlan(null); }, [draft.version, t]);
  useEffect(() => { setResult(null); }, [t]);
  const outcome: Record<string, string> = { done: he.outcomeDone, failed: he.outcomeFailed, unknown: he.outcomeUnknown, not_started: he.outcomeNot };
  return (
    <div className="space-y-3">
      <Card title={`${he.device}: ${target.label}`}>
        <dl className="kv">
          <dt className="label">{he.station}</dt><dd><Ltr>{target.callsign}</Ltr></dd>
          <dt className="label">{he.binding}</dt><dd>{d.binding === 'verified' ? he.verified : d.binding === 'assumed' ? he.assumed : he.unknown}{d.simulated && <span className="ms-2 text-sim">{he.simulated}</span>}</dd>
          <dt className="label">Flash JEDEC</dt><dd><Ltr>{target.known.data_flash_jedec}</Ltr></dd>
          {d.capabilities && <><dt className="label">{he.capabilities}</dt><dd><Ltr>{d.capabilities.join(' ')}</Ltr></dd></>}
        </dl>
        <div className="mt-3 flex flex-wrap gap-2">
          <button className="btn" disabled={!canEdit || !d.can_read} onClick={() => void call(`/cps/targets/${t}/read`, { version: draft.version })}>{he.read}</button>
          <button className="btn btn-warn" disabled={!canEdit || !d.can_write} onClick={async () => { setResult(null); setPlan(await call<Plan>(`/cps/targets/${t}/write-preview`, {})); }}>{he.writePreview}</button>
        </div>
        {[...new Set([!d.can_read && d.read_reason, !d.can_write && d.write_reason])].filter(Boolean).map((r) => <p key={String(r)} className="mt-2 text-sm text-warn">{msg[String(r)] ?? String(r)}</p>)}
        {!d.can_write && <p className="mt-1 text-xs text-muted">{he.noRadioHw}</p>}
        <ol className="mt-3 flex flex-wrap gap-2 text-xs" aria-label={he.stagesTitle}>
          {d.stages.map((s, i) => <li key={s.stage} title={s.reason ? msg[s.reason] ?? s.reason : ''}
            className={`rounded border px-2 py-1 ${s.available ? 'border-ok/50 text-ok' : 'border-line text-faint'}`}>
            <Ltr>{i + 1}</Ltr>. {he.stageNames[s.stage] ?? s.stage}: {s.available ? he.available : he.unavailable}</li>)}
        </ol>
        {result && <p role="status" className={`mt-2 text-sm font-semibold ${result.outcome === 'done' ? 'text-ok' : 'text-bad'}`}>{outcome[result.outcome]}{result.code && <> — {msg[result.code] ?? result.code}</>}</p>}
      </Card>
      {plan && (
        <Card title={he.writePreview}>
          <p className="text-xs text-muted">{he.deviceId}: <Ltr>{plan.device_id}</Ltr> · {he.digest}: <Ltr>{plan.device_digest.slice(0, 16)}</Ltr></p>
          <div className="my-2"><DiffView diff={plan.diff} /></div>
          <p className="text-sm text-muted">{he.staysLocal}: {he.alias} <Ltr>{plan.local_only.alias}</Ltr> · {he.note} <Ltr>{plan.local_only.note}</Ltr> · {he.powerLevel} <Ltr>{plan.local_only.power_level}</Ltr> · {he.linkMode} <Ltr>{plan.local_only.link_mode}</Ltr> · {he.profiles} <Ltr>{plan.local_only.profiles}</Ltr></p>
          {plan.issues.map((i, n) => <p key={n} className="text-sm text-bad">{msg[i.code] ?? i.code} <bdi>{String(i.params.name ?? '')}</bdi></p>)}
          <button className="btn btn-danger" disabled={!plan.token} onClick={async () => {
            if (!window.confirm(`${he.writeAsk}\n\u2066${plan.device_id}\u2069`)) return;
            const r = await call<{ outcome: string; code: string | null }>(`/cps/targets/${t}/write`, { version: draft.version, device_id: plan.device_id, device_digest: plan.device_digest, token: plan.token });
            setPlan(null); setResult(r);
          }}>{he.writeConfirm}</button>
        </Card>
      )}
    </div>
  );
}
