# SPDX-License-Identifier: MIT
"""Regenerate docs/fp31/s6/examples/ (SYNTHETIC only, deterministic):  python tools/station_map/lab_examples.py"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "host/sdk/python"))

from m17link.telemetry import fieldplan, labexport, labsynth          # noqa: E402
from m17link.telemetry import measure as M                           # noqa: E402


def main() -> None:
    out = ROOT / "docs/fp31/s6/examples"
    out.mkdir(parents=True, exist_ok=True)
    for policy in ("fixed", "adaptive"):
        rs = labsynth.experiment(1, experiment_id=f"synthetic-{policy}-1", policy=policy)
        (out / f"synthetic-{policy}-1.jsonl").write_text("".join(r.to_json() + "\n" for r in rs), encoding="utf-8")
    rs = labsynth.experiment(1, experiment_id="synthetic-fixed-1")
    (out / "export-no-positions.csv").write_text(labexport.to_csv(rs), encoding="utf-8")
    (out / "export-with-positions.gpx").write_text(labexport.to_gpx(rs), encoding="utf-8")
    last = [r for r in rs if r.type == "voice" and r.link == M.A_TO_B][-1]
    (out / "linkq.json").write_text(json.dumps(M.to_linkq(last.callsign, [last]), indent=1) + "\n", encoding="utf-8")
    runs = fieldplan.plan()
    with (out / "field-plan.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(runs[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(runs)


if __name__ == "__main__":
    main()
