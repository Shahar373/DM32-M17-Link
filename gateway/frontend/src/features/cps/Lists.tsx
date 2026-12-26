// SPDX-License-Identifier: MIT
// Zones, scan lists, contacts, talkgroups and communication profiles.
import { useState } from 'react';
import { he } from './he';
import type { Draft, Group, Named } from './client';
import type { Run } from './Channels';
import { Card, Field, Ltr, Select } from './parts';

export function Groups({ draft, kind, canEdit, run }: { draft: Draft; kind: 'zone' | 'scan_list'; canEdit: boolean; run: Run }) {
  const rows: Group[] = kind === 'zone' ? draft.codeplug.zones : draft.codeplug.scan_lists;
  const [sel, setSel] = useState('');
  const [name, setName] = useState('');
  const [q, setQ] = useState('');
  const cur = rows.find((r) => r.name === sel);
  const put = (row: Record<string, unknown>, old?: string) => run(`put_${kind}`, { [kind]: row, ...(old ? { old_name: old } : {}) });
  const toggle = (n: string) => put({ name: cur!.name, channels: cur!.channels.includes(n) ? cur!.channels.filter((x) => x !== n) : [...cur!.channels, n] }, cur!.name);
  const list = draft.codeplug.channels.filter((c) => c.name.toLowerCase().includes(q.toLowerCase())).slice(0, 200);
  return (
    <div className="grid gap-3 md:grid-cols-[minmax(220px,300px)_minmax(0,1fr)]">
      <Card title={kind === 'zone' ? he.zones : he.scanLists}>
        <ul className="space-y-1">{rows.map((r) => (
          <li key={r.name} className="flex gap-1"><button className={`btn flex-1 justify-between ${sel === r.name ? 'btn-primary' : ''}`} onClick={() => setSel(r.name)}><bdi>{r.name}</bdi><Ltr>{r.channels.length}</Ltr></button>
            <button className="btn btn-danger btn-sm" disabled={!canEdit} onClick={() => window.confirm(he.confirmDelete) && void run(`delete_${kind}`, { name: r.name })}>{he.remove}</button></li>))}</ul>
        <form className="mt-2 flex gap-1" onSubmit={async (e) => { e.preventDefault(); if (await put({ name: name.trim() })) { setSel(name.trim()); setName(''); } }}>
          <input className="input bidi" value={name} maxLength={16} placeholder={he.name} onChange={(e) => setName(e.target.value)} />
          <button className="btn" disabled={!canEdit || !name.trim()}>{he.add}</button></form>
      </Card>
      {cur && (
        <Card title={`${he.members}: \u2068${cur.name}\u2069`} actions={<input className="input !w-40" placeholder={he.search} value={q} onChange={(e) => setQ(e.target.value)} />}>
          {kind === 'scan_list' && <div className="mb-2 max-w-xs"><Field label={he.priority}><Select value={cur.priority ?? ''} disabled={!canEdit} onChange={(v) => void put({ name: cur.name, priority: v || null }, cur.name)} options={[['', he.none], ...cur.channels]} /></Field></div>}
          <ul className="grid gap-1 sm:grid-cols-2 xl:grid-cols-3">{list.map((c) => (
            <li key={c.name}><label className="flex items-center gap-2"><input type="checkbox" disabled={!canEdit} checked={cur.channels.includes(c.name)} onChange={() => void toggle(c.name)} /><bdi>{c.name}</bdi></label></li>))}</ul>
        </Card>
      )}
    </div>
  );
}

