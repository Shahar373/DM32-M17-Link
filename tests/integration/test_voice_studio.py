# SPDX-License-Identifier: MIT
"""Studio voice message view (offscreen Qt). SYNTHETIC audio only."""
import os
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "host/sdk/python"), str(ROOT / "studio")]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
QtWidgets = pytest.importorskip("PySide6.QtWidgets")

from m17link import voice_msg as VM  # noqa: E402

pytestmark = pytest.mark.skipif(not VM.Codec2().available, reason="libcodec2 not available")


@pytest.fixture(scope="module")
def app():
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def test_voice_view_make_check_export_and_hand_to_files(app, tmp_path):
    from m17link_studio import file_view as FV
    from m17link_studio import voice_view as VV
    tabs = QtWidgets.QTabWidget()
    files = FV.FileTransferView()
    v = VV.VoiceMessageView(files_view=files)
    tabs.addTab(files, "Files")
    tabs.addTab(v, "Voice")
    v.rate.setCurrentIndex(1)            # 1600
    v.secs.setCurrentIndex(0)            # 3 s
    v.make_synthetic()
    assert v.f["Codec"].text().startswith("Codec2 1600")
    assert v.f["Container"].text().startswith(f"{24 + 3 * 200} B")
    assert "good" in v.f["Integrity (CRC-32)"].text() and "decoded" in v.f["Decode check"].text()
    v.export_vmsg(str(tmp_path / "a.vmsg"))
    v.export_wav(str(tmp_path / "a.wav"))
    assert (tmp_path / "a.vmsg").read_bytes() == v.blob and (tmp_path / "a.wav").read_bytes()[:4] == b"RIFF"
    path = v.to_files()
    assert files._data == v.blob and tabs.currentWidget() is files and path.endswith(".vmsg")
    bad = bytearray(v.blob)
    bad[30] ^= 1
    (tmp_path / "bad.vmsg").write_bytes(bytes(bad))
    v.open_vmsg(str(tmp_path / "bad.vmsg"))
    assert v.f["Decode check"].text().startswith("REFUSED") and not v.send_btn.isEnabled()
    files.shutdown()
