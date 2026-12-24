// SPDX-License-Identifier: MIT
// Finds the features at build time (features/<area>/index.ts or .tsx) and checks them. A module that does not follow the
// rules in types.ts is left out, with a warning in the console; the application runs without it.
import type { FeatureModule } from './types';

// features/lab/index.tsx is a page, not a module: lab-shell registers it and loads it on demand. A default export of
// null means "the page this entry is for is not part of this build".
const found = import.meta.glob<{ default?: FeatureModule | null }>(['./*/index.{ts,tsx}', '!./lab/index.tsx'], { eager: true });

export function accept(entries: [string, FeatureModule | undefined][]): FeatureModule[] {
  const out: FeatureModule[] = [];
  for (const [file, f] of [...entries].sort(([a], [b]) => a.localeCompare(b))) {
    const own = (p: string) => p === `/${f?.id}` || p.startsWith(`/${f?.id}/`);
    const problem = !f ? 'no default export'
      : !/^[a-z][a-z0-9-]*$/.test(f.id) ? 'bad id'
      : out.some((o) => o.id === f.id) ? 'the id is taken'
      : !f.catalog?.he ? 'no Hebrew catalog'
      : !f.routes?.every((r) => own(r.path)) ? 'a route outside /<id>'
      : !(f.nav ?? []).every((n) => own(n.to) && n.label in f.catalog.he) ? 'a menu entry outside /<id> or without Hebrew text'
      : '';
    if (problem) console.warn(`feature ${file}: ${problem}`);
    else out.push(f!);
  }
  return out;
}

export const FEATURES: FeatureModule[] = accept(Object.entries(found)
  .filter(([, m]) => m.default !== null).map(([file, m]) => [file, m.default ?? undefined]));
