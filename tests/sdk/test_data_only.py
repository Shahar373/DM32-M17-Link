# SPDX-License-Identifier: MIT
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "host/sdk/python"))
from m17link import bearer as B, kiss as K
from m17link.client import RxLsf, RxStream
from m17link.data_only import DataOnly, main


def test_stream_selection():
    link = DataOnly(None, "N0CALL", 3)
    data = "שלום M17".encode() * 2
    for mode, dest, can, fault in [(2, "N0CALL", 3, ""), (3, "N0CALL", 3, ""),
                                   (1, "AB1CD", 3, ""), (1, "N0CALL", 4, ""),
                                   (1, "N0CALL", 3, "gap"), (1, "N0CALL", 3, "damage"),
                                   (1, "N0CALL", 3, "")]:
        lsf = B.make_lsf(dest, "4X1ABC", True, mode, can)
        link._on_event(RxLsf(lsf))
        frames = K.stream_frames(lsf, B.stream_frame_payloads(data))
        for i, raw in enumerate(frames):
            f = K.StreamFrame.parse(raw)
            if i == 0 and fault == "gap":
                continue
            if i == 0 and fault == "damage":
                f.payload = f.payload[:2] + bytes([f.payload[2] ^ 1]) + f.payload[3:]
            link._on_event(RxStream(f))
        d = link.receive(0)
        if mode == 1 and dest == "N0CALL" and can == 3 and not fault:
            assert d and d.payload == data
        else:
            assert d is None


def test_loopback():
    main(["--own", "N0CALL", "send", "N0CALL", "--text", "שלום M17"])


if __name__ == "__main__":
    test_stream_selection()
    test_loopback()


def test_maximum_datagram(tmp_path):
    data = tmp_path / "payload.bin"
    data.write_bytes(bytes(i % 256 for i in range(B.STREAM_MTU)))
    main(["--own", "N0CALL", "send", "N0CALL", "--file", str(data)])
