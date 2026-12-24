// SPDX-License-Identifier: MIT
// Registers the page in features/cps/ (another session's) when this build has it.
import { lazy, type ComponentType } from 'react';
import type { FeatureModule } from '../types';

// The folder may bring its own module (features/cps/index); then that one is used and this entry stands back.
const own = Object.keys(import.meta.glob('../cps/index.{ts,tsx}')).length > 0;
const load = own ? undefined : Object.values(import.meta.glob<{ default: ComponentType }>('../cps/GatewayCpsPage.tsx'))[0];

const feature: FeatureModule | null = load ? {
  id: 'cps',
  requires: 'cps',
  catalog: { he: { nav: 'תכנות מכשיר' }, en: { nav: 'Radio programming' } },
  routes: [{ path: '/cps', component: lazy(load) }],
  nav: [{ to: '/cps', icon: 'cpu', label: 'nav' }],
} : null;

export default feature;