type Col = { key: string; label: string; options?: string[]; number?: boolean };
function Table({ title, rows, cols, canEdit, onPut, onDelete }: { title: string; rows: Named[]; cols: Col[]; canEdit: boolean; onPut: (row: Record<string, unknown>, old?: string) => Promise<boolean>; onDelete: (name: string) => void }) {
  const empty = () => Object.fromEntries(cols.map((c) => [c.key, c.options?.[0] ?? '']));
  const [form, setForm] = useState<Record<string, string>>(empty);
  const [old, setOld] = useState<string>();
  const value = () => Object.fromEntries(cols.map((c) => [c.key, form[c.key] === '' ? null : c.number || c.key === 'can' ? Number(form[c.key]) : form[c.key]]));
  return (
    <Card title={title}>
      <ul className="divide-y divide-line/60">{rows.map((r) => (
        <li key={r.name} className="flex flex-wrap items-center gap-3 py-1 text-sm">
          {cols.map((c) => <span key={c.key} className={c.key === 'name' ? 'min-w-32 font-medium' : 'text-muted'}><bdi>{String(r[c.key] ?? '—')}</bdi></span>)}
          <span className="flex-1" />
          <button className="btn btn-sm" disabled={!canEdit} onClick={() => { setOld(r.name); setForm(Object.fromEntries(cols.map((c) => [c.key, String(r[c.key] ?? '')]))); }}>{he.edit}</button>
          <button className="btn btn-sm btn-danger" disabled={!canEdit} onClick={() => onDelete(r.name)}>{he.remove}</button>
        </li>))}</ul>
      <form className="mt-2 flex flex-wrap items-end gap-2" onSubmit={async (e) => { e.preventDefault(); if (await onPut(value(), old)) { setForm(empty()); setOld(undefined); } }}>
        {cols.map((c) => <div key={c.key} className="w-36"><Field label={c.label}>
          {c.options ? <Select value={form[c.key]} onChange={(v) => setForm({ ...form, [c.key]: v })} options={c.options.map((o) => [o, o || he.none] as [string, string])} />
            : <input className="input" dir="auto" type={c.number ? 'number' : 'text'} value={form[c.key]} onChange={(e) => setForm({ ...form, [c.key]: e.target.value })} />}
        </Field></div>)}
        <button className="btn btn-primary" disabled={!canEdit || !form.name}>{old ? he.apply : he.add}</button>
        {old && <button type="button" className="btn" onClick={() => { setOld(undefined); setForm(empty()); }}>{he.cancel}</button>}
      </form>
    </Card>
  );
}

export function Contacts({ draft, canEdit, run }: { draft: Draft; canEdit: boolean; run: Run }) {
  const del = (kind: string, name: string) => {
    const used = draft.codeplug.channels.some((c) => c.contact === name);
    if (window.confirm(used ? he.confirmRemoveRefs : he.confirmDelete)) void run('delete_contact', { kind, name, remove_refs: used });
  };
  const put = (kind: string) => (item: Record<string, unknown>, old?: string) => run('put_contact', { kind, item, ...(old ? { old_name: old } : {}) });
  return (
    <div className="space-y-3">
      <Table title={he.contacts} rows={draft.codeplug.contacts} canEdit={canEdit} onPut={put('contacts')} onDelete={(n) => del('contacts', n)}
        cols={[{ key: 'name', label: he.name }, { key: 'kind', label: he.kind, options: ['M17', 'DMR'] }, { key: 'address', label: he.address }]} />
      <Table title={he.talkgroups} rows={draft.codeplug.talkgroups} canEdit={canEdit} onPut={put('talkgroups')} onDelete={(n) => del('talkgroups', n)}
        cols={[{ key: 'name', label: he.name }, { key: 'id', label: he.id, number: true }, { key: 'timeslot', label: he.timeslot, options: ['', '1', '2'], number: true }]} />
    </div>
  );
}

export function Profiles({ draft, canEdit, run, picked }: { draft: Draft; canEdit: boolean; run: Run; picked: Set<string> }) {
  const [apply, setApply] = useState('');
  return (
    <div className="space-y-3">
      <Table title={he.profiles} rows={draft.ext.profiles} canEdit={canEdit}
        onPut={(profile, old) => run('put_profile', { profile, ...(old ? { old_name: old } : {}) })}
        onDelete={(name) => window.confirm(he.confirmRemoveRefs) && void run('delete_profile', { name, remove_refs: true })}
        cols={[{ key: 'name', label: he.name }, { key: 'link_mode', label: he.linkMode, options: ['', 'm17_3200', 'm17_1600', 'hd_live', 'hd_data', 'fm', 'dmr'] },
          { key: 'power', label: he.power, options: ['', 'Low', 'Mid', 'High'] }, { key: 'can', label: he.can }, { key: 'destination', label: he.destination }]} />
      <div className="flex flex-wrap items-center gap-2">
        <div className="w-48"><Select value={apply} onChange={setApply} options={[['', he.none], ...draft.ext.profiles.map((p) => p.name)]} /></div>
        <button className="btn" disabled={!canEdit || !apply || picked.size === 0} onClick={() => void run('apply_profile', { names: [...picked], profile: apply })}>{he.apply} · {he.selected}: <Ltr>{picked.size}</Ltr></button>
      </div>
    </div>
  );
}
