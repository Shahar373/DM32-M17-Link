# DM32 UI

Screen specifications and mock-ups: [docs/ui-ux/UI_UX_SPEC.md](../../docs/ui-ux/UI_UX_SPEC.md) and
`tools/ui_mock/`. RadioFoundry's UI simulator (`uiSim`) renders the PR's 27 M17 screens at 240×320; we use that
gallery as the screenshot-regression baseline.

The firmware screens this project adds (Tools > M17 host link, and the host TX question) are in overlay 0002 under
`CONFIG_M17LINK_KISS`: [docs/ui-ux/FIRMWARE_UI.md](../../docs/ui-ux/FIRMWARE_UI.md) has the screenshots, the
navigation tests and the map from the 22 design scenarios to firmware screens.
