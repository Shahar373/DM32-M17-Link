"""G-6 defensive validation of the receiver's loss metadata (SYNTHETIC inputs; no radio, no SDR)."""
import pytest

from m17link_vgw.core.voice import VoiceService
from m17link_vgw.radio.base import RxFrame

S = VoiceService.sanitize_rx
GOOD = {"frames_span": 100, "frames_ok": 90, "frames_untrusted": 4, "frames_missing": 6, "duplicates": 0, "out_of_order": 1,
        "frames_lead_missing": 2, "frames_lost_min": 8, "tail_unknown": True, "eos_seen": False}


def frame(rx):
    return RxFrame("voice", "N0CALL", "ALL", voice_frames=b"\0" * 8, voice_mode=3200, voice_rx=rx)


def test_a_plausible_record_is_kept_and_tail_unknown_is_preserved():
    out, bad = S(dict(GOOD), 100)
    assert bad == [] and out["valid"] and out["frames_missing"] == 6 and out["tail_unknown"] is True
    out, _ = S(dict(GOOD, tail_unknown=False, eos_seen=True), 100)
    assert out["tail_unknown"] is False


def test_a_missing_tail_flag_reads_as_unknown_never_as_complete():
    g = dict(GOOD); g.pop("tail_unknown")
    assert S(g, 100)[0]["tail_unknown"] is True


@pytest.mark.parametrize("bad", [10**9, -1, 1.5, float("nan"), "100", True, None.__class__])
def test_an_implausible_count_is_dropped_not_trusted(bad):
    out, why = S(dict(GOOD, frames_missing=bad), 100)
    assert out["frames_missing"] is None and not out["valid"] and why


def test_a_span_that_disagrees_with_the_delivered_frames_is_refused():
    out, why = S(dict(GOOD, frames_span=60000, frames_missing=59000), 100)
    assert out["frames_span"] is None and out["frames_missing"] is None and not out["valid"]


def test_classes_that_exceed_the_span_are_refused():
    out, why = S(dict(GOOD, frames_ok=100, frames_untrusted=100, frames_missing=100), 100)
    assert out["frames_ok"] is None and not out["valid"]


def test_measured_and_inferred_loss_are_kept_apart():
    st = VoiceService._with_rx_loss({"lost": 3}, frame(dict(GOOD)), 100)
    assert st["loss"]["measured"] == 6 and st["loss"]["inferred"] == 3 and st["lost"] == 9 and st["rx_valid"]
    assert st["loss"]["tail_unknown"] is True and st["loss"]["lead"] == 2


def test_refused_metadata_leaves_measured_unknown_and_keeps_the_engine_figure():
    st = VoiceService._with_rx_loss({"lost": 3}, frame(dict(GOOD, frames_span=10**8, frames_missing=10**8)), 100)
    assert st["loss"]["measured"] is None and st["loss"]["inferred"] == 3 and st["lost"] == 3
    assert st["rx_valid"] is False and st["rx_anomalies"] and "refused" in st["loss"]["basis"]


def test_the_sanitiser_never_grows_with_the_input():
    out, _ = S({k: 10**12 for k in GOOD} | {"junk": "x" * 10**6}, 100)
    assert len(repr(out)) < 1000
