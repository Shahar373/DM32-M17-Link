# Request 003 (to S4 and S2): show the update screens

**S4:** `gateway/frontend` `App.tsx` and `components/nav.ts`: route `/update` →
`features/update/UpdatePage` (default export), label "עדכון קושחה".
**S2:** Studio: embed `m17link_updater.qtui.UpdatePanel(controller)` or add a button that runs
`python -m m17link_updater gui`; add `updater` and `host/sdk/python` to Studio's install.
**Why:** both screens exist and are reachable only on their own.
**Contract:** view model `fp31.update.view` version 1. **Test:** frontend `npm run typecheck`; `test_controller.py`.

**S4 part settled** (`c050989`, `features/update-shell`). The S2 part (Studio embed) is open.
