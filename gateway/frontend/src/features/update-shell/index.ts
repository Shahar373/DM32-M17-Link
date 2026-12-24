// SPDX-License-Identifier: MIT
// Registers the page in features/update/ (another session's) when this build has it.
import { lazy, type ComponentType } from 'react';
import type { FeatureModule } from '../types';

// The folder may bring its own module (features/update/index); then that one is used and this entry stands back.
const own = Object.keys(import.meta.glob('../update/index.{ts,tsx}')).length > 0;
const load = own ? undefined : Object.values(import.meta.glob<{ default: ComponentType }>('../update/UpdatePage.tsx'))[0];

const feature: FeatureModule | null = load ? {
  id: 'update',
  requires: 'update',
  catalog: { he: { nav: 'עדכון קושחה' }, en: { nav: 'Firmware update' } },
  routes: [{ path: '/update', component: lazy(load) }],
  nav: [{ to: '/update', icon: 'upload', label: 'nav' }],
} : null;

export default feature;
