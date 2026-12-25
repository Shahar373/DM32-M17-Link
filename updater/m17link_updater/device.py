# SPDX-License-Identifier: MIT
"""Which physical radio this is (fp31.device). A port name or a callsign is never the identity: the chips, the factory
calibration page and the bootloader, read through the boot loader, are. Records are private and stay on this machine."""
import glob
import json
import os
import time
import uuid

from . import layout
from .errors import UpdateError

KNOWN = {   # owner-reported identities, docs/fp3-kit/HANDOFF.md
    "A": {"callsign": "SHAHAR-1", "data_flash_jedec": "852018", "calibration_addr": 0x0B3000},
    "B": {"callsign": "SHAHARG1", "data_flash_jedec": "ef4018", "calibration_addr": 0x0A7000},
}
PROGMEM_JEDEC = "c84014"


class Registry:
    def __init__(self, root):
        self.root = os.path.join(os.path.abspath(root), "devices")

    def all(self):
        out = []
        for p in sorted(glob.glob(os.path.join(glob.escape(self.root), "*.json"))):
            with open(p, "rb") as f:
                out.append(json.load(f))
        return out

    def get(self, device_id):
        for d in self.all():
            if d["device_id"] == device_id:
                return d
        raise UpdateError("unknown_device", "no record with this device_id")

    def by_label(self, label):
        for d in self.all():
            if d["label"] == label:
                return d
        raise UpdateError("unknown_device", f"radio {label} is not registered")

    def save(self, rec):
        layout.write_atomic(os.path.join(self.root, rec["device_id"] + ".json"),
                            (json.dumps(rec, indent=1, ensure_ascii=False) + "\n").encode("utf-8"))

    def stock_path(self, rec):
        return os.path.join(self.root, rec["device_id"] + ".stock-app.bin")

    # ---- registration from the FP3 kit's verified backup ------------------------------------------------
    def import_kit(self, folder, label, *, callsign=None, codec_valid=None):
        """Register a radio from the folder the frozen FP3 kit made (<root>\\backup, <root>\\fp3). Nothing is read from a
        radio and nothing in the folder is changed. The 16 MiB backup is reused, not repeated."""
        known = KNOWN.get(label)
        if known is None:
            raise UpdateError("unknown_device", "label must be A or B")
        d = os.path.join(folder, "backup")

        def rd(*p):
            try:
                with open(os.path.join(d, *p), "rb") as f:
                    return f.read()
            except OSError as e:
                raise UpdateError("backup_invalid", str(e))
        pm, q = rd("read1", "progmem.bin"), rd("read1", "q128.bin")
        if len(pm) != layout.PROGMEM or len(q) != layout.DATAFLASH or rd("read2", "progmem.bin") != pm or rd("read2", "q128.bin") != q:
            raise UpdateError("backup_invalid", "the two reads are not whole and equal")
        pages = layout.cal_pages(q)
        if pages != [known["calibration_addr"]]:
            raise UpdateError("wrong_radio", f"calibration page at {['0x%06X' % a for a in pages]}, radio {label} has 0x{known['calibration_addr']:06X}")
        page = q[pages[0]:pages[0] + layout.SECTOR]
        if page[:8] != layout.CAL_HEADER or rd("cal_page.bin") != page:
            raise UpdateError("backup_invalid", "cal_page.bin does not match the data flash")
        ids, source = {}, "known record (this backup has no reading log)"
        try:
            log = json.loads(rd("read1", "read.json"))["output"]
            ids = {line.split()[0]: line.split()[2].rstrip(",") for line in log.splitlines() if " JEDEC " in line}
            source = "read log"
        except (UpdateError, ValueError, KeyError, IndexError):
            pass
        data_id = ids.get("q128", known["data_flash_jedec"])
        if data_id != known["data_flash_jedec"]:
            raise UpdateError("wrong_radio", f"data flash {data_id}, radio {label} has {known['data_flash_jedec']}")
        cal = layout.sha256(page)
        for other in self.all():
            if other["label"] != label and other["calibration_sha256"] == cal:
                raise UpdateError("ambiguous_device", f"the same calibration page is registered as radio {other['label']}")
        old = next((x for x in self.all() if x["label"] == label), None)
        if old and old["calibration_sha256"] != cal:
            raise UpdateError("wrong_radio", f"radio {label} is already registered with another calibration page")
        rec = old or {"device_id": str(uuid.uuid4()), "label": label, "history": []}
        rec.update(callsign=callsign or known["callsign"], program_flash_jedec=ids.get("progmem", PROGMEM_JEDEC),
                   data_flash_jedec=data_id, chip_id_source=source, calibration_addr=pages[0], calibration_sha256=cal,
                   bootloader_crcs=layout.sector_crcs(pm[:layout.APP_BASE]), data_format=None,
                   data_backup={"sha256": layout.sha256(q), "path": os.path.abspath(os.path.join(d, "read1", "q128.bin")),
                                "at": os.path.getmtime(os.path.join(d, "read1", "q128.bin")), "restorable": False})
        rec["codec"] = rec.get("codec") or self._codec_from_kit(folder, label, pm, codec_valid)
        if pm[layout.APP_BASE:layout.APP_BASE + 4] == layout.VENDOR_WORD:   # the way back to stock, from this radio itself
            layout.write_atomic(self.stock_path(rec), pm[layout.APP_BASE:])
            rec["stock_app_sha256"] = layout.sha256(pm[layout.APP_BASE:])
        rec["registered"] = time.time()
        self.save(rec)
        return rec

    @staticmethod
    def _codec_from_kit(folder, label, pm, codec_valid):
        """The codec slot as it is after the kit's merged image was written over the backup."""
        for p in sorted(glob.glob(os.path.join(glob.escape(folder), "fp3", f"*-MERGED-RADIO-{label}.bin"))):
            with open(p, "rb") as f:
                m = f.read()
            if len(m) <= layout.APP_REGION or codec_valid is None:
                continue
            end = layout.APP_BASE + (len(m) + layout.SECTOR - 1) // layout.SECTOR * layout.SECTOR
            slot = m[layout.APP_REGION:] + b"\xff" * (end - layout.APP_BASE - len(m)) + pm[end:]
            if codec_valid(slot):
                return codec_record(slot)
        return None


def codec_record(slot):
    """What is kept about the codec: hashes only, never the bytes."""
    return {"sha256": layout.sha256(slot), "crcs": layout.sector_crcs(slot)}


def identify(registry, chips, read_cal):
    """The one registered radio that is on the cable, or a refusal. ``read_cal(addr)`` reads one calibration sector."""
    records = registry.all()
    if not records:
        raise UpdateError("unknown_device", "no radio is registered on this machine")
    same_chips = [r for r in records if (r["program_flash_jedec"], r["data_flash_jedec"]) == (chips.get("progmem"), chips.get("q128"))]
    if not same_chips:
        raise UpdateError("unknown_device", f"chips {chips.get('progmem')}/{chips.get('q128')} match no registered radio (another revision, or another radio)")
    pages = {a: layout.sha256(read_cal(a)) for a in sorted({r["calibration_addr"] for r in same_chips})}
    hits = [r for r in same_chips if pages[r["calibration_addr"]] == r["calibration_sha256"]]
    if not hits:
        raise UpdateError("unknown_device", "the calibration page matches no registered radio")
    if len(hits) > 1:
        raise UpdateError("ambiguous_device", "more than one record matches this radio: " + ", ".join(h["label"] for h in hits))
    return hits[0]
