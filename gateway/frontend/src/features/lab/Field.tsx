// SPDX-License-Identifier: MIT
// Offline map package details, the experiment report with field-sheet import, and Session 5's simulated results.
import { useState } from 'react';
import { API, api } from '../../api/client';
import type { MapPackage, Offline, PackageCheck, Report, Research } from './types';
import { CiCell } from './Views';
import { Ltr, fmtPct, useGet } from './util';
import { t } from './he';

export function Packages({ offline }: { offline: Offline }) {
  return (
    <details className="card p-2 text-sm" data-testid="packages">
      <summary>{t('pkg')} (<Ltr>{offline.packages.length}</Ltr>)</summary>
      {offline.packages.map((p) => <Package key={p.id} p={p} />)}
    </details>
  );
}

function Package({ p }: { p: MapPackage }) {
  const [check, setCheck] = useState<PackageCheck | null>(null);
  const [error, setError] = useState('');
  return (
    <div className="mt-2 border-t border-line pt-2">
      <div className="font-semibold"><bdi>{p.name ?? p.id}</bdi></div>
      {p.problem ? <p className="text-bad"><bdi>{p.problem}</bdi></p> : (
        <dl className="grid grid-cols-[auto_1fr] gap-x-3">
          <dt className="text-muted">{t('pkgZoom')}</dt><dd><Ltr>{p.minzoom}–{p.maxzoom}</Ltr></dd>
          <dt className="text-muted">{t('pkgBounds')}</dt><dd><Ltr>{p.bounds?.map((v) => v.toFixed(2)).join(', ') ?? '—'}</Ltr></dd>
          <dt className="text-muted">{t('pkgTiles')}</dt><dd><Ltr>{p.tiles}</Ltr></dd>
          <dt className="text-muted">{t('pkgSize')}</dt><dd><Ltr>{p.size_bytes == null ? '—' : `${(p.size_bytes / 1048576).toFixed(1)} MB`}</Ltr></dd>
          <dt className="text-muted">{t('pkgAttribution')}</dt><dd><bdi>{p.attribution ?? t('notStated')}</bdi></dd>
          <dt className="text-muted">{t('pkgLicence')}</dt><dd><bdi>{p.licence ?? t('notStated')}</bdi></dd>
        </dl>
      )}
      <button className="btn btn-sm mt-1" onClick={() => api.get<PackageCheck>(`/maps/offline/${p.id}/check`).then(setCheck).catch((e: Error) => setError(e.message))}>{t('pkgCheck')}</button>
      {error && <p className="text-bad"><bdi>{error}</bdi></p>}
      {check && (
        <div data-testid="package-check">
          {check.missing != null && <div>{t('pkgMissing')}: <Ltr>{check.missing} / {check.expected}</Ltr></div>}
          {!!check.missing && check.full_zoom != null && <div className="text-muted">{t('pkgFullZoom')} <Ltr>{check.full_zoom}</Ltr></div>}
          {check.problems.length ? check.problems.map((x) => <div key={x} className="text-warn"><bdi>{x}</bdi></div>) : <div className="text-ok">{t('pkgOk')}</div>}
        </div>
      )}
    </div>
  );
}

export function ReportTab({ exp, tick, onChange }: { exp: string; tick: number; onChange: () => void }) {
  const { data } = useGet<Report>(`/lab/experiments/${exp}/report`, tick);
  const [csv, setCsv] = useState('');
  const [result, setResult] = useState<{ added: number; errors: { line: number; error: string }[] } | null>(null);
  if (!data) return null;
  return (
    <div className="space-y-3" data-testid="report">
      {data.warnings.map((w) => <p key={w} className="rounded border border-warn/50 bg-warn/10 px-3 py-1 text-sm text-warn">{w}</p>)}
      <a className="btn btn-primary" download href={`${API}/lab/experiments/${exp}/report.html`}>{t('download_report')}</a>
      <section className="card overflow-x-auto p-3">
        <table className="w-full min-w-[34rem] text-sm">
          <thead className="text-muted"><tr>{['direction', 'traffic', 'sent', 'received', 'notReceived', 'unknownOutcome', 'acked', 'duplicates', 'rate'].map((k) => <th key={k} className="py-1 text-start">{t(k)}</th>)}</tr></thead>
          <tbody>{Object.entries(data.counts).flatMap(([link, by]) => Object.entries(by).map(([traffic, c]) => (
            <tr key={link + traffic} className="border-t border-line">
              <td className="py-1">{t(`link.${link}`)}</td><td>{t(`traffic.${traffic}`)}</td>
              {[c.sent, c.received, c.not_received, c.unknown, c.acknowledged, c.duplicate_observations].map((v, i) => <td key={i}><Ltr>{v}</Ltr></td>)}
              <td>{c.bounds ? <span>{t('rateBounds')} <Ltr>{`${fmtPct(c.bounds.lo)}–${fmtPct(c.bounds.hi)} n=${c.bounds.n}`}</Ltr></span> : <CiCell ci={c.rate} />}</td>
            </tr>
          )))}</tbody>
        </table>
      </section>
      <section className="card p-3 text-sm">
        {(['a_to_b', 'b_to_a'] as const).map((l) => (
          <div key={l}><b>{t(`link.${l}`)}</b> · {t('proxy')}: <CiCell ci={data.voice[l]?.availability_proxy} /> · {t('words')}: {data.voice[l]?.words ? <CiCell ci={data.voice[l].words} /> : t('notMeasuredHuman')}</div>
        ))}
        <div className="mt-1">{t('confidence')}: {(['observed', 'interpolated', 'estimated', 'unlocated'] as const).map((k) => <span key={k} className="me-3">{t(`loc.${k}`)} <Ltr>{data.location[k] ?? 0}</Ltr></span>)}</div>
      </section>
      <section className="card p-3 text-sm">
        <h3 className="font-semibold">{t('limits')}</h3>
        {Object.entries(data.limits).map(([k, v]) => <div key={k}>{t(`range.${k}`)}: {v}</div>)}
      </section>
      <section className="card space-y-2 p-3 text-sm">
        <h3 className="font-semibold">{t('sheetTitle')}</h3>
        <p className="text-muted"><Ltr>{t('sheetHint').replace('עמודות: ', '')}</Ltr></p>
        <textarea dir="ltr" className="input h-24 w-full font-mono text-xs" value={csv} onChange={(e) => setCsv(e.target.value)} aria-label={t('sheetTitle')} />
        <button className="btn btn-sm" disabled={!csv.trim()} onClick={() => api.post<NonNullable<typeof result>>(`/lab/experiments/${exp}/sheet`, { csv }).then((r) => { setResult(r); onChange(); })}>{t('sheetImport')}</button>
        {result && <p>{t('sheetDone')}: <Ltr>{result.added}</Ltr>{result.errors.length > 0 && <span className="text-warn"> · {t('sheetErrors')}: <Ltr>{result.errors.map((e) => `${e.line}: ${e.error}`).join('; ')}</Ltr></span>}</p>}
      </section>
    </div>
  );
}

