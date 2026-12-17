#!/bin/sh
# SPDX-License-Identifier: MIT
# Interactive helper for the settings an operator must make before the first start: callsign, radio backend,
# web address, Telegram token file, and an administrator login token. It edits only
# /etc/m17link-gateway/vehicle-gateway.toml (a copy is kept as .bak-<time>) and never enables physical TX or
# location sharing: those stay manual, deliberate edits.
#   sudo ./deployment/raspberry-pi/configure.sh
# shellcheck source=common.sh
. "$(dirname "$0")/common.sh"
need_root
[ -f "$CONFIG" ] || die "$CONFIG does not exist: run install.sh first"
PYX="$CURRENT/venv/bin/python"
[ -x "$PYX" ] || PYX=$PY
cp -p "$CONFIG" "$CONFIG.bak-$(date -u +%Y%m%dT%H%M%SZ)"
ask() { printf '%s [%s]: ' "$1" "$2" >&2; read -r v; [ -n "$v" ] && echo "$v" || echo "$2"; }
get() { "$PYX" - "$CONFIG" "$1" "$2" <<'PYEOF'
import sys, tomllib
d = tomllib.load(open(sys.argv[1], "rb")).get(sys.argv[2], {})
print(d.get(sys.argv[3], ""))
PYEOF
}
# set_key SECTION KEY TOML_VALUE: replace "key = ..." inside [section] (the first match only)
set_key() { "$PYX" - "$CONFIG" "$1" "$2" "$3" <<'PYEOF'
import re, sys
path, sec, key, val = sys.argv[1:5]
lines = open(path, encoding="utf-8").read().split("\n")
cur, done = None, False
for i, ln in enumerate(lines):
    m = re.match(r"^\s*\[([^\]]+)\]\s*$", ln)
    if m:
        if cur == sec and not done:
            lines.insert(i, f"{key} = {val}"); done = True; break
        cur = m.group(1).strip(); continue
    if cur == sec and re.match(rf"^\s*#?\s*{re.escape(key)}\s*=", ln):
        lines[i] = f"{key} = {val}"; done = True; break
if not done:
    if cur != sec:
        lines += ["", f"[{sec}]"]
    lines.append(f"{key} = {val}")
open(path, "w", encoding="utf-8").write("\n".join(lines))
PYEOF
}
CALL=$(ask "Gateway callsign (it is sent with every transmission)" "$(get gateway callsign)")
CALL=$(echo "$CALL" | tr '[:lower:]' '[:upper:]')
echo "$CALL" | grep -Eq '^[A-Z0-9/-]{3,9}$' || die "callsign must be 3-9 characters: A-Z 0-9 / -"
set_key gateway callsign "\"$CALL\""
BE=$(ask "Radio backend: simulator | pluto | split_sdr | dm32" "$(get radio backend)")
case "$BE" in simulator|pluto|split_sdr|dm32) set_key radio backend "\"$BE\"" ;; *) die "unknown backend $BE" ;; esac
HOST=$(ask "Web address to listen on (127.0.0.1 = this Pi only; your Tailscale 100.x address for remote use)" "$(get server host)")
case "$HOST" in 0.0.0.0|::) warn "listening on every interface exposes the gateway to all networks; prefer the Tailscale address" ;; esac
set_key server host "\"$HOST\""
TG=$(ask "Telegram: mock (no messages) or live" "$(get telegram mode)")
if [ "$TG" = live ]; then
  TF=$ETC/vehicle-telegram.token
  if [ ! -s "$TF" ]; then
    info "Paste the bot token (input hidden). It is stored in $TF (mode 600) and never in the configuration file."
    stty -echo 2>/dev/null || true; read -r TOKEN; stty echo 2>/dev/null || true; echo
    umask 077; printf '%s\n' "$TOKEN" > "$TF"; unset TOKEN
    chown "$APP_USER:$APP_USER" "$TF" 2>/dev/null || true; chmod 0600 "$TF"
  fi
  set_key telegram mode '"live"'; set_key telegram token_file "\"$TF\""
  info "add your Telegram user id to [telegram] allowed_users / admin_users and a route to a chat (see the example)"
else
  set_key telegram mode '"mock"'
fi
"$PYX" -m m17link_vgw check-config --config "$CONFIG" || warn "check-config reports problems: edit $CONFIG"
if confirm "create an administrator login token now?"; then
  sudo -u "$APP_USER" "$PYX" -m m17link_vgw token create admin --role admin --config "$CONFIG"
  info "keep this token somewhere safe: it is shown once and stored only as a hash"
fi
info "physical TX (radio.tx_enabled) and location sharing (location.sharing_enabled) stay off: enable them by hand when ready"
ok "configuration saved; restart with: sudo systemctl restart $UNIT"
