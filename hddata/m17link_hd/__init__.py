# SPDX-License-Identifier: MIT
"""HD DATA transport prototype, EXPERIMENTAL, host only. Nothing here can key a real radio (see rawif.HOST_RADIO_TX_ENABLED).

wire      frames <-> bits, wire format version 1 (bit-exact to research/m17link-hd-voice-data)
arq       selective repeat: sender and receiver state machines, no I/O, no clock of their own
objects   what a transfer carries: UTF-8 text, position, telemetry, file, recorded voice
voice     IMBE and Opus containers for recorded messages
store     journal, partial transfers and inbox (SQLite)
station   one station: queue + arq + store
rawif     the raw-frame host interface of the DM32, with a simulated radio
rxsession receive only over a radio's raw frames: the host side of the Gateway, Studio and the tests
sim       channel models and the simulated air between stations
session   a thread around sim, for the Gateway and Studio"""
__version__ = "0.1.0"
