// SPDX-License-Identifier: MIT
// Shell: status bar on top, sidebar on desktop, bottom tab bar + "more" sheet on mobile.
import { useEffect, useState, type ReactNode } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import { useLive } from '../api/live';
import { useAuth } from '../lib/auth';
import { usePrefs } from '../lib/prefs';
import { cls } from '../lib/format';
import { Icon } from './Icon';
import { NAV, MOBILE_TABS } from './nav';
import { StatusBar } from './StatusBar';
import { HeldBanner } from './HeldBanner';
import { AutonomyBanner } from './Autonomy';
import { SimBadge } from './ui';
import { FEATURES } from '../features/registry';
import { moduleAvailable, useFeatures } from '../features/hooks';

/** The core menu and the features' entries, each with its text. Features go before "settings". */
function useNavItems() {
  const { status } = useLive();
  const { t, lang, level } = usePrefs();
  const daily = level === 'normal';
  const { features } = useFeatures();
  const sim = !!status?.radio.simulated;
  const core = NAV.filter((n) => (!n.simOnly || sim) && (!n.hdOnly || !!status?.hddata?.enabled) && (!daily || !!n.daily))
    .map((n) => ({ to: n.to, icon: n.icon, simOnly: !!n.simOnly, text: t(daily ? n.daily! : n.label) }));
  const extra = FEATURES.filter((f) => moduleAvailable(features, f.requires)).flatMap((f) => (f.nav ?? [])
    .filter((n) => (!n.simOnly || sim) && (!daily || !!n.normal))
    .map((n) => ({ to: n.to, icon: n.icon, simOnly: !!n.simOnly, text: f.catalog[lang]?.[n.label] ?? f.catalog.he[n.label] })));
  const at = core.findIndex((n) => n.to === '/settings');
  return [...core.slice(0, at), ...extra, ...core.slice(at)];
}

function Sidebar() {
  const { t } = usePrefs();
  const items = useNavItems();
  const { me, logout } = useAuth();
  const { status } = useLive();
  return (
    <nav className="sticky top-0 hidden h-screen w-52 shrink-0 flex-col border-e border-line bg-panel2 md:flex" aria-label={t('nav.main')} data-testid="sidebar">
      <div className="flex h-11 items-center gap-2 border-b border-line px-3">
        <img src="/icons/icon.svg" alt="" width={24} height={24} className="rounded" />
        <div className="min-w-0 leading-tight">
          <div className="truncate text-[13px] font-semibold">M17Link Gateway</div>
          <div className="truncate font-mono text-[10px] text-faint" dir="ltr">{status?.gateway.callsign ?? ''} {status ? `v${status.gateway.version}` : ''}</div>
        </div>
      </div>
      <ul className="flex-1 space-y-0.5 overflow-y-auto p-2">
        {items.map((n) => (
          <li key={n.to}>
            <NavLink to={n.to} end={n.to === '/'} data-testid={`nav-${n.to.slice(1) || 'dashboard'}`}
              className={({ isActive }) => cls('flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-[13px]',
                isActive ? 'bg-accent/15 text-accent' : 'text-muted hover:bg-raised hover:text-fg')}>
              <Icon name={n.icon} size={17} />
              <span className="flex-1 truncate">{n.text}</span>
              {n.simOnly && <SimBadge small />}
            </NavLink>
          </li>
        ))}
      </ul>
      {me && (
        <div className="border-t border-line p-2 text-[11px] text-faint">
          <div className="flex items-center gap-2 px-1">
            <span className="min-w-0 flex-1 truncate"><bdi>{me.name}</bdi> · {t(me.role === 'admin' ? 'auth.admin' : 'auth.viewer')}</span>
            {me.auth_required && <button className="btn btn-ghost btn-sm" onClick={() => logout()} title={t('auth.logout')} aria-label={t('auth.logout')}><Icon name="logout" size={14} flip /></button>}
          </div>
        </div>
      )}
    </nav>
  );
}

