// SPDX-License-Identifier: MIT
import { useEffect, useMemo, useState } from 'react';
import { he } from './he';
import { toHz, toMHz, type Channel, type Draft, type Ext } from './client';
import { Card, Field, Ltr, Select } from './parts';

const MODES = ['FM', 'DMR', 'M17', 'AM-RX', 'WFM-RX'];
const LINK: [string, string][] = [['', he.none], ['m17_3200', 'M17 3200'], ['m17_1600', 'M17 1600'], ['hd_live', 'HD LIVE'], ['hd_data', 'HD DATA'], ['fm', 'FM'], ['dmr', 'DMR'], ['text_only', 'טקסט בלבד'], ['location_only', 'מיקום בלבד']];
const PAGE = 100;
export type Run = (op: string, args: Record<string, unknown>) => Promise<boolean>;

function blank(names: Set<string>): Channel {
  let n = 1;
  while (names.has(`ערוץ ${n}`)) n++;
  return { name: `ערוץ ${n}`, rx_hz: 433_475_000, tx_hz: 433_475_000, mode: 'M17', power: 'Low', bandwidth_khz: 12.5, ctcss_tx: null, ctcss_rx: null, color_code: null, timeslot: null, contact: '@ALL', can: 0 };
}

export function Editor({ draft, channel, isNew, canEdit, run, onClose }: { draft: Draft; channel: Channel; isNew: boolean; canEdit: boolean; run: Run; onClose: () => void }) {
  const ext0: Ext = isNew ? {} : draft.ext.channels[channel.name] ?? {};
  const [c, setC] = useState<Channel>(channel);
  const [ext, setExt] = useState<Ext>(ext0);
  const [rx, setRx] = useState(toMHz(channel.rx_hz));
  const [tx, setTx] = useState(toMHz(channel.tx_hz));
  const set = <K extends keyof Channel>(k: K, v: Channel[K]) => setC((o) => ({ ...o, [k]: v }));
  const num = (v: string) => (v.trim() === '' || Number.isNaN(Number(v)) ? null : Number(v));
  const rxHz = toHz(rx), txHz = tx.trim() === '' ? null : toHz(tx);
  const bad = rxHz === null || (tx.trim() !== '' && txHz === null);
  const submit = async () => {
    const next = { ...c, rx_hz: rxHz!, tx_hz: txHz };
    const e = { link_mode: ext.link_mode ?? '', profile: ext.profile ?? '', note: ext.note ?? '', alias: ext.alias ?? '', power_level: ext.power_level ?? '' };
    if (await run(isNew ? 'add_channel' : 'update_channel', isNew ? { channel: next, ext: e } : { name: channel.name, changes: next, ext: e })) onClose();
  };
  const lim = draft.limits as { name_bytes_max?: number | null; utf8_names?: boolean; power_vhf?: string[]; power_uhf?: string[] };
  const levels = ((txHz ?? rxHz ?? 0) >= 300_000_000 ? lim.power_uhf : lim.power_vhf) ?? [];
  const nameBytes = new TextEncoder().encode(c.name).length;
  const nameMax = lim.name_bytes_max ?? null;
  // the server's rule (limits.storable_name), repeated only to answer while typing; the server decides
  const storable = lim.utf8_names || /^[\x20-\x7E]*$/.test(c.name);
  const destinations = ['@ALL', ...[...draft.codeplug.contacts, ...draft.codeplug.talkgroups].map((x) => x.name)];
  return (
    <Card title={isNew ? he.add : he.edit} actions={<button className="btn btn-sm btn-ghost" onClick={onClose}>{he.close}</button>}>
      <form className="grid grid-cols-2 gap-2" onSubmit={(e) => { e.preventDefault(); void submit(); }}>
        <Field label={he.name}><input className="input bidi" value={c.name} maxLength={16} onChange={(e) => set('name', e.target.value)} /></Field>
        <Field label={he.alias}><input className="input bidi" maxLength={40} value={ext.alias ?? ''} onChange={(e) => setExt({ ...ext, alias: e.target.value })} /></Field>
        <Field label={he.mode}><Select value={c.mode} onChange={(v) => set('mode', v)} options={MODES} /></Field>
        <Field label={he.rx}><input className="input num" dir="ltr" inputMode="decimal" value={rx} onChange={(e) => setRx(e.target.value)} aria-invalid={rxHz === null} /></Field>
        <Field label={he.tx}><input className="input num" dir="ltr" inputMode="decimal" value={tx} placeholder={he.rxOnly} onChange={(e) => setTx(e.target.value)} /></Field>
        <Field label={he.powerLegacy}><Select value={c.power} onChange={(v) => set('power', v)} options={['Low', 'Mid', 'High']} /></Field>
        <Field label={he.powerLevel}><Select value={ext.power_level ?? ''} onChange={(v) => setExt({ ...ext, power_level: v })}
          options={[['', he.notSet], ...levels.map((w, i): [string, string] => [String(i + 1), `${he.level} ${i + 1}: ${w}`]),
            ...(ext.power_level && !levels[Number(ext.power_level) - 1] ? [[ext.power_level, ext.power_level] as [string, string]] : [])]} /></Field>
        {ext0?.device_name !== undefined && <p className="col-span-2 text-xs text-muted">{he.storedName}: <bdi>{ext0.device_name}</bdi></p>}
        {(ext0?.dcs_tx || ext0?.dcs_rx) && <p className="col-span-2 text-xs text-warn">{he.dcs}: <Ltr>{[ext0.dcs_tx && `TX ${ext0.dcs_tx}`, ext0.dcs_rx && `RX ${ext0.dcs_rx}`].filter(Boolean).join(' · ')}</Ltr></p>}
        <Field label={he.bandwidth}><Select value={String(c.bandwidth_khz)} onChange={(v) => set('bandwidth_khz', Number(v))} options={[...new Set(['12.5', '25', '200', String(c.bandwidth_khz)])]} /></Field>
        {c.mode === 'M17' && <Field label={he.can}><input className="input num" dir="ltr" type="number" min={0} max={15} value={c.can ?? ''} onChange={(e) => set('can', num(e.target.value))} /></Field>}
        {(c.mode === 'M17' || c.mode === 'DMR') && (
          <Field label={he.destination}><input className="input" dir="auto" list="cps-dest" value={c.contact ?? ''} onChange={(e) => set('contact', e.target.value || null)} />
            <datalist id="cps-dest">{destinations.map((d) => <option key={d} value={d} />)}</datalist></Field>)}
        {c.mode === 'DMR' && <>
          <Field label={he.colorCode}><input className="input num" dir="ltr" type="number" value={c.color_code ?? ''} onChange={(e) => set('color_code', num(e.target.value))} /></Field>
          <Field label={he.timeslot}><Select value={String(c.timeslot ?? '')} onChange={(v) => set('timeslot', num(v))} options={[['', he.none], '1', '2']} /></Field></>}
        {c.mode === 'FM' && <>
          <Field label={he.ctcssTx}><input className="input num" dir="ltr" type="number" step="0.1" value={c.ctcss_tx ?? ''} onChange={(e) => set('ctcss_tx', num(e.target.value))} /></Field>
          <Field label={he.ctcssRx}><input className="input num" dir="ltr" type="number" step="0.1" value={c.ctcss_rx ?? ''} onChange={(e) => set('ctcss_rx', num(e.target.value))} /></Field></>}
        <Field label={he.linkMode}><Select value={ext.link_mode ?? ''} onChange={(v) => setExt({ ...ext, link_mode: v })} options={LINK} /></Field>
        <Field label={he.profile}><Select value={ext.profile ?? ''} onChange={(v) => setExt({ ...ext, profile: v })} options={[['', he.none], ...draft.ext.profiles.map((p) => p.name)]} /></Field>
        <div className="col-span-2"><Field label={he.note}><input className="input bidi" maxLength={200} value={ext.note ?? ''} onChange={(e) => setExt({ ...ext, note: e.target.value })} /></Field></div>
        <div className="col-span-2 rounded-lg border border-line p-2 text-sm" data-testid="name-preview">
          <p>{he.displayName}: <bdi className="font-medium">{ext.alias || c.name}</bdi></p>
          <p>{he.deviceName}: <bdi dir="ltr" className="font-medium">{c.name}</bdi>{' '}
            <span className={!storable || (nameMax !== null && nameBytes > nameMax) ? 'text-bad' : 'text-ok'}>
              <Ltr>{nameBytes}/{nameMax ?? '?'}</Ltr> {he.bytes} · {!storable ? he.nameBad : nameMax !== null && nameBytes > nameMax ? he.nameLong : he.nameOk}</span></p>
          <p className="text-muted">{he.written}: {he.writtenList}</p>
          <p className="text-muted">{he.staysLocal}: {he.localList}</p>
          <p className="text-faint">{he.noWriteYet}</p>
        </div>
        <div className="col-span-2 flex gap-2"><button className="btn btn-primary" type="submit" disabled={!canEdit || bad || !c.name.trim()}>{he.apply}</button>
          <button className="btn" type="button" onClick={onClose}>{he.cancel}</button></div>
      </form>
    </Card>
  );
}

