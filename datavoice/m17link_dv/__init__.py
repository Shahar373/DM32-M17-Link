# SPDX-License-Identifier: MIT
"""Session 4: bidirectional voice bridge (Telegram <-> M17) and standalone DATA ONLY, as additive modules.

Nothing here transmits, flashes or talks to Telegram. It reuses `m17link.voice_msg.Codec2` (libcodec2), the SDR
layer's M17 framing and assembler (`m17link_sdr.voice`) and the existing APL wire format; it adds the streaming,
conversion, playout and validation layers around them. No voice is stored on the handheld: the bounded playout
buffer in `playout.py` is the model of what the radio may hold (a few frames), never a recording."""
VERSION = "0.1.0"
