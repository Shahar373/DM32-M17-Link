# SPDX-License-Identifier: MIT
"""SYNTHETIC flash images for the Phase 18A analyzer tests. Every byte here is made up by this file; nothing comes
from a radio or a backup. The 'private' strings are fake markers the tests look for to prove the report never
copies stored text."""
import struct
import zlib

SECTOR = 4096
DATA_SIZE = 0x1000000
PROG_SIZE = 0x100000

FAKE_CALLSIGN = b"ZZ9SYNTH"      # not a real callsign format in use; marks private text
FAKE_NAME = "שםבדוי".encode()    # Hebrew fake contact name
FAKE_PIN = b"PIN=4711"


def crc32(b):
    return zlib.crc32(b) & 0xFFFFFFFF


def put(img, addr, data):
    img[addr:addr + len(data)] = data


def data_image(seed=1, oset_records=3, with_markers=True):
    img = bytearray(b"\xff" * DATA_SIZE)
    if not with_markers:
        return img
    # stock codeplug pages: block ids on a handful of pages, calibration (id 2) on page 0x5000
    for i, a in enumerate(range(0x1000, 0x9000, SECTOR)):
        put(img, a, bytes((seed * 7 + i + k) & 0x7F for k in range(64)))
        img[a + 0xFFF] = 2 if a == 0x5000 else 10 + i
    put(img, 0x2010, FAKE_CALLSIGN + FAKE_NAME + FAKE_PIN)
    # open-firmware EEPROM image: channel bank 0 bitmap (3 channels) and zone bitmap (2 zones)
    put(img, 0x700000 + 0x3780, bytes([0x07] + [0] * 15))
    put(img, 0x700000 + 0x3790, b"CH-" + FAKE_CALLSIGN)
    put(img, 0x700000 + 0x8010, bytes([0x03] + [0] * 31))
    # RFKV area with one entry
    entries = struct.pack("<HH", 0x0003, 1) + b"\x01"
    hdr = b"RFKV" + bytes([1, 16]) + struct.pack("<H", len(entries)) + struct.pack("<I", crc32(entries)) + b"\xff" * 4
    put(img, 0x70E000, hdr + entries)
    # settings ring: OSET slots
    for i in range(oset_records):
        payload = bytes((i + k) & 0xFF for k in range(40))
        body = struct.pack("<IIHH", 0x5445534F, 100 + i, 1, len(payload)) + payload
        slot = bytearray(b"\xff" * 256)
        slot[:len(body)] = body
        slot[len(body):len(body) + 4] = struct.pack("<I", crc32(body))
        slot[252:256] = b"\x00\x00\x00\x00"
        put(img, 0x711000 + 256 * i, bytes(slot))
    # an unfinished slot (no commit word) counts as "other"
    put(img, 0x711000 + 256 * oset_records, struct.pack("<I", 0x5445534F))
    put(img, 0x719000, b"OJNL")
    put(img, 0x720000, b"OpenGD77")
    put(img, 0x750000, b"Id" + b"N" + bytes([0x4A + 9]) + b"001\x00" + struct.pack("<I", 2))
    put(img, 0x75000C, FAKE_CALLSIGN + FAKE_NAME)
    put(img, 0x7AF400, b"VP\x00\x00" + struct.pack("<I", 4))
    # dense (pseudo-random) data, like voice prompts
    x = seed
    rnd = bytearray(3 * SECTOR)
    for i in range(len(rnd)):
        x = (x * 1103515245 + 12345) & 0x7FFFFFFF
        rnd[i] = (x >> 16) & 0xFF
    put(img, 0x7AF408, bytes(rnd))
    put(img, 0xF00000, b"ODRN")
    # a zero sector and a uniform sector
    put(img, 0x730000, b"\x00" * SECTOR)
    put(img, 0x731000, b"\x5a" * SECTOR)
    return img


def prog_image():
    img = bytearray(b"\xff" * PROG_SIZE)
    put(img, 0, bytes(range(256)) * 16)
    put(img, 0xC000, bytes((k * 31) & 0xFF for k in range(8 * SECTOR)))
    put(img, 0xE8000, b"DDRC")
    return img
