# SPDX-License-Identifier: MIT
"""Adapters: how the home station learns what the existing services did, without becoming a second copy of them.

  sdr_session   Profile A. Reads the SDR receiver's own session logs (events.jsonl, written by
                m17link_sdr.session.SessionLog) and the receiver worker's heartbeat. Read only.
  gateway_api   Profile B. Reads the existing gateway's REST API with a VIEWER token. Read only; a token with more
                rights is refused.
  simulated     Development and the offline demo: a simulated receiver that writes the same session log format
                through the real SessionLog and the real Telegram bridge with the offline MockBotApi.

Every adapter returns normalized records (see base.py) that the ingest component stores in one transaction together
with the adapter's read position, so a restart neither loses nor repeats anything.
"""
