<!-- SPDX-License-Identifier: MIT -->
# Upgrade and rollback on `oldsdr`

Evidence: HOST. The whole sequence ran in a temporary home folder with a stand-in for systemctl that really starts and stops the programs
(`gateway/tests/integration/test_oldsdr_tool.py`). It has **not** run on the Raspberry Pi.

## What is where

```
~/m17link/FP2/ (or similar)       the program that runs today. Never touched
~/m17link/rsp1b-gateway.toml      your configuration. Never touched
~/m17link/gateway-data-rsp1b/     database and recordings. Used by both versions
~/m17link/releases/NAME/          each new version: program, Python environment, native library, web pages
~/m17link/gateway-current         link to the version in use
~/m17link/backups/                database, configurations and units before each switch
~/.config/systemd/user/m17link-rsp1b-rx.service      the original unit. Never touched
~/.config/systemd/user/m17link-gateway@.service      the new unit: @rsp1b, @dm32, @dual, @sim
```

Tailscale Serve keeps pointing to 127.0.0.1:8480, which every profile uses.

## Upgrade

```bash
m17gw install m17link-vgw-VERSION.tar.gz
m17gw preflight --profile rsp1b
m17gw activate NAME --profile rsp1b --start
```

**Settings that only FP3 knows** (`[hddata]`, `[hdlive]`) belong in `dual-gateway.toml` or `dm32-gateway.toml`. FP2.1 reads only `rsp1b-gateway.toml`, and with an unknown section in it, it does
not start, also after a reboot. If you need them there, first activate the new version, then add them, then enable the new service for the next boot (the command is printed).

`activate` first lets the new version read your configuration, and stops there if it refuses. Then it makes a backup, moves the link, stops the old service, starts the new one
and waits up to 40 seconds for it to answer. If it does not answer, the tool goes back by itself.

Nothing is enabled for the next boot until you do it: after a reboot the original service starts. The tool prints the command to change that.

## Rollback

| Case | Command |
|---|---|
| Back to what ran before | `m17gw rollback --start` |
| The older program refuses the database ("made by a newer version") | `m17gw rollback --start --database` |
| "the earlier program would not start with … as it is now" | `m17gw rollback --start --config` |
| Without the tool | `systemctl --user stop 'm17link-gateway@*'`, then `systemctl --user start m17link-rsp1b-rx.service` |

`--database` puts back the copy made just before the switch. What came in after the switch is kept in a second backup and is not merged. It is normally not needed: FP2.1 and
this version use the same schema 7. An older program (schema 6 or lower) refuses a database that the new one has opened, so it does need it.

`rollback` goes back one `activate` only. To return to the original service from any state: stop `m17link-gateway@*` and start `m17link-rsp1b-rx.service`.
**Known defect:** after a rollback between profiles, `status` (and the default of `backup`) may still name the profile that was left: `activate` records the new name as the earlier one. The
service and release that are restored are right. Reported to the integration owner; not changed while the gateway is frozen.

`rollback` asks the older program whether it accepts its configuration, before it stops anything. `--config` puts back the file of the moment of the switch; the newer one is kept in a backup.
`activate` asks the same of the program that runs, so that there is always a way back.

Recordings and received files stay in the data folder in both directions. Backups contain no recordings and no Telegram token.

## Messages waiting to be sent

After every restart they are held until somebody releases them. An upgrade or a rollback never transmits.
