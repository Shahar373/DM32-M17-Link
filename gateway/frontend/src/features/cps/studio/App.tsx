// SPDX-License-Identifier: MIT
// M17Link Studio: the shell around the shared CPS screens. Talks only to the local Studio service.
import { useCallback, useEffect, useState } from 'react';
import { Cps, type Tab } from '../Cps';
import { CpsError, type CpsClient, type Target } from '../client';
import { Card, Field, Ltr } from '../parts';
import { he as cps } from '../he';
import { st } from './he';

function takeToken(): string {
  const m = /[#&]t=([A-Za-z0-9_-]+)/.exec(window.location.hash);
  if (m) { sessionStorage.setItem('m17studio.t', m[1]); window.history.replaceState(null, '', window.location.pathname); }
  return sessionStorage.getItem('m17studio.t') ?? '';
}
const TOKEN = takeToken();

async function send(method: string, path: string, body?: unknown): Promise<Response> {
  let r: Response;
  try {
    r = await fetch(`/api/v1${path}`, { method, headers: { 'X-M17-Token': TOKEN, ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) }, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch { throw new CpsError('network'); }
  if (!r.ok) {
    const d = (await r.json().catch(() => ({}))) as { error?: string };
    throw new CpsError(d.error ?? String(r.status));
  }
  return r;
}
const client: CpsClient = {
  canEdit: true,
  get: async (p) => (await send('GET', p)).json(),
  post: async (p, b) => (await send('POST', p, b ?? {})).json(),
  text: async (p) => (await send('GET', p)).text(),
};

type System = { version: string; simulated: boolean; data_dir: string; ports: { device: string; description: string }[];
  leases: { key: string; owner: string }[] };
type Feature = { id: string; state: 'unavailable' | 'installed' | 'simulated' | 'connected' | 'unknown'; page: string | null; can_launch: boolean; reason: string | null };
type Gateway = { url: string };
type Probe = { reachable: boolean; version?: string; code?: string };

type Page = 'overview' | 'radios' | 'channels' | 'compare' | 'transfer' | 'backups' | 'firmware' | 'gateway' | 'lab';
const PAGES: [Page, string, boolean][] = [ // [page, label, only in the advanced level]
  ['overview', st.overview, false], ['radios', st.radios, false], ['channels', st.editor, false], ['compare', cps.compare, true],
  ['transfer', cps.transfer, false], ['backups', cps.backups, false], ['firmware', st.update, false], ['gateway', st.gateway, false], ['lab', st.tools, false]];
const CPS_TAB: Partial<Record<Page, Tab>> = { radios: 'device', channels: 'channels', compare: 'compare', transfer: 'transfer', backups: 'backups' };

export function App() {
  const [page, setPage] = useState<Page>('overview');
  const [advanced, setAdvanced] = useState(() => localStorage.getItem('m17studio.level') === 'engineering');
  const [system, setSystem] = useState<System | null>(null);
  const [targets, setTargets] = useState<Target[]>([]);
  const [gw, setGw] = useState<Gateway>({ url: '' });
  const [probe, setProbe] = useState<Probe | null>(null);
  const [down, setDown] = useState(false);
  const [closed, setClosed] = useState(false);

  const refresh = useCallback(() => {
    Promise.all([client.get<System>('/studio/system'), client.get<Target[]>('/cps/targets'), client.get<Gateway>('/studio/gateway')])
      .then(([s, t, g]) => { setSystem(s); setTargets(t); setGw(g); setDown(false); }).catch(() => setDown(true));
  }, []);
  useEffect(refresh, [refresh, page]);
  useEffect(() => { const i = window.setInterval(() => void send('POST', '/studio/alive').catch(() => {}), 10000); return () => window.clearInterval(i); }, []);
  useEffect(() => { localStorage.setItem('m17studio.level', advanced ? 'engineering' : 'normal'); }, [advanced]);

  const pages = PAGES.filter(([, , adv]) => advanced || !adv);
  const test = async (url: string) => {
    setProbe(null);
    try { await client.post('/studio/gateway', { url }); setProbe(await client.post<Probe>('/studio/gateway/test')); refresh(); }
    catch (e) { setProbe({ reachable: false, code: e instanceof CpsError ? e.code : 'network' }); }
  };
  if (closed) return <p className="p-8 text-center">{st.closed}</p>;
  return (
    <div className="flex min-h-full flex-col md:flex-row">
      <aside className="shrink-0 border-b border-line bg-panel p-3 md:w-56 md:border-b-0 md:border-e">
        <h1 className="mb-3 text-lg font-bold text-accent"><Ltr>M17Link Studio</Ltr></h1>
        <nav className="flex gap-1 overflow-x-auto md:flex-col">{pages.map(([p, label]) => (
          <button key={p} data-page={p} aria-current={page === p ? 'page' : undefined} className={`btn btn-ghost whitespace-nowrap md:justify-start ${page === p ? 'bg-accent/15 !text-accent' : ''}`} onClick={() => setPage(p)}>{label}</button>))}</nav>
        <label className="mt-3 flex items-center gap-2 text-sm"><input type="checkbox" checked={advanced} onChange={(e) => { setAdvanced(e.target.checked); setPage('overview'); }} />{st.advanced}</label>
        <button className="btn btn-sm mt-3" onClick={() => void send('POST', '/studio/quit').finally(() => setClosed(true))}>{st.quit}</button>
      </aside>
      <main className="min-w-0 flex-1 space-y-3 p-3 md:p-4">
        {system?.simulated && <p className="rounded-md border border-sim/60 bg-sim/10 px-3 py-1.5 text-sm text-sim">{st.demo}</p>}
        {down && <p role="alert" className="text-sm text-bad">{cps.netError}</p>}
        {CPS_TAB[page] && <Cps key={page} client={client} advanced={advanced} initialTab={CPS_TAB[page]} onChange={refresh} />}
        {page === 'overview' && (
          <div className="grid gap-3 lg:grid-cols-3">
            {targets.map((t) => (
              <Card key={t.id} title={t.label}>
                <dl className="kv"><dt className="label">{cps.station}</dt><dd><Ltr>{t.callsign}</Ltr></dd>
                  <dt className="label">{cps.channels}</dt><dd><Ltr>{t.channels}</Ltr></dd>
                  <dt className="label">{cps.binding}</dt><dd>{t.device.binding === 'verified' ? cps.verified : cps.unknown}{t.device.simulated && <span className="text-sim"> · {cps.simulated}</span>}</dd>
                  <dt className="label">{cps.backups}</dt><dd><Ltr>{t.backups}</Ltr></dd></dl>
                <p className={`mt-1 text-xs ${t.dirty ? 'text-warn' : 'text-ok'}`}>{t.dirty ? cps.unsaved : cps.saved}</p>
                <button className="btn btn-sm mt-2" onClick={() => setPage('channels')}>{st.editor}</button>
              </Card>))}
            <Card title={st.gateway}><p className="text-sm">{gw.url ? <Ltr>{gw.url}</Ltr> : st.noGateway}</p><button className="btn btn-sm mt-2" onClick={() => setPage('gateway')}>{st.setup}</button></Card>
            {advanced && system && (
              <Card title={st.system}>
                <dl className="kv"><dt className="label">{st.version}</dt><dd><Ltr>{system.version}</Ltr></dd><dt className="label">{st.folder}</dt><dd className="break-all"><Ltr>{system.data_dir}</Ltr></dd></dl>
                <p className="label mt-2">{st.ports}</p>
                {system.ports.length ? <ul className="text-sm">{system.ports.map((p) => <li key={p.device}><Ltr>{p.device} — {p.description}</Ltr></li>)}</ul> : <p className="text-sm text-muted">{st.noPorts}</p>}
                {system.leases.map((l) => <p key={l.key} className="text-sm text-warn"><Ltr>{l.key}: {l.owner}</Ltr></p>)}
              </Card>)}
          </div>
        )}
        {page === 'gateway' && <GatewayPage key={gw.url} url={gw.url} probe={probe} onTest={test} />}
        {page === 'firmware' && <Features ids={['firmware_update', 'version_history', 'recovery']} url={gw.url} note={st.updateBackup} />}
        {page === 'lab' && <Features ids={['mapping', 'rf_lab', 'experiment_reports']} url={gw.url} note={st.gatewayHint} />}
      </main>
    </div>
  );
}

function GatewayPage({ url, probe, onTest }: { url: string; probe: Probe | null; onTest: (u: string) => Promise<void> }) {
  const [value, setValue] = useState(url);
  return (
    <Card title={st.gateway}>
      <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); void onTest(value.trim()); }}>
        <div className="min-w-0 flex-1"><Field label={st.address}><input className="input" dir="ltr" placeholder="https://oldsdr.example.ts.net" value={value} onChange={(e) => setValue(e.target.value)} /></Field></div>
        <button className="btn btn-primary">{st.test}</button>
      </form>
      {probe && <p role="status" className={`mt-2 text-sm ${probe.reachable ? 'text-ok' : 'text-bad'}`}>{probe.reachable ? <>{st.reachable} <Ltr>{probe.version}</Ltr></> : probe.code === 'gateway_url' ? st.badUrl : st.unreachable}</p>}
      {url && <a className="btn mt-2" href={url} target="_blank" rel="noreferrer noopener">{st.openWeb}</a>}
      <p className="mt-2 text-xs text-muted">{st.gatewayHint}</p>
    </Card>
  );
}

