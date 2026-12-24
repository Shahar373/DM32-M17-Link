// SPDX-License-Identifier: MIT
// The feature module the gateway's web app finds by itself (docs/fp31/s4/EXTENSION_POINTS.md). Declared structurally:
// the shell's FeatureModule type lives in S4's features/types.ts and checks it at the registry.
import LabPage from './LabPage';
import { HE } from './he';

export default {
  id: 'lab',
  requires: 'lab',
  catalog: { he: { 'lab.nav': HE.title } },
  routes: [{ path: '/lab', component: LabPage }],
  nav: [{ to: '/lab', icon: 'signal' as const, label: 'lab.nav' }],
};
