# Station map — design (Phase 13)

Status: **design only**, not implemented. Depends on `GPS_ARCHITECTURE.md`. No real location data in the repository.

## Purpose

Show the operator, in Studio, which stations were heard and roughly where they said they were, from positions those
stations chose to send (VD LOCATION). It never asks a station for a position and never shows a position that was not
received over the air or entered by the operator.

## Privacy rules

- **Offline by default.** No map tiles are fetched from the internet: a tile request reveals the area being looked at.
  The default view is a locator grid with an optional coastline outline bundled with Studio. Online tiles are an
  explicit setting, off by default, with the tile server named in the setting.
- **Local only.** Positions live in the session log on the operator's computer. The diagnostics ZIP leaves them out
  (they count as message content: `--include-messages` only).
- **Precision as sent.** A locator-precision report is drawn as its grid square, never as a point.
- **Age shown.** Every marker shows how old the report is; reports older than a configurable limit (default 24 h)
  are greyed, and none is extrapolated.
- **Delete.** "Forget this station" removes its reports from the map and the session index.

## Layout (Studio tab "Stations")

```
┌───────────────────────────────────────────────┬──────────────────────────┐
│ map: grid squares / points, own station marked │ station list             │
│ (own position only if the operator entered it) │ callsign · last heard ·  │
│                                                │ precision · age · via    │
│                                                ├──────────────────────────┤
│                                                │ selected: distance and   │
│                                                │ bearing from own position│
└───────────────────────────────────────────────┴──────────────────────────┘
 RECEIVE ONLY · positions as sent by each station · offline map
```

Sources merged into the list: the SDR receiver's session logs, the radio's message store (over the debug link, read
only), and the gateway (simulated stations in development).

## Hebrew and RTL

The station list and labels follow the existing Studio RTL handling (RLE/PDF embedding for Hebrew text, right
alignment). Callsigns and coordinates stay left-to-right inside Hebrew text.

## Tests to write with the implementation

- Offscreen Qt screenshots of the tab with SYNTHETIC stations at fictional ocean coordinates, dark and light, EN and HE.
- No network access when online tiles are off (socket guard in the test).
- A locator report draws a square, not a point.
- The diagnostics export does not contain positions unless `--include-messages`.
