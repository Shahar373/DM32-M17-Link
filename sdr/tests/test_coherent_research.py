"""EXPERIMENTAL coherent receiver (sdr/research/coherent): self-checks only. SYNTHETIC; not a performance claim."""
import pathlib
import sys

import numpy as np
import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "research"))

coherent = pytest.importorskip("coherent")
from coherent import acquire as A, characterize as C, frames as F, rx as R  # noqa: E402
from coherent.trellis import Trellis  # noqa: E402


@pytest.fixture(scope="module")
def burst():
    b = F.burst("TEST 008 hello")
    z, c0 = F.tx_baseband(b.sym)
    return b, z, c0


def test_not_imported_by_production():
    root = pathlib.Path(__file__).resolve().parents[1] / "m17link_sdr"
    assert not [p for p in root.rglob("*.py") if "coherent" in p.read_text(encoding="utf-8")]


def test_head_is_preamble_then_sync():
    h = F.known_head()
    assert len(h) == 200 and list(h[:4]) == [3, -3, 3, -3]


def test_trellis_noiseless_decodes_exactly(burst):
    b, z, c0 = burst
    tr = Trellis(4)
    h = F.known_head()
    k0 = R.HEAD - 2
    st = tr.start_state(h[k0 - 1:k0 + 2], R.head_phase_index(h, k0 - 1))
    dec, _ = tr.viterbi(z, c0 + k0 * 10, len(b.sym) - R.HEAD - 4, st)
    assert np.mean(dec != b.sym[R.HEAD:R.HEAD + len(dec)]) < 0.01


def test_noiseless_chain_recovers_the_message(burst):
    b, z, c0 = burst
    llr = R.decode_symbols(Trellis(4), z, c0, b.nframes, scale=20.0)
    body, info = R.frames_to_text(llr, b.nframes, 0.3)
    assert info["lsf_ok"] and body == b.payload


def test_acquisition_and_decode_with_offset_and_phase(burst):
    b, z, c0 = burst
    rng = np.random.default_rng(5)
    zz = np.concatenate([np.zeros(5000, complex), z, np.zeros(9000, complex)])
    zz = zz * np.exp(1j * (0.7 + 2 * np.pi * 2200 * np.arange(len(zz)) / F.FS))
    zz = zz + rng.normal(0, np.sqrt(0.5 * 10 / 10 ** 1.8), (len(zz), 2)).view(complex).ravel()   # Es/N0 18 dB
    out = R.receive(zz)
    assert any(q["body"] == b.payload for q in out)
    d = out[0]["det"]
    assert abs(d.df_hz - 2200) < 5


def test_model_fit_recovers_deviation_scale(burst):
    b, _, _ = burst
    tx = F.TxModel(dev_scale=1.06)
    z0, _ = F.tx_baseband(b.sym, tx)
    rng = np.random.default_rng(1)
    zz = np.concatenate([np.zeros(6000, complex), z0, np.zeros(9000, complex)])
    zz = zz * np.exp(1j * (1.0 + 2 * np.pi * 900 * np.arange(len(zz)) / F.FS))
    zz = zz + rng.normal(0, np.sqrt(0.5 * 10 / 10 ** 2.5), (len(zz), 2)).view(complex).ravel()
    rep = C.characterise_known(zz.astype(np.complex64), 48000.0, 0.0, b.sym)
    assert abs(rep["bursts"][0]["fit"]["dev_scale"] - 1.06) <= 0.02
