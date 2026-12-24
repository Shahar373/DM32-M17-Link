// SPDX-License-Identifier: MIT
// Registration of the update page. The application shell finds this file by itself (docs/fp31/s4/EXTENSION_POINTS.md);
// without that shell it is simply unused. No type is imported from the shell, so this folder also builds without it.
import { lazy } from 'react';

export default {
  id: 'update',
  requires: 'update',
  catalog: { he: { nav: 'עדכון קושחה' }, en: { nav: 'Firmware update' } },
  routes: [{ path: '/update', component: lazy(() => import('./UpdatePage')) }],
  nav: [{ to: '/update', icon: 'upload' as const, label: 'nav' }],
};
