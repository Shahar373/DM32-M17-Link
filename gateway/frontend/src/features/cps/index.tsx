// SPDX-License-Identifier: MIT
// Session 4's feature registry finds this file (docs/fp31/s4/EXTENSION_POINTS.md, `FeatureModule`). No type is
// imported from it, so that this branch builds without Session 4's code.
import { lazy } from 'react';

export default {
  id: 'cps',
  requires: 'cps',
  catalog: { he: { nav: 'תכנות מכשיר' }, en: { nav: 'Radio CPS' } },
  routes: [{ path: '/cps', component: lazy(() => import('./GatewayCpsPage')) }],
  nav: [{ to: '/cps', icon: 'radio' as const, label: 'nav' }],
};
