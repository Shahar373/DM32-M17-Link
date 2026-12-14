# Security

## What is protected

1. **The radio.** The home station has no code path that transmits, arms, authorizes or cancels a transmission.
   Profile A uses the receive-only SDR package. Profile B accepts only a gateway *viewer* token and refuses to run
   with operator or admin. Dashboard admin rights are housekeeping only (tokens, backups, exports, station notes,
   restarting a station component). They are a different thing from radio transmit authorization and cannot
   grant it. No reboot, restart, upgrade or rollback restores TX authorization.
2. **Secrets.** The Telegram bot token and the gateway viewer token live in files the operator creates (owned by
   `m17link`, mode 0600; group or world access is refused). They are never stored in the database, never shown in
   the dashboard, never written to logs, never included in diagnostics or backups, and never requested by the
   installer.
3. **Messages and station data.** These are readable only with a dashboard token.
4. **The Pi itself.** The services run as an unprivileged user with an empty capability set and strict systemd
   sandboxing (SYSTEMD.md).

## Network exposure

* **Default: `127.0.0.1:8020`.** Reach it on the Pi, through an SSH tunnel, or through Tailscale (TAILSCALE.md).
* Listening on every interface (`0.0.0.0`, `::`) is **refused** by the configuration check.
* A LAN or VPN address (RFC 1918, Tailscale's 100.64/10, IPv6 ULA, link-local) is accepted only with
  `allow_private_bind = true`, and only if that address is in `allowed_hosts`. A public address is refused.
* Nothing opens a router port, enables UPnP, or exposes the station to the internet. **Do not port-forward the
  dashboard.** It is not designed for direct internet exposure.
* TLS: the dashboard speaks plain HTTP. On loopback, SSH tunnels and Tailscale (WireGuard-encrypted), that is fine.
  Do not expose it on an untrusted LAN without a TLS proxy.

## Authentication and roles

* No default user, no default password, no token created at install. The operator creates the first token on the Pi:

```bash
sudo /opt/m17link-home/bin/m17link-home --config /etc/m17link-home/home.toml token create NAME admin
```

* Tokens look like `m17hs_<8 hex prefix>_<32 random chars>` and are shown **once**. The database stores the prefix
  and a salted PBKDF2-SHA256 hash (120 000 iterations, the gateway's scheme).
* **Expiry:** 7 days by default (`[auth] token_ttl_hours`), 90 days at most. Unlike the gateway's tokens, every
  dashboard token expires.
* **Revocation:** from the CLI (`token revoke PREFIX`) or by an admin in Settings. It takes effect immediately: the
  check cache is cleared, and open WebSockets are closed when their token is no longer valid.
* **Roles:** `viewer` reads every page except Diagnostics. `admin` can also export messages, edit and import stations,
  manage tokens, take and verify backups, restart a station component (with confirmation), and reload the
  configuration. Every admin action is written to the audit table.
* The browser keeps the token in `sessionStorage` (gone when the tab closes), or in `localStorage` only if the user
  ticks "remember". It is sent only in the `Authorization` header, never in a URL.

## Browser-facing protections

* **Host allow-list** (`[dashboard] allowed_hosts`): any other `Host` header gets 421. This blocks DNS rebinding.
  An `Origin` header, when present, must also be allowed (403 otherwise). Wildcards are refused.
* **CSRF:** not applicable in the classic sense. There are no cookies, and credentials travel only in a header that
  a browser never adds by itself. The Origin check is a second barrier.
* **WebSocket:** the same Host/Origin checks. The first message must be `{type:"auth", token}` within 5 s, otherwise
  the socket is closed with 4401. At most `max_ws_clients` (20) clients. Each has a bounded queue, and a slow client
  gets a resync instead of slowing the others.
* **Limits:** request bodies are capped before parsing (the gateway's `BodyLimit`, reused; 2 MB for a station import,
  small elsewhere). Per-token/address rate limit: `rate_limit_per_min` (300). Failed logins: 20 per minute per
  address.
* **Headers:** a strict CSP (`default-src 'self'`, no inline script or style, `frame-ancestors 'none'`,
  `form-action 'none'`), `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy: no-referrer`, `Permissions-Policy`,
  and `Cache-Control: no-store` on the API.
* **No CDN and no external requests:** every file the browser loads is served by the station.
* **Output encoding:** message text is untrusted radio input. The dashboard inserts it as text, never as HTML.

## Redaction

`m17link_home.redact` removes Telegram bot tokens (also in `/bot<token>/` URLs), `m17gw_` and `m17hs_` tokens (also
inside URLs), `Authorization` values, and `key = value` pairs whose key names a secret. JSON keys named like
secrets (`token`, `password`, `secret`, `api_key`, `chat_id`) lose their value. It is applied to the diagnostics
bundle, the Logs page, error texts, the receiver heartbeat (redacted on read), and journal output in
`diagnostics.sh`. The diagnostics bundle is admin-only and written with mode 0600.

## Telegram

The home station never talks to Telegram. Forwarding is done by the receiver's own bridge (Profile A) or by the
gateway (Profile B), with their existing safeguards, which this phase keeps unchanged:

* only callsigns in `allowed_sources` are forwarded, and the home station never edits that list;
* only messages labelled LIVE are forwarded (synthetic, replayed and simulated ones only to a mock API);
* nothing is re-sent automatically after a restart: queued messages of a crashed session are marked `interrupted`;
* a timeout is shown as `uncertain` ("may appear twice"), never as delivered or failed.

All development and tests used `MockBotApi`. No real Telegram account, token or network connection was used.

## Backups

Backups hold the database and a **redacted** copy of the configuration, for reference. They never contain token
files or the Telegram token. Secrets are managed separately (BACKUP_RESTORE.md).

## Reporting

Run the diagnostics bundle and check it before attaching it anywhere. It is redacted, but you are the last check:

```bash
sudo /opt/m17link-home/bin/diagnostics.sh
```