export function ResearchTab() {
  const { data, error } = useGet<Research>('/lab/research');
  const [scenario, setScenario] = useState('');
  if (error) return <p className="card p-3 text-sm text-bad" data-testid="research-error"><bdi>{error}</bdi></p>;
  if (!data) return null;
  if (!data.available) return <p className="card p-3 text-sm text-muted" data-testid="research-none">{t('researchNone')} <Ltr>{'<data>/research/s5/'}</Ltr></p>;
  const scenarios = [...new Set(data.voice!.map((r) => r.scenario))];
  const chosen = scenario || scenarios[0];
  const pct = (v: number | null) => (v == null ? '—' : <Ltr>{fmtPct(v)}</Ltr>);
  const num = (v: number | null) => (v == null ? '—' : <Ltr>{v.toFixed(1)}</Ltr>);
  return (
    <div className="space-y-3" data-testid="research">
      <p className="rounded border border-warn/50 bg-warn/10 px-3 py-1.5 text-sm text-warn"><Ltr>{data.provenance}</Ltr> · {t('researchWarn')} {data.commit && <Ltr>{data.commit.slice(0, 10)}</Ltr>}</p>
      <label className="flex items-center gap-2 text-sm">{t('scenario')}
        <select className="input w-auto py-0.5" dir="ltr" value={chosen} onChange={(e) => setScenario(e.target.value)}>{scenarios.map((s) => <option key={s}>{s}</option>)}</select>
      </label>
      <section className="card overflow-x-auto p-3">
        <table className="w-full min-w-[40rem] text-sm">
          <thead className="text-muted"><tr>{['algorithm', 'proxy', 'framesRight', 'machine', 'recoveryDown', 'switches'].map((k) => <th key={k} className="py-1 text-start">{t(k)}</th>)}</tr></thead>
          <tbody>{data.voice!.filter((r) => r.scenario === chosen).map((r) => (
            <tr key={r.algorithm} className="border-t border-line">
              <td className="py-1"><bdi>{r.label}</bdi>{!r.available_in_radios && <span className="ms-1 text-xs text-faint">({t('notInRadios')})</span>}</td>
              <td><div className="flex items-center gap-2"><span className="inline-block h-2 w-24 rounded bg-line" dir="ltr"><span className="block h-2 rounded bg-[#338ced]" style={{ width: fmtPct(r.availability_proxy ?? 0) }} /></span>{pct(r.availability_proxy)}</div></td>
              <td>{pct(r.frames_right)}</td><td>{pct(r.machine_weighted)}</td><td>{num(r.recovery_down_s)}</td><td>{num(r.switches_per_min)}</td>
            </tr>
          ))}</tbody>
        </table>
      </section>
      <section className="card overflow-x-auto p-3">
        <h3 className="text-sm font-semibold">{t('textResearch')}</h3>
        <table className="w-full min-w-[30rem] text-sm">
          <thead className="text-muted"><tr>{['direction', 'algorithm', 'delivered_r', 'confirmed_r', 'median_s'].map((k) => <th key={k} className="py-1 text-start">{t(k)}</th>)}</tr></thead>
          <tbody>{data.text!.filter((r) => r.scenario === chosen).map((r, i) => (
            <tr key={i} className="border-t border-line"><td className="py-1">{t(`link.${r.link}`)}</td><td><bdi>{r.kind} · {r.how}</bdi></td><td>{pct(r.delivered)}</td><td>{pct(r.confirmed)}</td><td>{num(r.seconds_median)}</td></tr>
          ))}</tbody>
        </table>
      </section>
    </div>
  );
}
