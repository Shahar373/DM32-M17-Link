// SPDX-License-Identifier: MIT
// The CPS workspace: the same screens in the gateway web app and in Studio. The API holds every rule.
import { useCallback, useEffect, useRef, useState } from 'react';
import { he } from './he';
import { CpsError, type CpsClient, type Draft, type Issue, type Target } from './client';
import { Channels } from './Channels';
import { Contacts, Groups, Profiles } from './Lists';
import { Backups, Compare, Device, Transfer, type Msg } from './Tools';
import { StoredConfig } from './StoredConfig';
import { Card, Field, Ltr } from './parts';

export const TABS = { channels: he.channels, zones: he.zones, contacts: he.contacts, scan: he.scanLists, profiles: he.profiles, compare: he.compare, transfer: he.transfer, backups: he.backups, device: he.device };
export type Tab = keyof typeof TABS;
const BASIC: Tab[] = ['channels', 'zones', 'transfer', 'backups', 'device'];

export function Issues({ issues, msg }: { issues: Issue[]; msg: Msg }) {
  const errors = issues.filter((i) => i.level === 'error').length;
  if (!issues.length) return <p className="text-xs text-ok">{he.noIssues}</p>;
  return (
    <details className="card px-3 py-2 text-sm" open={errors > 0}>
      <summary className="cursor-pointer">{he.issues}: <span className={errors ? 'text-bad' : ''}>{he.errorsN} <Ltr>{errors}</Ltr></span> · <span className="text-warn">{he.warningsN} <Ltr>{issues.length - errors}</Ltr></span></summary>
      <ul className="mt-1 max-h-48 overflow-auto">{issues.slice(0, 100).map((i, n) => (
        <li key={n} className={i.level === 'error' ? 'text-bad' : 'text-warn'}>{i.params.name ? <><bdi className="font-medium">{String(i.params.name)}</bdi>: </> : null}{msg[i.code] ?? `${i.code}`}</li>))}</ul>
    </details>
  );
}

