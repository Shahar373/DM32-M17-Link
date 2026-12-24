// SPDX-License-Identifier: MIT
// Registers the page in features/cps/ (another session's) when this build has it.
import { lazy, type ComponentType } from 'react';
import type { FeatureModule } from '../types';

const load = Object.values(import.meta.glob<{ default: ComponentType }>('../cps/GatewayCpsPage.tsx'))[0];

const feature: FeatureModule | null = load ? {
  id: 'cps',
  requires: 'cps',
  catalog: { he: { nav: 'תכנות מכשיר' }, en: { nav: 'Radio programming' } },
  routes: [{ path: '/cps', component: lazy(load) }],
  nav: [{ to: '/cps', icon: 'cpu', label: 'nav' }],
} : null;

export default feature;
