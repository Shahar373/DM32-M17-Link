# Reaching the dashboard remotely with Tailscale

The dashboard listens on `127.0.0.1` only. These are the ways to reach it from elsewhere, safest first. **None of
them opens a port on your router.** M17Link does not install, enroll or configure Tailscale for you. Every step
below is yours to take, with your own Tailscale account.

## Option A: SSH tunnel (no extra software)

```bash
ssh -L 8020:127.0.0.1:8020 pi@<pi-address>
```

Then open `http://127.0.0.1:8020/` on your laptop. Add `127.0.0.1` (already in the default `allowed_hosts`).

## Option B: Tailscale Serve (recommended for phones)

Tailscale Serve forwards HTTPS on your tailnet to the loopback-only dashboard, so the dashboard configuration stays
at `127.0.0.1`. This works only inside your tailnet. **Do not use `tailscale funnel`**: Funnel publishes a service
on the public internet.

1. Install Tailscale on the Pi from tailscale.com's instructions and log in. The `tailscale up` login link is shown
   to you. Nothing in M17Link runs it.
2. Serve the dashboard to your tailnet:

```bash
sudo tailscale serve --bg --https=443 http://127.0.0.1:8020
```

3. Find the name it is served as (for example `homepi.tailnet-name.ts.net`):

```bash
tailscale serve status
```

4. Add that name to `allowed_hosts` in `/etc/m17link-home/home.toml`. The dashboard refuses Host names that are not
   on its list:

```toml
[dashboard]
bind = "127.0.0.1"
allowed_hosts = ["127.0.0.1", "localhost", "::1", "homepi.tailnet-name.ts.net"]
```

5. Restart the station (`allowed_hosts` needs a restart), then open `https://homepi.tailnet-name.ts.net/` from a
   device on your tailnet:

```bash
sudo systemctl restart m17link-home
```

To stop serving:

```bash
sudo tailscale serve --https=443 off
```

## Option C: bind to the Tailscale address

```toml
[dashboard]
bind = "100.101.102.103"          # this Pi's Tailscale IPv4 address (tailscale ip -4)
allow_private_bind = true
allowed_hosts = ["100.101.102.103", "127.0.0.1", "localhost"]
```

Only the given address is listened on. `0.0.0.0` is refused. Traffic is WireGuard-encrypted between tailnet devices,
but the dashboard itself is plain HTTP. The station does not start if the address does not exist yet (Tailscale not
up), and systemd retries with backoff. Prefer option B.

## Recommendations

* Use Tailscale ACLs so that only your own devices can reach the Pi on port 443 (or 8020).
* Give each device its own dashboard token, a `viewer` token for a phone, and keep the TTL short. Revoke a token
  when a device is lost.
* Keep key expiry enabled for the Pi in the Tailscale admin console unless you have a reason not to.
* Never port-forward 8020 on your router, and never use Funnel for the dashboard.

> Not tested in this phase: Tailscale was not installed in the test environment. The Host allow-list and
> private-bind rules that these options rely on are covered by `tests/home_station/test_hs_web.py` and
> `test_hs_config_db.py`.
