// SPDX-License-Identifier: MIT
import type { IconName } from './Icon';
import type { Key } from '../i18n/en';

export interface NavItem { to: string; icon: IconName; label: Key; simOnly?: boolean; hdOnly?: boolean }

export const NAV: NavItem[] = [
  { to: '/', icon: 'dashboard', label: 'nav.dashboard' },
  { to: '/map', icon: 'map', label: 'nav.map' },
  { to: '/messages', icon: 'messages', label: 'nav.messages' },
  { to: '/voice', icon: 'voice', label: 'nav.voice' },
  { to: '/data', icon: 'network', label: 'nav.dataonly' },
  { to: '/hddata', icon: 'queue', label: 'nav.hddata', hdOnly: true },
  { to: '/radio', icon: 'radio', label: 'nav.radio' },
  { to: '/stations', icon: 'stations', label: 'nav.stations' },
  { to: '/telegram', icon: 'telegram', label: 'nav.telegram' },
  { to: '/network', icon: 'network', label: 'nav.network' },
  { to: '/telemetry', icon: 'signal', label: 'nav.telemetry' },
  { to: '/diagnostics', icon: 'diagnostics', label: 'nav.diagnostics' },
  { to: '/settings', icon: 'settings', label: 'nav.settings' },
  { to: '/simulator', icon: 'sim', label: 'nav.simulator', simOnly: true },
];

export const MOBILE_TABS = ['/', '/map', '/messages', '/voice'];