function Features({ ids, url, note }: { ids: string[]; url: string; note: string }) {
  const [list, setList] = useState<Feature[]>([]);
  const [started, setStarted] = useState(false);
  useEffect(() => { client.get<Feature[]>('/studio/features').then(setList).catch(() => setList([])); }, []);
  return (
    <div className="space-y-3">
      <div className="grid gap-3 md:grid-cols-3">
        {list.filter((f) => ids.includes(f.id)).map((f) => (
          <Card key={f.id} title={st.features[f.id]}>
            <p data-feature={f.id} data-state={f.state} className={`text-sm ${f.state === 'connected' ? 'text-ok' : f.state === 'unavailable' ? 'text-faint' : 'text-warn'}`}>{st.states[f.state]}</p>
            {f.reason && <p className="mt-1 text-xs text-muted">{st.reasons[f.reason] ?? f.reason}</p>}
            {f.page && url && <a className="btn mt-2" href={url.replace(/\/+$/, '') + f.page} target="_blank" rel="noreferrer noopener">{st.open}</a>}
            {f.can_launch && <button className="btn mt-2" onClick={() => void client.post('/studio/features/updater/launch').then(() => setStarted(true))}>{st.launch}</button>}
          </Card>))}
      </div>
      {started && <p role="status" className="text-sm text-ok">{st.launched}</p>}
      <p className="text-sm text-muted">{note}</p>
    </div>
  );
}
