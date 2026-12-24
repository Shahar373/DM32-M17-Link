// SPDX-License-Identifier: MIT
// Registers the page in features/lab/ (another session's) when this build has it.
import { lazy, type ComponentType } from 'react';
import type { FeatureModule } from '../types';

const load = Object.values(import.meta.glob<{ default: ComponentType }>('../lab/index.tsx'))[0];

const feature: FeatureModule | null = load ? {
  id: 'lab',
  requires: 'lab',
  catalog: { he: { nav: 'מעבדת RF ומפה' }, en: { nav: 'RF lab and map' } },
  routes: [{ path: '/lab', component: lazy(load) }],
  nav: [{ to: '/lab', icon: 'signal', label: 'nav' }],
} : null;

export default feature;
