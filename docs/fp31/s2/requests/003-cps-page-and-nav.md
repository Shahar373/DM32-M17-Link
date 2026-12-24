<!-- SPDX-License-Identifier: MIT -->
# 003 (to S4): route and navigation entry for the Web CPS

- Files: `gateway/frontend/src/App.tsx`, `components/nav.ts`, `i18n/*`.
- Change: `<Route path="/cps" element={<GatewayCpsPage />} />` with
  `import GatewayCpsPage from './features/cps/GatewayCpsPage';`, a `NAV` entry `{ to: '/cps', icon: 'radio', label: 'nav.cps' }`
  and the key `nav.cps` (Hebrew: `תכנות מכשיר`).
- The page's own texts are Hebrew (`features/cps/he.ts`); it sets `dir="rtl"` on its own content only.
- Needs request 002, or the page shows that the service is unavailable.
- Contracts: C8, C15. Test: `npm run typecheck && npm run build`; open `/cps` as admin and as viewer.
