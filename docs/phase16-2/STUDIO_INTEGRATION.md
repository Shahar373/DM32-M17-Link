# Phase 16.2D: Studio as the primary entry point

Studio's first tab, **Home**, is the start page for the applications. It starts, checks, opens and stops the
Station Map, the Gateway and the Home Station, in simulation or against real installations. Every state shown comes
from a real health check of the process or address.

Code: `studio/m17link_studio/services.py` (no Qt: the lifecycle), `hub_view.py` (the page), `app.py` (the tab, the
language switch, `--simulation`, `--open-map`, `--language`). Screenshots 01–05 in
[../development/ui-previews/phase16-2/index.html](../development/ui-previews/phase16-2/index.html).

## States

| State | Meaning | Comes from |
|---|---|---|
| Stopped | not running, nothing answers | no owned process, no answer |
| Starting | process started, waiting for the first answer | owned process alive, no health answer yet |
| Running | Studio's own process answers its health endpoint | `/api/v1/health` (map) or `/api/v1/livez` (home, gateway) = 200 and OpenAPI title matches |
| Connected | an instance Studio did not start answers (left running), or a remote address answers | same checks, no owned process |
| Disconnected | answered before, stopped answering three checks in a row | health failures |
| Reconnecting | one or two failed checks after it had answered | health failures < 3 |
| Unavailable | a dependency is missing (FastAPI, uvicorn, the application package) | import check |
| Error | crashed, did not answer in 60 s (then stopped), or a port is taken in real mode | process exit code, timeout, port probe |
| Simulation | shown with Running/Connected when the mode is simulation (banner + card tag) | mode |
| Configuration required | real mode, Home Station or Gateway without an address or configuration file | settings |

## Situations handled

| Situation | Behaviour | Test |
|---|---|---|
| Existing instance on the port | identified by OpenAPI title / health schema, used, never stopped | `test_existing_instance_is_used_and_never_stopped` |
| Port taken by another program | simulation: another free port, said in the card; real: Error, nothing stopped | `test_port_taken_by_another_program`, `test_port_in_use_when_listener_never_accepts` |
| Crash | Error with the exit code and the last log lines; Start again | `test_unexpected_exit_is_an_error_with_the_log` |
| Start timeout | process stopped after 60 s, Error | `test_start_timeout_stops_the_process` |
| Missing dependency | Unavailable, with the package to install; nothing started | `test_missing_dependency_is_unavailable`, `test_dependencies_found_in_the_checkout_without_sys_path` |
| Stale PID | an owner record whose PID is dead is removed; a record whose process still lives is kept for information and that process is never signalled | `test_stale_process_record_is_removed`, `test_live_record_of_another_session_is_never_terminated` |
| Invalid configuration | Configuration required / Error from the service's own check | `test_real_mode_pi_services_need_an_address_or_configuration` |
| Browser failure | the address is shown in the page and the log | `test_browser_failure_returns_the_address` |
| Support report | ZIP, tokens redacted, no databases | `test_support_report_has_no_tokens` |
| Clean shutdown | closing Studio stops only its own processes, removes their owner records | `test_integrated_simulation_starts_answers_and_stops` |
| Unrelated processes | never terminated: Studio stops only the child processes it started in this session (its own process handles), never a PID read from a file | `test_live_record_of_another_session_is_never_terminated` |

## Opening the web pages

`Open` and `Open Station Map` open the default browser. For the simulation's Home Station and Gateway, the demo token
is passed in the URL **fragment** (`#token=...`): it is not sent to the server and does not reach server logs; the page
stores it in session storage and removes it from the address bar (screenshot 06 caption records this check).

## Not verified

The page was checked offscreen (Qt `offscreen` platform) and through the launcher on Linux and Windows CI. It was
not used by a person on a desktop with a real browser and a real radio (HARDWARE_CHECKLIST W2).
