# SPDX-License-Identifier: MIT
"""Studio: voice messages (Codec2 3200 or 1600 in a VMSG container, m17link.voice_msg), made on this computer and sent
as a file with the Files tab. Make a SYNTHETIC test message or import a WAV, check the size and the air-time estimate,
decode it back to check it, export it, or hand it to the Files tab. Open a received .vmsg to verify and play it as a
WAV. Nothing here transmits; the Files tab sends, with the radio's Host TX confirmation as always."""
from __future__ import annotations

import os
import pathlib
import sys
import tempfile

from PySide6 import QtCore, QtWidgets

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))
from m17link import voice_msg as VM


class VoiceMessageView(QtWidgets.QWidget):
    def __init__(self, parent=None, files_view=None, codec: "VM.Codec2 | None" = None):
        super().__init__(parent)
        self.files_view = files_view
        self.codec = codec or VM.Codec2()
        self.blob: bytes | None = None
        self.name = ""
        v = QtWidgets.QVBoxLayout(self)
        intro = QtWidgets.QLabel("A voice message is encoded here with Codec2 and sent as a file. Test audio is "
                                 "synthetic: no recording of a person is used.")
        intro.setWordWrap(True)
        v.addWidget(intro)
        row = QtWidgets.QHBoxLayout()
        row.addWidget(QtWidgets.QLabel("Codec:"))
        self.rate = QtWidgets.QComboBox()
        self.rate.addItem("Codec2 3200 (default)", 3200)
        self.rate.addItem("Codec2 1600", 1600)
        row.addWidget(self.rate)
        row.addWidget(QtWidgets.QLabel("Length:"))
        self.secs = QtWidgets.QComboBox()
        for s in VM.DURATIONS:
            self.secs.addItem(f"{s} s", s)
        self.secs.setCurrentIndex(1)
        row.addWidget(self.secs)
        self.synth_btn = QtWidgets.QPushButton("Make a synthetic test message")
        self.synth_btn.clicked.connect(self.make_synthetic)
        row.addWidget(self.synth_btn)
        self.wav_btn = QtWidgets.QPushButton("Import WAV…")
        self.wav_btn.clicked.connect(self.import_wav)
        row.addWidget(self.wav_btn)
        row.addStretch(1)
        v.addLayout(row)
        self.rate.currentIndexChanged.connect(self.refresh)
        self.secs.currentIndexChanged.connect(self.refresh)
        box = QtWidgets.QGroupBox("Message")
        form = QtWidgets.QFormLayout(box)
        self.f = {}
        for k in ("Source", "Codec", "Duration", "Frames", "Container", "Compression", "Integrity (CRC-32)",
                  "Fragments / air time", "Decode check"):
            self.f[k] = QtWidgets.QLabel("-")
            self.f[k].setTextInteractionFlags(QtCore.Qt.TextSelectableByMouse)
            form.addRow(k + ":", self.f[k])
        v.addWidget(box)
        act = QtWidgets.QHBoxLayout()
        self.send_btn = QtWidgets.QPushButton("Send with the Files tab")
        self.send_btn.clicked.connect(self.to_files)
        self.save_btn = QtWidgets.QPushButton("Export .vmsg…")
        self.save_btn.clicked.connect(self.export_vmsg)
        self.wavout_btn = QtWidgets.QPushButton("Export decoded WAV…")
        self.wavout_btn.clicked.connect(self.export_wav)
        self.open_btn = QtWidgets.QPushButton("Open a received .vmsg…")
        self.open_btn.clicked.connect(self.open_vmsg)
        for b in (self.send_btn, self.save_btn, self.wavout_btn, self.open_btn):
            act.addWidget(b)
        act.addStretch(1)
        v.addLayout(act)
        self.status = QtWidgets.QLabel("")
        self.status.setWordWrap(True)
        v.addWidget(self.status)
        v.addStretch(1)
        if not self.codec.available:
            self.status.setText(f"Voice messages need libcodec2: {self.codec.problem}")
        self.refresh()

    # ---- making and checking -------------------------------------------------------------------------------------
    def _set(self, pcm, source: str, synthetic: bool) -> None:
        br = self.rate.currentData()
        spf, bpf = self.codec.geometry(br)
        self.blob = VM.pack(self.codec.encode(pcm, br), br, bpf, spf, synthetic)
        self.name = f"voice-{br}-{len(pcm) // VM.RATE}s.vmsg"
        self.source = source
        self.refresh()

    def make_synthetic(self) -> None:
        if self.codec.available:
            self._set(VM.synthetic_speech(self.secs.currentData(), seed=1), "synthetic test audio", True)

    def import_wav(self, path: str | None = None) -> None:
        if not path:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "WAV to send", "", "WAV (*.wav)")
        if not path:
            return
        try:
            self._set(VM.read_wav(pathlib.Path(path).read_bytes()), os.path.basename(path), False)
        except VM.VoiceError as e:
            self.status.setText(f"Not imported: {e}")

    def open_vmsg(self, path: str | None = None) -> None:
        if not path:
            path, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Voice message", "", "Voice message (*.vmsg)")
        if not path:
            return
        self.blob, self.name, self.source = pathlib.Path(path).read_bytes(), os.path.basename(path), "received file"
        self.refresh()

    def refresh(self) -> None:
        for b in (self.synth_btn, self.wav_btn):
            b.setEnabled(self.codec.available)
        has = self.blob is not None
        for b in (self.send_btn, self.save_btn, self.wavout_btn):
            b.setEnabled(has)
        if not has:
            if self.codec.available:
                e = VM.estimate(self.codec, self.rate.currentData(), self.secs.currentData())
                self.f["Fragments / air time"].setText(f"{e['fragments']} fragment(s), about {e['air_s']} s "
                                                       f"(estimate, without acknowledgements or retries)")
                self.f["Container"].setText(f"{e['container_bytes']} B (expected)")
            return
        try:
            m = VM.unpack(self.blob)
            pcm = self.codec.decode(m["payload"], m["bitrate"])
            ok = f"decoded: {len(pcm) / VM.RATE:.2f} s of audio"
        except VM.VoiceError as e:
            self.f["Decode check"].setText(f"REFUSED: {e}")
            self.f["Integrity (CRC-32)"].setText("bad")
            self.send_btn.setEnabled(False)
            self.wavout_btn.setEnabled(False)
            return
        e = VM.estimate(self.codec, m["bitrate"], m["duration_ms"] / 1000)
        vals = {"Source": self.source + (" (SYNTHETIC)" if m["synthetic"] else ""),
                "Codec": f"Codec2 {m['bitrate']} ({m['frame_bytes']} B per frame)",
                "Duration": f"{m['duration_ms'] / 1000:.1f} s", "Frames": str(m["frames"]),
                "Container": f"{len(self.blob)} B (VMSG v{m['version']})",
                "Compression": f"{len(pcm) * 2} B of 8 kHz PCM, {len(pcm) * 2 / len(self.blob):.0f}:1",
                "Integrity (CRC-32)": f"{m['crc32']} good",
                "Fragments / air time": f"{e['fragments']} fragment(s), about {e['air_s']} s (estimate)",
                "Decode check": ok}
        for k, t in vals.items():
            self.f[k].setText(t)

    # ---- out -----------------------------------------------------------------------------------------------------
    def _save(self, path: str, data: bytes) -> None:
        pathlib.Path(path).write_bytes(data)
        self.status.setText(f"Saved {path}")

    def export_vmsg(self, path: str | None = None) -> None:
        path = path or QtWidgets.QFileDialog.getSaveFileName(self, "Save", self.name, "Voice message (*.vmsg)")[0]
        if path and self.blob:
            self._save(path, self.blob)

    def export_wav(self, path: str | None = None) -> None:
        path = path or QtWidgets.QFileDialog.getSaveFileName(self, "Save", self.name.replace(".vmsg", ".wav"),
                                                             "WAV (*.wav)")[0]
        if path and self.blob:
            m = VM.unpack(self.blob)
            self._save(path, VM.write_wav(self.codec.decode(m["payload"], m["bitrate"])))

    def to_files(self) -> str | None:
        if not self.blob:
            return None
        path = os.path.join(tempfile.mkdtemp(prefix="m17link-voice-"), self.name)
        pathlib.Path(path).write_bytes(self.blob)
        if self.files_view is not None:
            self.files_view.set_file(path)
            w = self.files_view.parentWidget()
            while w is not None and not isinstance(w, QtWidgets.QTabWidget):
                w = w.parentWidget()
            if w is not None:
                w.setCurrentWidget(self.files_view)
            self.status.setText("Handed to the Files tab: choose the station there and send.")
        return path