export function Cps({ client, advanced = true, initialTab = 'channels', onChange }: { client: CpsClient; advanced?: boolean; initialTab?: Tab; onChange?: () => void }) {
  const [t, setT] = useState('a');
  const [tab, setTab] = useState<Tab>(initialTab);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [targets, setTargets] = useState<Target[]>([]);
  const [msg, setMsg] = useState<Msg>({});
  const [error, setError] = useState('');
  const [damaged, setDamaged] = useState(false);
  const [busy, setBusy] = useState(0);      // changes sent and not yet shown: nothing else may be sent meanwhile
  const [picked, setPicked] = useState<Record<string, Set<string>>>({ a: new Set(), b: new Set() });
  const catalog = useRef<Msg>({});

  const fail = useCallback((e: unknown) => {
    const code = e instanceof CpsError ? e.code : 'network';
    setError(catalog.current[code] ?? (code === 'network' ? he.netError : code));
  }, []);
  const load = useCallback(async (target: string) => {
    try {
      const [d, all] = await Promise.all([client.get<Draft>(`/cps/targets/${target}/draft`), client.get<Target[]>('/cps/targets')]);
      setDraft(d); setTargets(all);
      setDamaged(false);
    } catch (e) { if (e instanceof CpsError && e.code === 'revision_corrupt') setDamaged(true); fail(e); }
  }, [client, fail]);
  useEffect(() => { client.get<{ he: Msg }>('/cps/catalog').then((c) => { catalog.current = c.he; setMsg(c.he); }).catch(fail); }, [client, fail]);
  useEffect(() => { setDraft(null); setError(''); setDamaged(false); void load(t); }, [t, load]);

  /** POST, then reload: the answer on success, null after showing the reason. */
  const call = useCallback(async <T,>(path: string, body: Record<string, unknown> = {}): Promise<T | null> => {
    setError('');
    setBusy((n) => n + 1);
    try { return await client.post<T>(path, body); } catch (e) { fail(e); return null; } finally { await load(t); setBusy((n) => n - 1); onChange?.(); }
  }, [client, fail, load, t, onChange]);
  const run = useCallback(async (op: string, args: Record<string, unknown>) => (await call(`/cps/targets/${t}/ops`, { version: draft?.version, op, args })) !== null, [call, t, draft?.version]);
  const step = (what: string, extra: Record<string, unknown> = {}) => void call(`/cps/targets/${t}/${what}`, { version: draft?.version, ...extra });

  const canEdit = client.canEdit;
  const target = targets.find((x) => x.id === t);
  const tabs = (Object.keys(TABS) as Tab[]).filter((k) => advanced || BASIC.includes(k));
  const shown = tabs.includes(tab) ? tab : 'channels';
  return (
    <fieldset className="m-0 min-w-0 space-y-3 border-0 p-0" disabled={busy > 0} data-cps data-busy={busy > 0} data-version={draft?.version ?? ''} data-dirty={draft?.dirty ?? ''}>
      <div className="flex flex-wrap items-center gap-2">
        {(['a', 'b'] as const).map((x) => <button key={x} data-radio={x} className={`btn ${t === x ? 'btn-primary' : ''}`} onClick={() => setT(x)}>{x === 'a' ? he.radioA : he.radioB} <Ltr>{targets.find((r) => r.id === x)?.callsign}</Ltr></button>)}
        {draft && <span className={`text-xs ${draft.dirty ? 'text-warn' : 'text-ok'}`}>{draft.dirty ? he.unsaved : he.saved}</span>}
        <span className="flex-1" />
        <button className="btn" disabled={!canEdit || !draft?.can_undo} onClick={() => step('undo')}>{he.undo}</button>
        <button className="btn" disabled={!canEdit || !draft?.can_redo} onClick={() => step('redo')}>{he.redo}</button>
        <button className="btn" disabled={!canEdit || !draft?.dirty || !draft.head_revision_id} onClick={() => step('discard')}>{he.discard}</button>
        <button className="btn btn-primary" disabled={!canEdit || !draft?.dirty} onClick={() => step('save')}>{he.save}</button>
      </div>
      {!canEdit && <p className="text-xs text-warn">{he.readOnly}</p>}
      {error && <p role="alert" className="rounded-md border border-bad/60 bg-bad/10 px-3 py-2 text-sm text-bad">{error}</p>}
      {damaged && <button className="btn" data-action="discard-damaged" disabled={!canEdit} onClick={() => void call(`/cps/targets/${t}/discard`, { version: 0 })}>{he.discardDamaged}</button>}
      <nav className="flex gap-1 overflow-x-auto border-b border-line pb-1">{tabs.map((k) => <button key={k} data-tab={k} className={`btn btn-ghost whitespace-nowrap ${shown === k ? '!border-accent !text-accent' : ''}`} onClick={() => setTab(k)}>{TABS[k]}</button>)}</nav>
      {damaged ? null : !draft ? <p className="text-sm text-muted">{he.loading}</p> : <>
        {shown === 'channels' && <>
          <Station key={`${t}:${draft.codeplug.callsign}:${draft.codeplug.dmr_id}`} draft={draft} canEdit={canEdit} run={run} />
          <Channels draft={draft} canEdit={canEdit} run={run} picked={picked[t]} setPicked={(s) => setPicked({ ...picked, [t]: s })} /></>}
        {shown === 'zones' && <Groups key={`z${t}`} draft={draft} kind="zone" canEdit={canEdit} run={run} />}
        {shown === 'scan' && <Groups key={`s${t}`} draft={draft} kind="scan_list" canEdit={canEdit} run={run} />}
        {shown === 'contacts' && <Contacts key={t} draft={draft} canEdit={canEdit} run={run} />}
        {shown === 'profiles' && <Profiles key={t} draft={draft} canEdit={canEdit} run={run} picked={picked[t]} />}
        {shown === 'compare' && <Compare client={client} draft={draft} fail={fail} />}
        {shown === 'transfer' && <Transfer client={client} draft={draft} call={call} msg={msg} fail={fail} sourceSelection={[...picked[t === 'a' ? 'b' : 'a']]} />}
        {shown === 'backups' && <Backups client={client} draft={draft} call={call} fail={fail} />}
        {shown === 'device' && target && <div className="space-y-3"><StoredConfig client={client} draft={draft} call={call} msg={msg} fail={fail} /><Device draft={draft} target={target} call={call} msg={msg} canEdit={canEdit} /></div>}
        <Issues issues={draft.issues} msg={msg} />
        <p className="text-xs text-faint">{he.limitsNote}</p>
      </>}
    </fieldset>
  );
}

function Station({ draft, canEdit, run }: { draft: Draft; canEdit: boolean; run: (op: string, a: Record<string, unknown>) => Promise<boolean> }) {
  const [call, setCall] = useState(draft.codeplug.callsign);
  const [id, setId] = useState(String(draft.codeplug.dmr_id ?? ''));
  const changed = call !== draft.codeplug.callsign || id !== String(draft.codeplug.dmr_id ?? '');
  return (
    <Card title={he.settings}>
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); void run('set_station', { callsign: call, dmr_id: id ? Number(id) : null }); }}>
        <div className="w-36"><Field label={he.station}><input className="input num" dir="ltr" maxLength={9} value={call} onChange={(e) => setCall(e.target.value.toUpperCase())} /></Field></div>
        <div className="w-36"><Field label={he.dmrId}><input className="input num" dir="ltr" inputMode="numeric" value={id} onChange={(e) => setId(e.target.value.replace(/\D/g, ''))} /></Field></div>
        <button className="btn" disabled={!canEdit || !changed}>{he.apply}</button>
      </form>
    </Card>
  );
}