export function Channels({ draft, canEdit, run, picked, setPicked }: { draft: Draft; canEdit: boolean; run: Run; picked: Set<string>; setPicked: (s: Set<string>) => void }) {
  const [q, setQ] = useState('');
  const [page, setPage] = useState(0);
  const [open, setOpen] = useState<{ channel: Channel; isNew: boolean } | null>(null);
  const all = draft.codeplug.channels;
  const index = useMemo(() => new Map(all.map((c, i) => [c.name, i])), [all]);
  const found = useMemo(() => { const s = q.trim().toLowerCase(); return s ? all.filter((c) => c.name.toLowerCase().includes(s) || (draft.ext.channels[c.name]?.alias ?? '').toLowerCase().includes(s) || toMHz(c.rx_hz).includes(s)) : all; }, [all, q, draft.ext.channels]);
  const pages = Math.max(1, Math.ceil(found.length / PAGE));
  const at = Math.min(page, pages - 1);
  const rows = found.slice(at * PAGE, (at + 1) * PAGE);
  const bad = useMemo(() => new Set(draft.issues.filter((i) => i.level === 'error' && i.params.object === 'channel').map((i) => String(i.params.name))), [draft.issues]);
  useEffect(() => { setOpen(null); }, [draft.target]);
  const names = [...picked].filter((n) => index.has(n));
  const toggle = (n: string) => { const s = new Set(picked); if (s.has(n)) s.delete(n); else s.add(n); setPicked(s); };
  const remove = async () => {
    if (!window.confirm(he.confirmDelete)) return;
    const used = [...draft.codeplug.zones, ...draft.codeplug.scan_lists].some((g) => g.channels.some((n) => picked.has(n)));
    if (used && !window.confirm(he.confirmRemoveRefs)) return;
    if (await run('delete_channels', { names, remove_refs: used })) setPicked(new Set());
  };
  const move = (d: number) => {
    const first = Math.min(...names.map((n) => index.get(n)!));
    const before = all.slice(0, first).filter((c) => !picked.has(c.name)).length;
    void run('move_channels', { names, to: before + d });
  };
  const off = !canEdit || names.length === 0;
  return (
    <div className={open ? 'grid gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(320px,400px)]' : ''}>
      <div className="min-w-0 space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <input className="input !w-44" placeholder={he.search} value={q} onChange={(e) => { setQ(e.target.value); setPage(0); }} />
          <button className="btn btn-primary" disabled={!canEdit} onClick={() => setOpen({ channel: blank(new Set(index.keys())), isNew: true })}>{he.add}</button>
          <button className="btn" disabled={off} onClick={() => void run('duplicate_channels', { names })}>{he.duplicate}</button>
          <button className="btn" disabled={off} onClick={() => move(-1)}>{he.up}</button>
          <button className="btn" disabled={off} onClick={() => move(1)}>{he.down}</button>
          <button className="btn btn-danger" disabled={off} onClick={() => void remove()}>{he.remove}</button>
          {names.length > 0 && <span className="text-xs text-muted">{he.selected}: <Ltr>{names.length}</Ltr></span>}
        </div>
        {all.length === 0 ? <p className="card p-4 text-sm text-muted">{he.empty}</p> : (
          <div className="card overflow-hidden">
            <table className="w-full text-sm">
              <thead className="hidden text-xs text-muted sm:table-header-group"><tr className="border-b border-line">
                <th className="w-8 p-2"><input type="checkbox" aria-label={he.all} checked={found.length > 0 && found.every((c) => picked.has(c.name))} onChange={(e) => setPicked(e.target.checked ? new Set(found.map((c) => c.name)) : new Set())} /></th>
                <th className="w-12 p-2 text-start">#</th><th className="p-2 text-start">{he.name}</th><th className="p-2 text-start">{he.rx}</th><th className="p-2 text-start">{he.tx}</th><th className="p-2 text-start">{he.mode}</th><th className="p-2 text-start">{he.power}</th><th className="p-2 text-start">{he.destination}</th></tr></thead>
              <tbody>
                {rows.map((c) => (
                  <tr key={c.name} data-channel={c.name} className={`flex flex-wrap items-center gap-x-3 border-b border-line/60 p-2 sm:table-row sm:p-0 ${picked.has(c.name) ? 'bg-accent/10' : ''}`}>
                    <td className="sm:p-2"><input type="checkbox" aria-label={c.name} checked={picked.has(c.name)} onChange={() => toggle(c.name)} /></td>
                    <td className="hidden text-faint sm:table-cell sm:p-2"><Ltr>{index.get(c.name)! + 1}</Ltr></td>
                    <td className="sm:p-2"><button className="bidi font-medium hover:text-accent" onClick={() => setOpen({ channel: c, isNew: false })}>{c.name}</button>
                      {draft.active_channel === c.name && <span className="ms-2 rounded bg-ok/15 px-1.5 text-xs text-ok">{he.active}</span>}
                      {bad.has(c.name) && <span className="ms-2 text-bad" role="img" aria-label={he.errorsN}>⚠</span>}
                      {draft.ext.channels[c.name]?.alias && <bdi className="block text-xs text-muted">{draft.ext.channels[c.name].alias}</bdi>}</td>
                    <td className="sm:p-2"><Ltr>{toMHz(c.rx_hz)}</Ltr></td>
                    <td className="sm:p-2">{c.tx_hz === null ? <span className="text-faint">{he.rxOnly}</span> : <Ltr>{toMHz(c.tx_hz)}</Ltr>}</td>
                    <td className="sm:p-2"><Ltr>{c.mode}</Ltr></td><td className="sm:p-2"><Ltr>{c.power}</Ltr></td>
                    <td className="sm:p-2"><bdi>{c.contact ?? ''}</bdi>{c.can !== null && c.mode === 'M17' && <span className="text-faint"> <Ltr>CAN {c.can}</Ltr></span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {pages > 1 && <div className="flex items-center gap-2 text-sm"><button className="btn btn-sm" disabled={at === 0} onClick={() => setPage(at - 1)}>{he.prev}</button>
          <span>{he.page} <Ltr>{at + 1}</Ltr> {he.of} <Ltr>{pages}</Ltr></span><button className="btn btn-sm" disabled={at >= pages - 1} onClick={() => setPage(at + 1)}>{he.next}</button></div>}
      </div>
      {open && <Editor key={`${draft.target}:${open.channel.name}:${open.isNew}`} draft={draft} channel={open.channel} isNew={open.isNew} canEdit={canEdit} run={run} onClose={() => setOpen(null)} />}
    </div>
  );
}
