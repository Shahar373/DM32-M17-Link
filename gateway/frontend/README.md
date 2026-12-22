# M17Link Gateway web application

The browser UI of the vehicle gateway (`gateway/vgw`, package `m17link_vgw`): React 18 + TypeScript + Vite +
Tailwind CSS 3, Leaflet for maps. The gateway serves the built files (`dist/`) at `/`; the API is `/api/v1`, the
WebSocket `/api/v1/ws`, offline map tiles `/tiles/...`. What the pages show and claim:
[`../docs/CONTROL_CENTER.md`](../docs/CONTROL_CENTER.md).

Everything is bundled: no CDN, no web fonts (system font stack). Online map tiles are used only if the gateway offers
a source and the operator picks it (the gateway offers none today). The app works in a vehicle without Internet.

## Build

```bash
gateway/scripts/build_frontend.sh        # npm ci && npm run typecheck && npm run build  ->  gateway/frontend/dist
```

Node 20+ (tested with 22). `npm run typecheck` is `tsc --noEmit`.

## Develop

```bash
# 1. a simulated gateway (no radio, no RF, mock Telegram, no auth, loopback only)
python -m m17link_vgw sim --port 8480 --data /tmp/vgw-sim --time-scale 5      # add --auth to require login
# 2. the dev server; /api (incl. the WebSocket) and /tiles are proxied to 127.0.0.1:8480
cd gateway/frontend && npm install && npm run dev                             # M17GW_API=http://host:port to change
```

`m17link_station_map` must be importable for offline maps (`PYTHONPATH=station_map` from the repository root when it
is not installed); without it the map shows markers only.

## Test

```bash
gateway/tests/browser/run.sh                    # builds if needed, starts a sim backend on a free port, runs the tests
ONLY=map gateway/tests/browser/run.sh           # a subset (regex on the test name)
node gateway/tests/browser/screenshots.mjs      # regenerates gateway/docs/screenshots/*.png (takes ~2 min)
```

The tests use the pre-installed Playwright (`require('playwright')`, Chromium) with plain Node, no test runner. They
start a second backend with `--auth` for the login test.

## Structure

```
src/
  main.tsx, App.tsx          providers, routes (code-split per page), service-worker registration
  api/client.ts              fetch wrapper: same-origin cookie, X-CSRF-Token on state changes, {error, detail} errors
  api/live.ts                the one WebSocket (status, activity, event fan-out, ?since= resume, backoff),
                             useResource (GET + refetch on events), useEvents, useTick
  api/types.ts               response shapes
  lib/auth.tsx               /auth/me, login, logout, role
  lib/prefs.tsx              language + theme (localStorage), <html lang dir data-theme>, t()
  lib/format.ts              units, ages, times; missing values become "—", never an invented number
  lib/station.ts             last heard, position, device GPS and telemetry freshness as separate states
  i18n/en.ts, i18n/he.ts     all UI strings (he.ts must have every key of en.ts: enforced by the type checker)
  components/                status bar, layout (sidebar / bottom tabs + "more" sheet), Leaflet map, charts (SVG),
                             state chips, station widgets, UI primitives
  pages/                     Dashboard, MapPage, Messages, Voice, Radio, Stations, StationDetail, TelemetryPage,
                             TelemetryDiagnostics, Telegram, Network, Diagnostics, Settings, Simulator
public/                      manifest.webmanifest, sw.js (app shell only), icons
```

## Rules the UI follows

- **Simulation is labelled.** A SIMULATION badge sits in the status bar whenever `status.radio.simulated`; simulated
  messages, voice and positions carry a SIM chip; mock Telegram is labelled.
- **No invented data.** Missing values show "—". A station with no position (`status: "missing"`) gets no map
  marker and reads "No fix"; stale and lost fixes are amber / red and show their age; there is never a 0,0.
- **No delivery claims.** Message states are shown as the API gives them. `TRANSMITTED` reads "Transmitted (no
  receipt)" / "שודר (ללא אישור קבלה)".
- **Capabilities decide controls.** The Radio page renders a control only when the backend reports the capability.
  The backend kind is read-only: switching simulation -> hardware needs the configuration file and a restart.
  Arming TX asks for confirmation and warns explicitly when the radio is physical.
- **Viewer role.** Admin-only controls are disabled with the tooltip "Requires the administrator role".
- **Secrets.** The bot token is never requested or shown; the login token goes into an HttpOnly cookie, never into
  localStorage.
- **Service worker.** Caches only the app shell (index.html, hashed assets, icons, manifest). API responses, the
  WebSocket, tiles and audio are never cached. It registers only in a secure context (https or localhost).

## i18n and RTL

- English and Hebrew. Switching sets `<html lang dir>`; the choice is kept in `localStorage` (`m17gw.lang`,
  `m17gw.theme`).
- Layout uses logical properties only (`ms-/me-/ps-/pe-/start-/end-`, `text-start/end`, `border-s/e`), so the whole
  app mirrors. Directional icons (back, send, arrows) get `flip` and mirror in RTL.
- User text (messages, notes, alerts, event messages) is rendered with `dir="auto"` and `unicode-bidi: plaintext`
  (class `bidi`), so mixed Hebrew/English lines resolve their own direction.
- Callsigns, frequencies, coordinates and numbers with units are LTR islands (`<Ltr>` = `<bdi dir="ltr">`);
  statistic values are `<bdi>` so "4.1 MB" stays in order inside Hebrew.
- Add a string: add the key to `i18n/en.ts` and `i18n/he.ts` (the build fails if Hebrew misses a key). Radio terms
  (M17, Codec 2, TX/RX, RSSI/SNR) stay Latin in Hebrew.

## Themes

`dark` (default, navy/charcoal with cyan/teal accents) and `night` (dimmed, lower contrast, for a dark cabin).
Colours are CSS variables (`src/index.css`) mapped into Tailwind (`bg-panel`, `text-ok`, ...). Status colours: ok
green, warn amber, error red, info cyan, simulation violet.
