# SPDX-License-Identifier: MIT
"""Device ownership: moved to the SDK in Phase 16 (IR-9), shared by the Home Station, the SDR receiver and the gateway.
See host/sdk/python/m17link/devlock.py. This module keeps the old import path."""
from m17link.devlock import (DeviceBusy, DeviceLock, default_run_dir, held_locks, holder, key_for,  # noqa: F401
                             lock_path)
