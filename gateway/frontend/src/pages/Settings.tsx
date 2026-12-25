// SPDX-License-Identifier: MIT
import { Fragment, useEffect, useRef, useState } from 'react';
import { api, API } from '../api/client';
import { live, useResource } from '../api/live';
import type { SettingsResp } from '../api/types';
import { usePrefs, type Lang, type Level, type Theme } from '../lib/prefs';
import { useAuth } from '../lib/auth';
import { ActionButton, Card, Confirm, ErrorNote, Ltr, PageHeader, Segmented, Toggle, useAction, useToast } from '../components/ui';
import { Icon } from '../components/Icon';
import { fmtFreq, utf8Bytes } from '../lib/format';

export default function Settings() {
  const { t, lang, setLang, theme, setTheme, level, setLevel } = usePrefs();
  const { me, isAdmin, logout } = useAuth();
  const s = useResource<SettingsResp>('/settings', { events: ['status'], debounce: 3000 });
  const run = useAction();
  const toast = useToast();
  const cfg = s.data?.config;
  const sharing = s.data?.runtime.location_sharing ?? false;
  const [confirmShare, setConfirmShare] = useState(false);
  const [quick, setQuick] = useState<string[]>([]);
  const [dirty, setDirty] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);
  useEffect(() => { if (cfg && !dirty) setQuick(cfg.messaging?.quick_messages ?? []); }, [cfg, dirty]);

  const setSharing = (v: boolean) => run(() => api.post('/settings', { location_sharing: v }).then(() => { s.reload(); live.refreshStatus(); }), 'st.saved');

  async function restore(f: File) {
    let body: unknown;
    try { body = JSON.parse(await f.text()); } catch { toast('bad', t('set.badBackup')); return; }
    const r = await run(() => api.post<{ stations: number }>('/settings/restore', body));
    if (r) { toast('ok', t('set.restored', { n: r.stations })); s.reload(); }
  }

  const ret = cfg?.retention ?? {};
  const radio = cfg?.radio ?? {};
  return (
    <div className="space-y-3">
      <PageHeader title={t('nav.settings')} />
      <ErrorNote error={s.error} />
      <div className="grid gap-3 lg:grid-cols-2">
        <Card title={t('set.display')}>
          <div className="space-y-3">
            <div className="flex flex-wrap items-center gap-3" data-testid="view-level"><span className="w-28 text-[13px] text-muted">{t('set.level')}</span>
              <Segmented<Level> value={level} onChange={setLevel} label={t('set.level')} options={[{ value: 'normal', label: t('set.levelNormal') }, { value: 'advanced', label: t('set.levelAdvanced') }]} /></div>
            {level === 'advanced' && <div className="flex flex-wrap items-center gap-3"><span className="w-28 text-[13px] text-muted">{t('set.language')}</span>
              <Segmented<Lang> value={lang} onChange={setLang} label={t('set.language')} options={[{ value: 'en', label: 'English' }, { value: 'he', label: 'עברית' }]} /></div>}
            <div className="flex flex-wrap items-center gap-3"><span className="w-28 text-[13px] text-muted">{t('set.theme')}</span>
              <Segmented<Theme> value={theme} onChange={setTheme} label={t('set.theme')} options={[{ value: 'dark', label: t('set.dark') }, { value: 'night', label: t('set.night') }]} /></div>
            <p className="text-[11px] text-faint">{t('set.localNote')}</p>
          </div>
        </Card>

        <Card title={t('set.location')}>
          <Toggle checked={sharing} disabled={!isAdmin || !s.data} title={isAdmin ? undefined : t('auth.adminOnly')} label={t('set.shareLabel')}
            onChange={(v) => (v ? setConfirmShare(true) : setSharing(false))} id="share-toggle" />
          <p className="mt-2 rounded border border-warn/40 bg-warn/10 p-2 text-xs text-warn">{t('set.privacy')}</p>
        </Card>

        <Card title={t('set.quick')} actions={<span className="text-[11px] text-faint">{quick.length}/20</span>}>
          <ul className="space-y-1.5" data-testid="quick-editor">
            {quick.map((q, i) => (
              <li key={i} className="flex items-center gap-1.5">
                <input className="input bidi" dir="auto" value={q} maxLength={120} disabled={!isAdmin}
                  onChange={(e) => { setDirty(true); setQuick((x) => x.map((y, j) => (j === i ? e.target.value : y))); }} aria-label={`${t('set.quick')} ${i + 1}`} />
                <span className="num w-10 shrink-0 text-end text-[10px] text-faint" dir="ltr">{utf8Bytes(q)}B</span>
                <button className="btn btn-ghost btn-sm" disabled={!isAdmin || i === 0} onClick={() => { setDirty(true); setQuick((x) => { const y = [...x]; [y[i - 1], y[i]] = [y[i], y[i - 1]]; return y; }); }} aria-label={t('set.moveUp')}>↑</button>
                <button className="btn btn-ghost btn-sm" disabled={!isAdmin} onClick={() => { setDirty(true); setQuick((x) => x.filter((_, j) => j !== i)); }} aria-label={t('c.remove')}><Icon name="x" size={13} /></button>
              </li>
            ))}
          </ul>
          <div className="mt-2 flex gap-2">
            <button className="btn btn-sm" disabled={!isAdmin || quick.length >= 20} onClick={() => { setDirty(true); setQuick((x) => [...x, '']); }}>{t('c.add')}</button>
            <ActionButton className="btn-sm btn-primary" disabled={!dirty} onClick={() => run(() => api.post('/settings', { quick_messages: quick.filter((q) => q.trim()) }).then(() => { setDirty(false); s.reload(); }), 'st.saved')}>{t('c.save')}</ActionButton>
            {dirty && <button className="btn btn-sm" onClick={() => { setDirty(false); setQuick(cfg?.messaging?.quick_messages ?? []); }}>{t('c.cancel')}</button>}
          </div>
          <p className="mt-2 text-[11px] text-faint">{t('set.quickNote')}</p>
        </Card>

        <Card title={t('set.backup')}>
          <p className="mb-2 text-[13px] text-muted">{t('set.backupNote')}</p>
          <div className="flex flex-wrap gap-2">
            {isAdmin ? <a className="btn btn-sm" href={`${API}/settings/backup`} download="m17link-gateway-backup.json" data-testid="backup"><Icon name="download" size={14} />{t('set.download')}</a>
              : <button className="btn btn-sm" disabled title={t('auth.adminOnly')}><Icon name="download" size={14} />{t('set.download')}</button>}
            <ActionButton className="btn-sm" onClick={() => fileRef.current?.click()}><Icon name="upload" size={14} />{t('set.restore')}</ActionButton>
            <input ref={fileRef} type="file" accept="application/json,.json" className="hidden" data-testid="restore-file"
              onChange={(e) => { const f = e.target.files?.[0]; if (f) restore(f); e.target.value = ''; }} />
          </div>
        </Card>

        <Card title={t('set.retention')}>
          <dl className="kv">
            {Object.entries(ret).map(([k, v]) => <Fragment key={k}><dt>{t(`ret.${k}` as never) === `ret.${k}` ? k : t(`ret.${k}` as never)}</dt><dd><Ltr>{String(v)}</Ltr></dd></Fragment>)}
          </dl>
          <p className="mt-2 text-[11px] text-faint">{t('set.readOnly')}</p>
        </Card>

        <Card title={t('set.radioProfile')}>
          <dl className="kv">
            <dt>{t('radio.backend')}</dt><dd><Ltr className="font-mono">{radio.backend ?? '—'}</Ltr></dd>
            <dt>{t('radio.frequency')}</dt><dd><Ltr>{fmtFreq(radio.frequency_hz)}</Ltr></dd>
            <dt>CAN</dt><dd><Ltr>{radio.can ?? '—'}</Ltr></dd>
            <dt>{t('radio.txEnabled')}</dt><dd>{radio.tx_enabled ? t('c.yes') : t('c.no')}</dd>
            {['arm_timeout_s', 'max_tx_seconds', 'max_voice_tx_seconds', 'min_tx_gap_s', 'max_tx_per_hour', 'channel_clear_timeout_s'].map((k) => (
              <Fragment key={k}><dt><Ltr>{k}</Ltr></dt><dd><Ltr>{radio[k] ?? '—'}</Ltr></dd></Fragment>
            ))}
            <dt><Ltr>max_text_bytes</Ltr></dt><dd><Ltr>{cfg?.messaging?.max_text_bytes ?? '—'}</Ltr></dd>
          </dl>
          <p className="mt-2 text-[11px] text-faint">{t('set.readOnly')}</p>
        </Card>

        {me?.auth_required && (
          <Card title={t('set.session')}>
            <p className="text-[13px]">{t('set.signedIn', { n: me.name, r: t(me.role === 'admin' ? 'auth.admin' : 'auth.viewer') })}</p>
            <button className="btn btn-sm mt-2" onClick={() => logout()}><Icon name="logout" size={14} flip />{t('auth.logout')}</button>
          </Card>
        )}
      </div>
      <Confirm open={confirmShare} title={t('set.shareTitle')} confirmLabel={t('set.enable')} danger
        body={<p>{t('set.privacy')}</p>} onCancel={() => setConfirmShare(false)} onConfirm={() => { setConfirmShare(false); setSharing(true); }} />
    </div>
  );
}