function BottomNav() {
  const { t } = usePrefs();
  const items = useNavItems();
  const [more, setMore] = useState(false);
  const loc = useLocation();
  useEffect(() => setMore(false), [loc.pathname]);
  const fits = items.length <= 5;
  const tabs = fits ? items : items.filter((n) => MOBILE_TABS.includes(n.to));
  const rest = fits ? [] : items.filter((n) => !MOBILE_TABS.includes(n.to));
  const moreActive = rest.some((n) => loc.pathname.startsWith(n.to));
  return (
    <>
      <nav className="safe-bottom fixed inset-x-0 bottom-0 z-[1100] border-t border-line bg-panel2/95 backdrop-blur md:hidden" aria-label={t('nav.main')} data-testid="bottom-nav">
        <ul className="grid" style={{ gridTemplateColumns: `repeat(${tabs.length + (fits ? 0 : 1)}, minmax(0, 1fr))` }}>
          {tabs.map((n) => (
            <li key={n.to}>
              <NavLink to={n.to} end={n.to === '/'} className={({ isActive }) => cls('flex h-14 flex-col items-center justify-center gap-0.5 text-[10.5px]',
                isActive ? 'text-accent' : 'text-muted')}>
                <Icon name={n.icon} size={20} />
                <span className="max-w-full truncate px-1">{n.text}</span>
              </NavLink>
            </li>
          ))}
          {!fits && <li>
            <button onClick={() => setMore(true)} data-testid="nav-more" aria-expanded={more}
              className={cls('flex h-14 w-full flex-col items-center justify-center gap-0.5 text-[10.5px]', moreActive || more ? 'text-accent' : 'text-muted')}>
              <Icon name="more" size={20} strokeWidth={3} />
              <span>{t('nav.more')}</span>
            </button>
          </li>}
        </ul>
      </nav>
      {more && (
        <div className="fixed inset-0 z-[1200] bg-black/55 md:hidden" onClick={() => setMore(false)}>
          <div className="safe-bottom absolute inset-x-0 bottom-0 rounded-t-xl border-t border-line bg-panel p-3" onClick={(e) => e.stopPropagation()}
            role="dialog" aria-label={t('nav.more')} data-testid="more-sheet">
            <div className="mx-auto mb-3 h-1 w-10 rounded-full bg-line" />
            <ul className="grid grid-cols-3 gap-2">
              {rest.map((n) => (
                <li key={n.to}>
                  <NavLink to={n.to} className={({ isActive }) => cls('flex flex-col items-center gap-1 rounded-lg border px-2 py-3 text-xs',
                    isActive ? 'border-accent/50 bg-accent/10 text-accent' : 'border-line bg-raised text-fg')}>
                    <Icon name={n.icon} size={20} />
                    <span className="max-w-full truncate">{n.text}</span>
                  </NavLink>
                </li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </>
  );
}

/** The browser lost the gateway: everything on screen is old, and says from when. */
function OfflineBanner() {
  const { t, locale } = usePrefs();
  const lv = useLive();
  if (lv.conn === 'open' || !lv.lastEventAt) return null;
  return <p role="alert" className="border-b border-bad/40 bg-bad/10 px-3 py-1.5 text-xs font-medium text-bad" data-testid="offline-banner">
    {t('cc.offline', { t: new Date(lv.lastEventAt).toLocaleTimeString(locale, { hour12: false }) })}</p>;
}

export function Layout({ children }: { children: ReactNode }) {
  const rxOnly = !!useLive().status?.radio.rx_only;
  const { t } = usePrefs();
  const loc = useLocation();
  const full = loc.pathname === '/map';
  return (
    <div className="flex min-h-full">
      <Sidebar />
      <div className="flex min-w-0 flex-1 flex-col">
        <StatusBar />
        <OfflineBanner />
        <AutonomyBanner />
        <HeldBanner />
        {rxOnly && <p className="border-b border-warn/40 bg-warn/10 px-3 py-1.5 text-xs text-warn" data-testid="rx-only-banner">{t('rxo.banner')}</p>}
        <main className={cls('min-w-0 flex-1', full ? 'flex flex-col' : 'px-3 pb-24 pt-3 md:px-5 md:pb-8 md:pt-4')} id="main">
          {children}
        </main>
      </div>
      <BottomNav />
    </div>
  );
}
