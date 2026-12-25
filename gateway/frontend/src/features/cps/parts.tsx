// SPDX-License-Identifier: MIT
import { useState, type ReactNode } from 'react';
import { he } from './he';
import type { Diff } from './client';

/** A left-to-right run (frequency, callsign, identifier) inside Hebrew text. */
export const Ltr = ({ children }: { children: ReactNode }) => <bdi dir="ltr" className="num">{children}</bdi>;

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="block min-w-0"><span className="label">{label}</span>{children}</label>;
}

export function Select({ value, onChange, options, disabled }: { value: string; onChange: (v: string) => void; options: (string | [string, string])[]; disabled?: boolean }) {
  return (
    <select className="input" value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)}>
      {options.map((o) => { const [v, l] = typeof o === 'string' ? [o, o] : o; return <option key={v} value={v}>{l}</option>; })}
    </select>
  );
}

export function Card({ title, actions, children }: { title: string; actions?: ReactNode; children: ReactNode }) {
  return (
    <section className="card">
      <header className="flex flex-wrap items-center gap-2 px-3 pt-2.5 pb-2"><h2 className="text-[13px] font-semibold text-muted">{title}</h2><span className="flex-1" />{actions}</header>
      <div className="px-3 pb-3">{children}</div>
    </section>
  );
}

const KIND: Record<string, string> = { channels: he.channels, zones: he.zones, contacts: he.contacts, talkgroups: he.talkgroups, scan_lists: he.scanLists, profiles: he.profiles };
const CHIP = 'me-1 mb-1 inline-block whitespace-nowrap rounded bg-raised px-1.5';
const FIELD: Record<string, string> = { name: he.name, rx_hz: he.rx, tx_hz: he.tx, mode: he.mode, power: he.power, bandwidth_khz: he.bandwidth, can: he.can, contact: he.destination,
  link_mode: he.linkMode, profile: he.profile, note: he.note, alias: he.alias, power_level: he.powerLevel, device_name: he.storedName, dcs_tx: 'DCS TX', dcs_rx: 'DCS RX', ctcss_tx: he.ctcssTx, ctcss_rx: he.ctcssRx, color_code: he.colorCode, timeslot: he.timeslot, channels: he.members, priority: he.priority,
  kind: he.kind, address: he.address, id: he.id, destination: he.destination, callsign: he.station, dmr_id: he.dmrId, slot: he.slot };
const Change = ({ f }: { f: { field: string; old: unknown; new: unknown } }) => <>{FIELD[f.field] ?? <Ltr>{f.field}</Ltr>}: <Ltr>{show(f.old)} → {show(f.new)}</Ltr></>;
const show = (v: unknown) => (v === null || v === undefined ? '—' : Array.isArray(v) ? v.join(', ') : String(v));

export function DiffView({ diff }: { diff: Diff }) {
  const [all, setAll] = useState(false);
  if (diff.empty) return <p className="text-sm text-ok">{he.noDiff}</p>;
  const cut = <T,>(a: T[]) => (all ? a : a.slice(0, 20));
  return (
    <div className="space-y-2 text-sm">
      {diff.settings.map((s) => <p key={s.field}>{he.settings}: <Change f={s} /></p>)}
      {Object.entries(diff.kinds).filter(([, v]) => v.added.length || v.removed.length || v.changed.length || v.reordered).map(([k, v]) => (
        <div key={k}>
          <h3 className="font-semibold">{KIND[k] ?? k}{v.reordered && <span className="text-warn"> · {he.reordered}</span>}</h3>
          {v.added.length > 0 && <p className="text-ok">{he.added} ({v.added.length}): {cut(v.added).map((n) => <bdi key={n} className={CHIP}>{n}</bdi>)}</p>}
          {v.removed.length > 0 && <p className="text-bad">{he.removed} ({v.removed.length}): {cut(v.removed).map((n) => <bdi key={n} className={CHIP}>{n}</bdi>)}</p>}
          {cut(v.changed).map((c) => (
            <p key={c.name}><bdi className="font-medium">{c.name}</bdi>: {c.fields.map((f) => <span key={f.field} className="me-3 inline-block text-muted"><Change f={f} /></span>)}</p>
          ))}
          {!all && [v.added, v.removed, v.changed].some((a) => a.length > 20) && <button className="btn btn-sm" onClick={() => setAll(true)}>{he.all}</button>}
        </div>
      ))}
    </div>
  );
}
