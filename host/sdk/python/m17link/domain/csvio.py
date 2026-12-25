# SPDX-License-Identifier: MIT
"""Channel CSV with Hebrew text and the extension columns. UTF-8 with a BOM, so Excel on Windows shows Hebrew.
An import is a preview: nothing changes unless every row parsed, or the caller accepts the skipped rows."""
from __future__ import annotations

import csv
import io

from .. import cps
from .model import CHANNEL_EXT_KEYS, Document, DocumentError, unique_name

EXT_COLUMNS = list(CHANNEL_EXT_KEYS)


def export_channels(doc: Document) -> str:
    base = list(csv.reader(io.StringIO(doc.codeplug.channels_to_csv())))
    header, rows = base[0], base[1:]
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow(header + EXT_COLUMNS)
    for c, row in zip(doc.codeplug.channels, rows):
        w.writerow(row + [doc.channel_ext.get(c.name, {}).get(k, "") for k in EXT_COLUMNS])
    return "\ufeff" + out.getvalue()


def parse_channels(text: str, notes: list | None = None) -> tuple[list[cps.Channel], dict, list[str]]:
    """(channels, extensions by name, per-row errors in English). Rows with equal names are all kept, renamed as
    `model.dedupe_names` does; each rename is added to `notes`."""
    text = text.lstrip("\ufeff")
    try:
        header = next(csv.reader(io.StringIO(text)), [])
        if not {"name", "rx_hz"} <= {h.strip() for h in header}:
            raise DocumentError("csv_header", "the file needs name and rx_hz columns")
        reader = csv.DictReader(io.StringIO(text))
        fields, rows = list(reader.fieldnames or []), list(reader)
        taken, used, stored = {(r.get("name") or "").strip() for r in rows}, set(), {}
        for i, row in enumerate(rows, 1):
            name = (row.get("name") or "").strip()
            if name and name in used:
                key = unique_name(name, i, used | taken)
                row["name"], stored[key] = key, name
                if notes is not None:
                    notes.append({"code": "name_renumbered", "params": {"object": "channel", "number": i,
                                                                        "name": name, "shown": key}})
            used.add((row.get("name") or "").strip())
        out = io.StringIO()
        w = csv.DictWriter(out, fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
        scratch = cps.Codeplug()
        errs = scratch.channels_from_csv(out.getvalue())
        ext = {}
        for row in rows:
            name = (row.get("name") or "").strip()
            kept = {k: row[k].strip() for k in EXT_COLUMNS if (row.get(k) or "").strip()}
            if name in stored:
                kept["device_name"] = stored[name]
            if name and kept:
                ext[name] = kept
    except csv.Error as e:
        raise DocumentError("csv_row", str(e)) from e
    return scratch.channels, {c.name: ext[c.name] for c in scratch.channels if c.name in ext}, errs
