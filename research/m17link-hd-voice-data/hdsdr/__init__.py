# SPDX-License-Identifier: MIT
"""An independent, streaming, receive-only decoder of HD LIVE voice for a computer with IQ samples. Written from HD_LIVE_PROTOCOL.md: it shares no
code with hdlab/ (the prototype) or with the firmware's C port, so that agreement between the three says something."""
from .receiver import HdReceiver  # noqa: F401
