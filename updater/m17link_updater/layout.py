# SPDX-License-Identifier: MIT
"""The DM32's program flash, as the FP2/FP3 kit and RadioFoundry use it."""
import hashlib
import os
import zlib

SECTOR = 4096
PROGMEM = 0x100000                 # 1 MiB
DATAFLASH = 16 << 20
APP_BASE = 0xC000                  # below it: the bootloader, never written
CODEC_SLOT = 0xE8000               # from here to the end: this radio's own codec, never written by an update
APP_REGION = CODEC_SLOT - APP_BASE     # 901,120 B
BOOT_SECTORS = APP_BASE // SECTOR
APP_SECTORS = range(APP_BASE // SECTOR, CODEC_SLOT // SECTOR)
SLOT_SECTORS = range(CODEC_SLOT // SECTOR, PROGMEM // SECTOR)
RF_WORD = bytes.fromhex("80c02070")        # first word of a RadioFoundry application
VENDOR_WORD = bytes.fromhex("2c1101c0")    # first word of the maker's firmware
CAL_FIRST, CAL_END, CAL_ID = 0x1000, 0xC9000, 2
CAL_HEADER = bytes.fromhex("00400047FFFFFFFF")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def sector_crcs(data):
    assert len(data) % SECTOR == 0
    return [zlib.crc32(data[i:i + SECTOR]) for i in range(0, len(data), SECTOR)]


def pad_app(app):
    """The application as it is written: 0xFF up to the codec slot, so the whole region below the codec is defined."""
    return app + b"\xff" * (APP_REGION - len(app))


def cal_pages(q):
    """RadioFoundry's rule, as the FP3 kit applies it: the page whose last byte is 2."""
    return [a for a in range(CAL_FIRST, CAL_END, SECTOR) if q[a + SECTOR - 1] == CAL_ID]


def write_atomic(path, data):
    """Whole file or nothing: temporary file, fsync, rename."""
    d = os.path.dirname(path)
    os.makedirs(d, exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    if os.name == "posix":
        fd = os.open(d, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
