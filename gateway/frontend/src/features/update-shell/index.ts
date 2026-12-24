// SPDX-License-Identifier: MIT
// Registers the page in features/update/ (another session's) when this build has it.
import { lazy, type ComponentType } from 'react';
import type { FeatureModule } from '../types';

const load = Object.values(import.meta.glob<{ default: ComponentType }>('../update/UpdatePage.tsx'))[0];

const feature: FeatureModule | null = load ? {
  id: 'update',
  requires: 'update',
  catalog: { he: { nav: 'עדכון קושחה' }, en: { nav: 'Firmware update' } },
  routes: [{ path: '/update', component: lazy(load) }],
  nav: [{ to: '/update', icon: 'upload', label: 'nav' }],
} : null;

export default feature;
