#!/bin/sh
# SPDX-License-Identifier: MIT
# Read-only inspection of the machine before installing the M17Link vehicle gateway. Changes nothing, needs no root
# (some details, such as process names on ports, are shown only with sudo).
#
#   ./deployment/raspberry-pi/inspect.sh
#
# Reports: OS and architecture, Pi model, Python, disk and memory, throttling, TCP ports in use, radio/SDR related
# services and processes (so that nothing else is disturbed), USB radio/SDR devices, serial ports, Tailscale, and
# any existing M17Link installation. It never opens a radio, SDR or serial port.
# shellcheck source=common.sh
. "$(dirname "$0")/common.sh"
title "System"
uname -srm
[ -r /etc/os-release ] && . /etc/os-release && info "OS: ${PRETTY_NAME:-unknown}"
[ -r /proc/device-tree/model ] && info "Board: $(tr -d '\0' < /proc/device-tree/model)"
info "Python: $("$PY" --version 2>&1 || echo 'not found')"
info "Memory: $(awk '/MemTotal/ {printf "%d MiB total", $2/1024} /MemAvailable/ {printf ", %d MiB available", $2/1024}' /proc/meminfo)"
df -h / /var 2>/dev/null | sed -n '1,3p'
if command -v vcgencmd >/dev/null 2>&1; then
  info "Throttled: $(vcgencmd get_throttled 2>/dev/null || echo unknown) (0x0 = never under-voltage or throttled)"
  info "Temperature: $(vcgencmd measure_temp 2>/dev/null || echo unknown)"
fi

title "Network (read only)"
if command -v ip >/dev/null 2>&1; then ip -brief address 2>/dev/null | grep -v '^lo ' || true; fi
if command -v tailscale >/dev/null 2>&1; then
  info "Tailscale: $(tailscale ip -4 2>/dev/null | head -n 1 || echo 'installed, not logged in')"
else info "Tailscale: not installed (remote access to the web app needs it, or another VPN)"; fi

title "TCP ports in use"
if command -v ss >/dev/null 2>&1; then ss -Hltn 2>/dev/null | awk '{print $4}' | sort -u | tr '\n' ' '; echo
  if port_in_use "$PORT"; then warn "port $PORT (the gateway default) is in use: $(port_owner "$PORT" || echo 'unknown program')"
  else ok "port $PORT is free"; fi
else info "ss not available"; fi

title "Radio / SDR services and processes (left alone by the installer)"
if command -v systemctl >/dev/null 2>&1; then
  systemctl list-units --type=service --all --no-legend 2>/dev/null | \
    grep -Ei 'm17|sdr|soapy|rtl|pluto|iio|dump1090|openwebrx|direwolf|aprs|mmdvm|dmr|codec|hamlib|rigctl' || info "none found"
fi
ps -eo pid,comm,args 2>/dev/null | grep -Ei 'sdrconnect|soapy|rtl_|iiod|openwebrx|direwolf|m17|gnuradio|SDRplay|sdrplay' | grep -v grep || true

title "USB devices"
if command -v lsusb >/dev/null 2>&1; then
  lsusb | grep -Ei '0456:b673|1a86:7523|1df7:|0bda:2838|cp210|ftdi|ch340|analog devices|sdrplay|u-blox|gps' || info "no known radio/SDR/GPS device"
  info "(0456:b673 ADALM-PLUTO, 1a86:7523 CH340 = DM32 cable, 1df7 SDRplay, 0bda:2838 RTL-SDR)"
else info "lsusb not available (apt install usbutils)"; fi
ls -l /dev/serial/by-id 2>/dev/null || info "no /dev/serial/by-id entries"

title "Existing M17Link installation"
[ -L "$CURRENT" ] && info "vehicle gateway: current release $(current_release)" || info "vehicle gateway: not installed"
[ -f "$OPT/previous" ] && info "previous release: $(cat "$OPT/previous")"
[ -f "$CONFIG" ] && info "config: $CONFIG" || info "config: none"
[ -d "$DATA" ] && info "data: $DATA ($(du -sh "$DATA" 2>/dev/null | cut -f1))"
[ -d "$OPT/venv" ] && info "Phase 10 gateway venv: $OPT/venv"
for u in "$UNIT" "$PHASE10_UNIT" m17link-sdr.service m17link-station-map.service m17link-home-station.service; do
  if command -v systemctl >/dev/null 2>&1 && systemctl cat "$u" >/dev/null 2>&1; then
    info "$u: $(systemctl is-enabled "$u" 2>/dev/null || true) / $(systemctl is-active "$u" 2>/dev/null || true)"
  fi
done
id "$APP_USER" >/dev/null 2>&1 && info "user $APP_USER: $(id "$APP_USER")" || info "user $APP_USER: not created yet"
