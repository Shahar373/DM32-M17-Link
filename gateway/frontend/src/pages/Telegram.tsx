// SPDX-License-Identifier: MIT
// Telegram bridge status. The API never returns the bot token and this page never asks for or shows one.
import { Fragment, useState } from 'react';
import { api } from '../api/client';
import { useResource, useTick } from '../api/live';
import type { SettingsResp, Telegram as T } from '../api/types';
import { usePrefs } from '../lib/prefs';
import { useAuth } from '../lib/auth';
import { ActionButton, Card, Chip, Dot, Empty, ErrorNote, Ltr, PageHeader, Segmented, Toggle, useAction } from '../components/ui';
import { svcTone, svcLabel } from '../components/StatusBar';
import { StateChip } from '../components/StateChip';
import { fmtAgo, fmtDateTime, fmtTime } from '../lib/format';

const OK_STATES = ['SENT', 'DISMISSED'];

export default function Telegram() {
  const { t, locale } = usePrefs();
  const { isAdmin } = useAuth();
  useTick(10000);
  const tg = useResource<T>('/telegram', { events: ['telegram.', 'message.', 'voice.', 'position.new'], debounce: 1500 });
  const settings = useResource<SettingsResp>('/settings');
  const run = useAction();
  const [filter, setFilter] = useState<'problems' | 'all'>('problems');
  const d = tg.data;
  const h = d?.health;
  const mock = h?.mode === 'mock' || h?.simulated;
  const outbox = (d?.outbox ?? []).filter((o) => filter === 'all' || !OK_STATES.includes(o.state));
  const statusNotif = settings.data?.config?.telegram?.status_notifications ?? d?.config.status_notifications;

  return (
    <div className="space-y-3">
      <PageHeader title={t('nav.telegram')} sub={t('tg.sub')}
        actions={h && <Chip tone={mock ? 'sim' : 'accent'} className="text-xs" >{mock ? t('tg.mockLong') : t('tg.live')}</Chip>} />
      <ErrorNote error={tg.error} />
      {d && (
        <>
          <div className="grid gap-3 lg:grid-cols-3">
            <Card title={t('tg.bot')}>
              <div className="mb-2 flex items-center gap-2 text-[15px] font-semibold"><Dot tone={svcTone(h?.state)} />{svcLabel(t, h?.state)}</div>
              <dl className="kv" data-testid="tg-health">
                <dt>{t('tg.botName')}</dt><dd><Ltr>{h?.bot ? `@${h.bot}` : '—'}</Ltr></dd>
                <dt>{t('tg.mode')}</dt><dd><Ltr>{d.config.mode}</Ltr></dd>
                <dt>{t('tg.enabled')}</dt><dd>{d.config.enabled ? t('c.yes') : t('c.no')}</dd>
                <dt>{t('tg.credential')}</dt><dd>{d.config.token_configured ? <Chip tone="ok">{t('tg.credSet')}</Chip> : <Chip tone="muted">{t('tg.credNone')}</Chip>}</dd>
                <dt>{t('radio.since')}</dt><dd>{fmtDateTime(h?.since, locale)}</dd>
                <dt>{t('tg.lastOk')}</dt><dd>{fmtAgo(h?.last_ok, t)}</dd>
                <dt>{t('radio.lastError')}</dt><dd className={h?.last_error ? 'text-bad' : 'text-faint'}><bdi>{h?.last_error || t('c.none')}</bdi></dd>
              </dl>
              <p className="mt-2 text-[11px] text-faint">{t('tg.tokenNote')}</p>
            </Card>
            <Card title={t('tg.access')}>
              <dl className="kv">
                <dt>{t('tg.admins')}</dt><dd><Ltr className="font-mono">{d.config.admin_users.join(', ') || '—'}</Ltr></dd>
                <dt>{t('tg.users')}</dt><dd><Ltr className="font-mono">{d.config.allowed_users.join(', ') || '—'}</Ltr></dd>
                <dt>{t('tg.rate')}</dt><dd><Ltr>{d.config.rate_limit_per_min}/min</Ltr></dd>
              </dl>
              <div className="mt-3 border-t border-line pt-3">
                <Toggle checked={!!statusNotif} disabled={!isAdmin} title={isAdmin ? undefined : t('auth.adminOnly')} label={t('tg.statusNotif')}
                  onChange={(v) => run(() => api.post('/settings', { telegram_status_notifications: v }).then(() => { settings.reload(); tg.reload(); }), 'st.saved')} />
              </div>
            </Card>
            <Card title={t('tg.counters')}>
              <dl className="kv">
                {Object.entries(h?.counters ?? {}).map(([k, v]) => <Fragment key={k}><dt><Ltr>{k}</Ltr></dt><dd>{v}</dd></Fragment>)}
                {Object.entries(h?.outbox ?? {}).map(([k, v]) => <Fragment key={'o' + k}><dt>{t('tg.outbox')} <Ltr>{k}</Ltr></dt><dd>{v}</dd></Fragment>)}
              </dl>
            </Card>
          </div>

          <Card title={t('tg.routes')} bodyClass="px-0 pb-1">
            {d.config.routes.length === 0 ? <Empty>{t('tg.noRoutes')}</Empty> : (
              <div className="overflow-x-auto"><table className="tbl">
                <thead><tr><th>{t('tg.chat')}</th><th>{t('st.callsign')}</th><th>{t('tg.fwdText')}</th><th>{t('tg.fwdVoice')}</th><th>{t('tg.fwdLoc')}</th><th>{t('tg.fwdFiles')}</th><th>{t('tg.fwdTele')}</th><th>{t('tg.mayWrite')}</th><th>{t('tg.alsoStations')}</th></tr></thead>
                <tbody>{d.config.routes.map((r, i) => (
                  <tr key={i}><td><Ltr className="font-mono">{r.chat_id}</Ltr></td><td><Ltr className="font-mono">{r.station}</Ltr></td>
                    <td>{yes(r.forward_text, t)}</td><td>{yes(r.forward_voice, t)}</td><td>{yes(r.forward_location, t)}</td><td>{yes(!!r.forward_files, t)}</td><td>{yes(!!r.forward_telemetry, t)}</td>
                    <td>{r.send_stations?.length ? <Ltr className="font-mono">{r.send_stations.join(', ')}</Ltr> : t('c.all')}</td>
                    <td><Ltr className="font-mono">{r.stations.join(', ') || '—'}</Ltr></td></tr>
                ))}</tbody>
              </table></div>
            )}
          </Card>

          <Card title={t('tg.liveLocation')} actions={d.live_location && <Chip tone={d.live_location.enabled ? 'ok' : 'idle'}>{d.live_location.enabled ? t('c.on') : t('c.off')}</Chip>} bodyClass="px-0 pb-1">
            {d.live_location && (
              <p className="px-3 pb-2 text-[12px] text-muted"><Ltr>{Object.entries(d.live_location.counters).map(([k, v]) => `${k} ${v}`).join(' · ')}</Ltr></p>
            )}
            {d.live_entries.length === 0 ? <Empty>{t('tg.noLive')}</Empty> : (
              <div className="overflow-x-auto"><table className="tbl" data-testid="live-entries">
                <thead><tr><th>{t('st.callsign')}</th><th>{t('tg.chat')}</th><th>{t('msg.state')}</th><th>{t('tg.started')}</th><th>{t('tg.lastEdit')}</th><th>{t('msg.expires')}</th></tr></thead>
                <tbody>{d.live_entries.map((e) => (
                  <tr key={`${e.station_id}-${e.chat_id}`}><td><Ltr className="font-mono">{e.station_id}</Ltr></td><td><Ltr className="font-mono">{e.chat_id}</Ltr></td>
                    <td><Chip tone={e.state === 'live' ? 'ok' : e.state === 'error' ? 'bad' : 'idle'}>{e.state}</Chip>{e.error && <bdi className="ms-1 text-bad">{e.error}</bdi>}</td>
                    <td className="num">{fmtTime(e.started_at, locale)}</td><td className="num">{fmtAgo(e.last_edit_at, t)}</td><td className="num">{fmtDateTime(e.expires_at, locale)}</td></tr>
                ))}</tbody>
              </table></div>
            )}
          </Card>

          <Card title={t('tg.outbox')} actions={<Segmented value={filter} onChange={setFilter} options={[{ value: 'problems', label: t('tg.problems') }, { value: 'all', label: t('c.all') }]} />} bodyClass="px-0 pb-1">
            {outbox.length === 0 ? <Empty>{filter === 'problems' ? t('tg.noProblems') : t('tg.outboxEmpty')}</Empty> : (
              <div className="overflow-x-auto"><table className="tbl" data-testid="outbox">
                <thead><tr><th>{t('msg.created')}</th><th>{t('radio.kind')}</th><th>{t('tg.chat')}</th><th>{t('msg.state')}</th><th>{t('msg.attemptsL')}</th><th>{t('tg.error')}</th><th /></tr></thead>
                <tbody>{outbox.map((o) => (
                  <tr key={o.id} data-state={o.state}>
                    <td className="num whitespace-nowrap">{fmtTime(o.created_at, locale)}</td><td>{o.kind}</td><td><Ltr className="font-mono">{o.chat_id}</Ltr></td>
                    <td><StateChip state={o.state} /></td><td className="num">{o.attempts}</td>
                    <td className="max-w-[16rem] truncate text-bad"><bdi>{o.error}</bdi></td>
                    <td className="whitespace-nowrap text-end">{!OK_STATES.includes(o.state) && <span className="inline-flex gap-1">
                      <ActionButton className="btn-sm" onClick={() => run(() => api.post(`/telegram/outbox/${o.id}/retry`).then(tg.reload), 'msg.retried')}>{t('msg.retry')}</ActionButton>
                      <ActionButton className="btn-sm" onClick={() => run(() => api.post(`/telegram/outbox/${o.id}/dismiss`).then(tg.reload), 'tg.dismissed')}>{t('tg.dismiss')}</ActionButton>
                    </span>}</td>
                  </tr>
                ))}</tbody>
              </table></div>
            )}
          </Card>
        </>
      )}
    </div>
  );
}

function yes(v: boolean, t: (k: 'c.yes' | 'c.no') => string) {
  return v ? <span className="text-ok">{t('c.yes')}</span> : <span className="text-faint">{t('c.no')}</span>;
}
