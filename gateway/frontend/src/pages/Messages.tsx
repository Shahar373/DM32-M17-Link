// SPDX-License-Identifier: MIT
// Conversations and threads. States are shown exactly as the API reports them; TRANSMITTED reads "transmitted (no
// receipt)", never "delivered". Every message text is rendered with dir="auto" and unicode-bidi: plaintext.
import { useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { API, api, requestId } from '../api/client';
import { useResource, useTick , useLive } from '../api/live';
import type { Conversation, Message, SettingsResp } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { useAuth } from '../lib/auth';
import { ActionButton, Chip, Empty, ErrorNote, Ltr, Modal, PageHeader, useAction, useToast } from '../components/ui';
import { StateChip, OriginBadge } from '../components/StateChip';
import { Icon } from '../components/Icon';
import { StationContext } from '../components/StationContext';
import { label } from '../lib/labels';
import { cls, fmtAgo, fmtDateTime, fmtTime, utf8Bytes, fmtDbm, fmtDb } from '../lib/format';

const STATES = ['QUEUED', 'TRANSMITTING', 'TRANSMITTED', 'ACKNOWLEDGED', 'FAILED', 'EXPIRED', 'CANCELLED', 'DELIVERY_UNKNOWN', 'RECEIVED'];
const RETRYABLE = ['FAILED', 'EXPIRED', 'CANCELLED', 'DELIVERY_UNKNOWN'];
const CALLSIGN = /^[A-Z0-9/-]{3,9}$|^@ALL$/;

export default function Messages() {
  const { t } = usePrefs();
  const { station } = useParams();
  const nav = useNavigate();
  const [q, setQ] = useState('');
  const [dirF, setDirF] = useState('');
  const [stateF, setStateF] = useState('');
  const [originF, setOriginF] = useState('');
  const [newTo, setNewTo] = useState('');
  const filtering = !!(q.trim() || dirF || stateF || originF);
  const convs = useResource<Conversation[]>('/conversations', { events: ['message.'], debounce: 300 });
  const params = new URLSearchParams();
  if (q.trim()) params.set('q', q.trim());
  if (dirF) params.set('direction', dirF);
  if (stateF) params.set('state', stateF);
  if (originF) params.set('origin', originF);
  const exp = new URLSearchParams(params);
  if (station && !filtering) exp.set('station', station);
  params.set('limit', '200');
  const search = useResource<Message[]>(filtering ? `/messages?${params}` : null, { events: ['message.'], debounce: 500 });

  return (
    <div className="flex h-[calc(100dvh-9.5rem)] min-h-[420px] flex-col md:h-[calc(100dvh-5.75rem)]">
      <PageHeader title={t('nav.messages')} sub={t('msg.sub')} actions={<span className="flex items-center gap-1.5" title={t('msg.exportHint')}><Icon name="download" size={14} className="text-faint" /><span className="hidden text-xs text-faint sm:inline">{t('msg.export')}</span>
        {['csv', 'json', 'txt'].map((f) => <a key={f} className="btn btn-sm uppercase" href={`${API}/messages/export?${exp}&format=${f}`} download aria-label={`${t('msg.export')} ${f}`} data-testid={`msg-export-${f}`}><Ltr>{f}</Ltr></a>)}</span>} />
      <div className="flex min-h-0 flex-1 gap-3">
        <aside className={cls('card flex min-h-0 w-full flex-col md:w-80 md:shrink-0', station && 'hidden md:flex')} data-testid="conversations">
          <div className="space-y-2 border-b border-line p-2">
            <label className="relative block">
              <Icon name="search" size={14} className="pointer-events-none absolute start-2 top-1/2 -translate-y-1/2 text-faint" />
              <input className="input ps-7" value={q} onChange={(e) => setQ(e.target.value)} placeholder={t('msg.search')} dir={q ? 'auto' : undefined} aria-label={t('msg.search')} data-testid="msg-search" />
            </label>
            <div className="grid grid-cols-3 gap-1.5">
              <select className="input px-1 text-xs" value={dirF} onChange={(e) => setDirF(e.target.value)} aria-label={t('msg.direction')}>
                <option value="">{t('msg.allDir')}</option><option value="in">{t('msg.in')}</option><option value="out">{t('msg.out')}</option>
              </select>
              <select className="input px-1 text-xs" value={stateF} onChange={(e) => setStateF(e.target.value)} aria-label={t('msg.state')}>
                <option value="">{t('msg.allStates')}</option>{STATES.map((s) => <option key={s} value={s}>{t(`state.${s}` as never)}</option>)}
              </select>
              <select className="input px-1 text-xs" value={originF} onChange={(e) => setOriginF(e.target.value)} aria-label={t('msg.origin')}>
                <option value="">{t('msg.allOrigins')}</option>{['radio', 'web', 'telegram'].map((o) => <option key={o} value={o}>{t(`origin.${o}` as never)}</option>)}
              </select>
            </div>
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto">
            {filtering ? (
              <SearchResults items={search.data} />
            ) : (
              <>
                <ErrorNote error={convs.error} />
                <ul className="divide-y divide-line/60">
                  {(convs.data ?? []).map((c) => (
                    <li key={c.station_id}>
                      <Link to={`/messages/${encodeURIComponent(c.station_id)}`} data-testid={`conv-${c.station_id}`}
                        className={cls('block px-3 py-2 hover:bg-raised/60', c.station_id === station && 'bg-accent/10')}>
                        <div className="flex items-center gap-2">
                          <Ltr className="font-mono text-[13px] font-semibold">{c.station_id}</Ltr>
                          {c.problems > 0 && <Chip tone="warn">{t('msg.problems', { n: c.problems })}</Chip>}
                          <span className="ms-auto text-[11px] text-faint">{fmtAgo(c.last_at, t)}</span>
                        </div>
                        <div className="mt-0.5 flex items-center gap-1.5 text-xs text-muted">
                          <Icon name={c.last.direction === 'in' ? 'back' : 'next'} size={12} flip className={c.last.direction === 'in' ? 'text-ok' : 'text-accent'} />
                          <span className="bidi min-w-0 flex-1 truncate" dir="auto" style={{ whiteSpace: 'nowrap' }}>{c.last.text}</span>
                        </div>
                      </Link>
                    </li>
                  ))}
                </ul>
                {convs.data && convs.data.length === 0 && <Empty>{t('msg.none')}</Empty>}
              </>
            )}
          </div>
          <form className="flex gap-1.5 border-t border-line p-2" onSubmit={(e) => { e.preventDefault(); const c = newTo.trim().toUpperCase(); if (CALLSIGN.test(c)) { nav(`/messages/${encodeURIComponent(c)}`); setNewTo(''); } }}>
            <input className="input font-mono" value={newTo} onChange={(e) => setNewTo(e.target.value)} placeholder={t('msg.newTo')} dir={newTo ? 'ltr' : undefined} aria-label={t('msg.newTo')} maxLength={9} />
            <button className="btn shrink-0" disabled={!CALLSIGN.test(newTo.trim().toUpperCase())}>{t('msg.open')}</button>
          </form>
        </aside>
        <section className={cls('card min-h-0 min-w-0 flex-1 flex-col', station ? 'flex' : 'hidden md:flex')}>
          {station ? <Thread station={station} /> : <div className="flex flex-1 items-center justify-center p-6 text-[13px] text-faint">{t('msg.pick')}</div>}
        </section>
      </div>
    </div>
  );
}

/** "waiting: <reason>" is a wait (no attempt used), not a failure: amber and translated when known. */
export function ErrorLine({ error }: { error: string }) {
  const { t } = usePrefs();
  if (!error) return null;
  const w = /^waiting:\s*(\S+)/.exec(error);
  if (w) {
    return <p className="mt-1 text-[11px] text-warn" data-testid="waiting">{t('msg.waiting')}: <bdi>{label(t, 'wait', w[1])}</bdi></p>;
  }
  const code = /^([a-z][a-z_]+):/.exec(error)?.[1];
  if (code && label(t, 'why', code) !== code) return <p className="mt-1 text-[11px] text-bad" title={error} data-testid="error-reason"><bdi>{label(t, 'why', code)}</bdi></p>;
  return <p className="bidi mt-1 text-[11px] text-bad" dir="auto">{error}</p>;
}

function SearchResults({ items }: { items: Message[] | undefined }) {
  const { t, locale } = usePrefs();
  if (!items) return null;
  if (items.length === 0) return <Empty>{t('msg.noResults')}</Empty>;
  return (
    <ul className="divide-y divide-line/60" data-testid="search-results">
      {items.map((m) => (
        <li key={m.id}>
          <Link to={`/messages/${encodeURIComponent(m.station_id)}`} className="block px-3 py-2 hover:bg-raised/60">
            <div className="flex flex-wrap items-center gap-1.5 text-[11px]">
              <Ltr className="font-mono font-semibold">{m.station_id}</Ltr>
              <span className="text-faint">{m.direction === 'in' ? t('msg.in') : t('msg.out')}</span>
              <StateChip state={m.state} />
              <span className="ms-auto text-faint">{fmtDateTime(m.created_at, locale)}</span>
            </div>
            <p className="bidi mt-0.5 text-[13px]" dir="auto">{m.text}</p>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function Thread({ station }: { station: string }) {
  const { t, locale } = usePrefs();
  const live = useLive().status;
  const rxOnly = !!live?.radio.rx_only;
  const { isAdmin } = useAuth();
  useTick(15000);
  const thread = useResource<Message[]>(`/messages?station=${encodeURIComponent(station)}&limit=300`, { events: ['message.'], debounce: 150 });
  const quick = useResource<string[]>('/quick-messages');
  const settings = useResource<SettingsResp>('/settings');
  const maxBytes: number = live?.text_max ?? settings.data?.config?.messaging?.max_text_bytes ?? 800;        // a DM32 carries 80
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [detail, setDetail] = useState<string | null>(null);
  const toast = useToast();
  const run = useAction();
  const scroller = useRef<HTMLDivElement>(null);
  const msgs = useMemo(() => [...(thread.data ?? [])].sort((a, b) => a.created_at - b.created_at), [thread.data]);
  const bytes = utf8Bytes(text);
  const over = bytes > maxBytes;
  const pendingId = useRef<string | null>(null);
  const [urgent, setUrgent] = useState(false);

  useEffect(() => { scroller.current?.scrollTo({ top: scroller.current.scrollHeight }); }, [msgs.length, station]);

  async function send(e?: FormEvent) {
    e?.preventDefault();
    const body = text.trim();
    if (!body || over || sending) return;
    setSending(true);
    pendingId.current = pendingId.current ?? requestId(); // the same id if the user retries after a network error
    try {
      await api.post<Message>('/messages', { station, text: body, request_id: pendingId.current, priority: urgent ? 'urgent' : 'normal' });
      setText(''); pendingId.current = null; setUrgent(false);
      thread.reload();
    } catch (err) {
      const x = err as { detail?: string; code?: string };
      toast('bad', `${t('msg.sendFailed')}: ${x.detail || x.code}`);
    } finally { setSending(false); }
  }

  const act = (m: Message, what: 'retry' | 'cancel' | 'confirm-sent') =>
    run(() => api.post(`/messages/${m.id}/${what}`).then(() => thread.reload()), m.state === 'TRANSMITTING' ? 'msg.stopping' : what === 'retry' ? 'msg.retried' : what === 'cancel' ? 'msg.cancelled' : 'msg.confirmed');

  return (
    <>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 border-b border-line px-3 py-2">
        <Link to="/messages" className="btn btn-ghost btn-sm md:hidden" aria-label={t('c.back')}><Icon name="back" size={16} flip /></Link>
        <Ltr className="font-mono text-[15px] font-semibold">{station}</Ltr>
        <Link to={`/stations/${encodeURIComponent(station)}`} className="text-[11px] text-accent">{t('msg.stationInfo')}</Link>
        <span className="ms-auto text-[11px] text-faint">{t('msg.count', { n: msgs.length })}</span>
        <StationContext id={station} />
      </div>
      <div ref={scroller} className="min-h-0 flex-1 space-y-2 overflow-y-auto px-3 py-3" data-testid="thread">
        <ErrorNote error={thread.error} />
        {thread.data && msgs.length === 0 && <Empty>{t('msg.emptyThread')}</Empty>}
        {msgs.map((m) => {
          const out = m.direction === 'out';
          return (
            <div key={m.id} className={cls('flex', out ? 'justify-end' : 'justify-start')} data-testid="bubble" data-direction={m.direction} data-state={m.state} data-id={m.id}>
              <div className={cls('max-w-[85%] rounded-lg border px-3 py-1.5 sm:max-w-[70%]', out ? 'rounded-ee-sm border-accent/30 bg-accent/10' : 'rounded-es-sm border-line bg-raised')}>
                <p className="bidi text-[14px] leading-snug" dir="auto" data-testid="msg-text">{m.text}</p>
                <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[11px] text-faint">
                  <button className="num hover:text-fg" onClick={() => setDetail(m.id)} title={t('msg.details')}>{fmtTime(m.created_at, locale, false)}</button>
                  <OriginBadge origin={m.origin} />
                  <StateChip state={m.state} held={m.held} />
                  {m.simulated && <Chip tone="sim">{t('sim.short')}</Chip>}
                  {!out && m.rssi_dbm != null && <span title={t('msg.byGateway')}><Ltr>RSSI {fmtDbm(m.rssi_dbm)}</Ltr></span>}
                  {out && m.attempts > 1 && <span>{t('msg.attempts', { n: m.attempts, max: m.max_attempts })}</span>}
                </div>
                <ErrorLine error={m.error} />
                {m.state === 'TRANSMITTED' && m.evidence?.transmitted === 'handed_over' && <p className="mt-1 text-[11px] text-faint" data-testid="handed-note">{t('msg.handedOver')}</p>}
                {m.state === 'DELIVERY_UNKNOWN' && <p className="mt-1 text-[11px] text-warn" data-testid="unknown-note">{t('msg.unknownNote')}</p>}
                {out && !rxOnly && (RETRYABLE.includes(m.state) || ['QUEUED', 'TRANSMITTING', 'DELIVERY_UNKNOWN'].includes(m.state)) && (
                  <div className="mt-1.5 flex flex-wrap gap-1.5">
                    {RETRYABLE.includes(m.state) && <ActionButton className="btn-sm" onClick={() => act(m, 'retry')}>{t('msg.retry')}</ActionButton>}
                    {['QUEUED', 'TRANSMITTING', 'DELIVERY_UNKNOWN'].includes(m.state) && <ActionButton className="btn-sm" onClick={() => act(m, 'cancel')}>{t('c.cancel')}</ActionButton>}
                    {m.state === 'DELIVERY_UNKNOWN' && <ActionButton className="btn-sm btn-warn" onClick={() => act(m, 'confirm-sent')} title={t('msg.confirmHint')}>{t('msg.confirmSent')}</ActionButton>}
                  </div>
                )}
              </div>
            </div>
          );
        })}
      </div>
      {rxOnly ? <p className="border-t border-line p-2 text-xs text-muted" data-testid="composer-rx-only">{t('rxo.banner')}</p> : (
      <form onSubmit={send} className="space-y-1.5 border-t border-line p-2" data-testid="composer">
        {(quick.data?.length ?? 0) > 0 && (
          <div className="flex gap-1.5 overflow-x-auto pb-0.5" aria-label={t('msg.quick')}>
            {quick.data!.map((qm, i) => (
              <button key={i} type="button" className="btn btn-sm shrink-0 font-normal" onClick={() => setText((x) => (x ? `${x} ${qm}` : qm))} disabled={!isAdmin}>
                <bdi dir="auto">{qm}</bdi>
              </button>
            ))}
          </div>
        )}
        <div className="flex items-end gap-2">
          <textarea className="input min-h-[2.5rem] flex-1 resize-none bidi" rows={2} dir={text ? 'auto' : undefined} value={text} disabled={!isAdmin}
            placeholder={isAdmin ? t('msg.placeholder', { c: `\u2066${station}\u2069` }) : t('auth.adminOnly')} aria-label={t('msg.compose')} data-testid="composer-input"
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send(); } }} />
          <ActionButton type="submit" className="btn-primary h-10" disabled={!text.trim() || over || sending} aria-label={t('msg.send')} data-testid="composer-send">
            <Icon name="send" size={16} flip /><span className="hidden sm:inline">{t('msg.send')}</span>
          </ActionButton>
        </div>
        <div className="flex items-center gap-2 text-[11px]">
          <span className={cls('num', over ? 'font-semibold text-bad' : bytes > maxBytes * 0.9 ? 'text-warn' : 'text-faint')} data-testid="byte-counter" dir="ltr">{bytes} / {maxBytes} B</span>
          {over && <span className="text-bad">{t('msg.tooLong')}</span>}
          <label className={cls('flex cursor-pointer items-center gap-1', urgent ? 'font-semibold text-bad' : 'text-muted')} title={t('msg.urgentHint')}>
            <input type="checkbox" className="accent-current" checked={urgent} onChange={(e) => setUrgent(e.target.checked)} disabled={!isAdmin} data-testid="composer-urgent" />
            {t('msg.urgent')}
          </label>
          <span className="ms-auto text-faint">{t('msg.noReceiptNote')}</span>
        </div>
      </form>
      )}
      <MessageDetail id={detail} onClose={() => setDetail(null)} />
    </>
  );
}

function MessageDetail({ id, onClose }: { id: string | null; onClose: () => void }) {
  const { t, locale } = usePrefs();
  const m = useResource<Message>(id ? `/messages/${id}` : null, { events: ['message.state'] });
  return (
    <Modal open={!!id} onClose={onClose} title={t('msg.details')} wide>
      {m.data && (
        <div className="space-y-3">
          <p className="bidi rounded border border-line bg-panel2 p-2 text-[14px]" dir="auto">{m.data.text}</p>
          <dl className="kv">
            <dt>{t('msg.direction')}</dt><dd>{m.data.direction === 'in' ? t('msg.in') : t('msg.out')}</dd>
            <dt>{t('st.callsign')}</dt><dd><Ltr className="font-mono">{m.data.station_id}</Ltr></dd>
            <dt>{t('msg.state')}</dt><dd><StateChip state={m.data.state} held={m.data.held} /></dd>
            {(m.data.evidence as any)?.delivery && (<>
              <dt>{t('msg.receipt')}</dt>
              <dd data-testid="msg-receipt">
                {t(`delivery.${(m.data.evidence as any).delivery}` as any)}
                {(m.data.evidence as any).reliable?.tx ? ` · ${t('msg.receiptTx')} ${(m.data.evidence as any).reliable.tx}/${(m.data.evidence as any).reliable.max}` : ''}
                {(m.data.evidence as any).reliable?.wire_id ? <span className="num text-faint" dir="ltr"> · id {(m.data.evidence as any).reliable.wire_id}</span> : null}
              </dd></>)}
            <dt>{t('msg.origin')}</dt><dd><OriginBadge origin={m.data.origin} /></dd>
            {m.data.author && <><dt>{t('msg.author')}</dt><dd><bdi>{m.data.author}</bdi></dd></>}
            <dt>{t('msg.created')}</dt><dd>{fmtDateTime(m.data.created_at, locale)}</dd>
            {m.data.expires_at && <><dt>{t('msg.expires')}</dt><dd>{fmtDateTime(m.data.expires_at, locale)}</dd></>}
            <dt>{t('msg.attemptsL')}</dt><dd><Ltr>{m.data.attempts} / {m.data.max_attempts}</Ltr></dd>
            {m.data.rssi_dbm != null && <><dt>{t('st.signal')}</dt><dd><Ltr>{fmtDbm(m.data.rssi_dbm)} · SNR {fmtDb(m.data.snr_db)}</Ltr></dd></>}
          </dl>
          {m.data.history && m.data.history.length > 0 && (
            <div>
              <h3 className="mb-1 text-xs font-semibold text-muted">{t('msg.history')}</h3>
              <ol className="space-y-1 text-[13px]">
                {m.data.history.map((h, i) => (
                  <li key={i} className="flex items-center gap-2">
                    <span className="num w-20 shrink-0 text-faint">{fmtTime(h.at, locale)}</span>
                    <StateChip state={h.state} />
                    <span className="bidi min-w-0 truncate text-muted" dir="auto">{h.detail}</span>
                  </li>
                ))}
              </ol>
            </div>
          )}
          {Object.keys(m.data.evidence ?? {}).length > 0 && (
            <details className="text-xs"><summary className="cursor-pointer text-muted">{t('msg.evidence')}</summary>
              <pre className="mt-1 overflow-x-auto rounded bg-panel2 p-2 text-[11px] text-muted" dir="ltr">{JSON.stringify(m.data.evidence, null, 1)}</pre></details>
          )}
        </div>
      )}
    </Modal>
  );
}
