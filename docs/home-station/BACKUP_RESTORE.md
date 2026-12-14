# Backups and restore

## What a backup holds

Each backup is one archive, `m17link-home-<UTC time>[-<tag>].tar.gz`, in `/var/lib/m17link-home/backups`:

| Member | Content |
|---|---|
| `manifest.json` | format, software version, schema version, host, profile, counts, and every file's size and SHA-256 |
| `SHA256SUMS` | the same checksums in `sha256sum` format, so they can be checked without this software |
| `home.sqlite3` | a consistent copy taken with SQLite's online backup API while the station runs, integrity-checked before packing |
| `stations.json` | the station directory with aliases, notes and favourites (readable without SQLite) |
| `config/` | `home.toml` and `sdr_rx.toml`, **redacted**: no secrets and no secret-file paths |

**Not in a backup:** the Telegram bot token, the gateway viewer token, dashboard token secrets (only their hashes
are in the database), and the receiver's raw session logs. Archives are created with mode 0640.

## When backups are taken

* Daily, by `m17link-home-backup.timer` (03:17 + up to 30 min random delay; a missed run is caught up after boot).
* Before every upgrade (tag `pre-upgrade`). The upgrade stops if this backup fails.
* On demand: Backups page → "Back up now" (admin), or:

```bash
sudo /opt/m17link-home/bin/backup.sh --tag before-move
```

**Rotation** keeps the newest `[backup] keep` archives (14 by default). Copy the ones you want to keep for longer
elsewhere: to another machine, or to a USB stick that is not the Pi's system disk.

## Verify

```bash
sudo /opt/m17link-home/bin/m17link-home --config /etc/m17link-home/home.toml verify-backup FILE
```

Or use the Backups page → "Verify". Verification trusts nothing in the archive:

* members with absolute paths, `..`, links or device entries are refused;
* the archive is extracted into a new temporary directory;
* every checksum, SQLite `integrity_check` and the schema version are checked there.

Without this software:

```bash
mkdir /tmp/v && tar -xzf FILE -C /tmp/v && (cd /tmp/v && sha256sum -c SHA256SUMS)
```

## Restore

```bash
sudo /opt/m17link-home/bin/restore.sh FILE --yes
```

The restore script:

1. verifies the backup as above and refuses a corrupt one, or one whose schema is newer than the installed software;
2. stops `m17link-home` (the receiver keeps running, and its messages wait in the session logs);
3. keeps the current database as `home.sqlite3.pre-restore-<time>`;
4. puts the restored database in place and starts the station again.

Messages that arrived after the backup was taken are still in the receiver's session logs. Ingest picks up what
it has not seen, so the gap closes by itself as long as the session logs exist.

Configuration is **not** restored automatically: the backup copy is redacted and is for reference only. Compare it
with `/etc/m17link-home/` yourself.

After a rollback to an older release whose schema is older than the database:

```bash
sudo /opt/m17link-home/bin/rollback.sh --restore-db FILE
```

## Secrets are managed separately

Keep the secret files (`telegram.token`, `gateway-viewer.token`) outside the ordinary backups, for example in your
password manager. They can always be recreated:

* Telegram: create a new token with @BotFather (this revokes the old one if you choose so).
* Gateway viewer token:

```bash
sudo /opt/m17link-gateway/venv/bin/m17link-gateway --config /etc/m17link-gateway/gateway.toml token create home-station viewer
```

* Dashboard tokens: create new ones with `m17link-home token create`. Revoke the old ones in Settings or with
  `token revoke PREFIX`.

## Moving to a new Pi

1. On the old Pi, run `backup.sh --tag move` and copy the archive and your secret files off it.
2. Install on the new Pi (RASPBERRY_PI_INSTALL.md). Recreate the secret files (owned by `m17link`, mode 0600).
3. Copy the archive into `/var/lib/m17link-home/backups/` and run `restore.sh FILE --yes`.
4. Create new dashboard tokens. The old tokens are in the restored database: revoke them if the old Pi leaves your
   hands.

## Tested

Create, verify, restore, rotation, and refusal of corrupted, truncated, tampered (checksum mismatch),
path-traversal and newer-schema archives: `tests/home_station/test_hs_system.py`,
`tests/home_station/test_hs_install.py` (scripts in a staging root) and `test_hs_sim_cli.py` (CLI). Restoring onto a
real Pi has not been done yet.
