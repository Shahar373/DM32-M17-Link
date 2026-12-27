# SPDX-License-Identifier: MIT
"""Model of the DM-32UV's receive path, from the antenna to the 8 kHz samples the firmware gets.

SYNTHETIC. Sources of each figure: SIGNAL_CHAIN.md. The channel filter's skirt and the copy's phase are assumptions.
"""
import numpy as np
from scipy import signal as ss

FS = 48000          # rate of the model's IQ
FT = 8000           # rate of the firmware's samples
COUNTS_PER_HZ = 5.85
AUDIO_HZ = np.array([0, 10, 50, 100, 1000, 2000, 2500, 3000, 3300, 3600, 4000, FS / 2])
AUDIO_DB = np.array([.8, .8, .6, .6, 0, -.1, -1.4, -4.1, -12.4, -32.8, -60, -90])   # m17.md 5.4


def cpfsk(levels_hz, sps, fs=FS):
    """Constant-envelope signal: one frequency for each symbol, continuous phase."""
    f = np.repeat(np.asarray(levels_hz, float), sps)
    return np.exp(2j * np.pi * np.cumsum(f) / fs)


def add_noise(x, cn0_db, rng, fs=FS):
    sd = np.sqrt(10 ** (-cn0_db / 10) * fs / 2)
    return x + sd * (rng.standard_normal(len(x)) + 1j * rng.standard_normal(len(x)))


def channel_taps(edge_hz, skirt=1.5, fs=FS, ntaps=257):
    """0.1 dB to edge_hz each side, stopped at skirt * edge (skirt ASSUMED)."""
    mid = edge_hz * (1 + skirt) / 2
    width = edge_hz * (skirt - 1)
    beta = ss.kaiser_beta(ss.kaiser_atten(ntaps, width / (fs / 2)))
    return ss.firwin(ntaps, mid, window=("kaiser", beta), fs=fs)


def enbw(taps, fs=FS):
    return fs * np.sum(taps ** 2) / np.sum(taps) ** 2


def if_filter(x, edge_hz, skirt=1.5):
    return ss.oaconvolve(x, channel_taps(edge_hz, skirt), mode="same")


def discriminator(x, fs=FS):
    d = np.angle(x[1:] * np.conj(x[:-1])) * fs / (2 * np.pi)
    return np.concatenate([d[:1], d])


def firmware_samples(disc_hz, gain=1.0, clip=True, flat=False, highpass_hz=0.0, adc_noise_hz=0.0, rng=None):
    """Discriminator output to int16 counts at 8 kHz; gain scales the measured counts per Hz.

    highpass_hz: first-order loss of slow frequency, what an AFC loop or an AC coupling would do.
    """
    n = len(disc_hz)
    f = np.fft.rfftfreq(n, 1 / FS)
    h = 10 ** (np.interp(f, AUDIO_HZ, AUDIO_DB) / 20)
    if flat:
        h = np.where(f < 2000, 1.0, h)
    spec = np.fft.rfft(disc_hz) * h
    y = np.fft.irfft(spec, n)[::FS // FT]
    if highpass_hz:
        b, a = ss.butter(1, highpass_hz, "high", fs=FT)
        y = ss.lfilter(b, a, y)
    if adc_noise_hz:
        y = y + adc_noise_hz * rng.standard_normal(len(y))
    c = np.round(y * COUNTS_PER_HZ * gain)
    return np.clip(c, -32768, 32767) if clip else c


def rebuilt_iq(counts, gain=1.0, scale=COUNTS_PER_HZ, fs=FT):
    """Hard-limited IQ from the frequency samples: add them up to a phase, take exp(j phase)."""
    return np.exp(2j * np.pi * np.cumsum(counts / (scale * gain)) / fs)


def tone_energies(z, tones_hz, sps, nsym, fs=FT, start=0):
    """Energy of each tone in each symbol (noncoherent matched filters)."""
    z = z[start:start + sps * nsym].reshape(nsym, sps)
    t = np.arange(sps) / fs
    ref = np.exp(-2j * np.pi * np.outer(t, tones_hz))
    return np.abs(z @ ref) ** 2


def symbol_means(counts, sps, nsym, gain=1.0, start=0):
    """Mean frequency of each symbol in Hz: the matched filter behind a discriminator."""
    return counts[start:start + sps * nsym].reshape(nsym, sps).mean(1) / (COUNTS_PER_HZ * gain)


def level_audio(counts, upto_hz=2200.0, fs=FT):
    """Undo the measured response below upto_hz (an ideal calibration of the copy)."""
    f = np.fft.rfftfreq(len(counts), 1 / fs)
    db = np.interp(f, AUDIO_HZ, AUDIO_DB)
    db = np.where(f < upto_hz, db, np.interp(upto_hz, AUDIO_HZ, AUDIO_DB))
    return np.fft.irfft(np.fft.rfft(counts) * 10 ** (-db / 20), len(counts))


def rrc(beta=.2, sps=FS // 4800, span=12):
    """The chip's fixed transmit pulse (root raised cosine, m17.md 6.3 puts it near 0.2), unit gain for a held level."""
    t = np.arange(-span * sps, span * sps + 1) / sps
    with np.errstate(divide="ignore", invalid="ignore"):
        h = (np.sin(np.pi * t * (1 - beta)) + 4 * beta * t * np.cos(np.pi * t * (1 + beta))) / (np.pi * t * (1 - (4 * beta * t) ** 2))
    h[len(t) // 2] = 1 + beta * (4 / np.pi - 1)
    bad = ~np.isfinite(h)
    h[bad] = beta / np.sqrt(2) * ((1 + 2 / np.pi) * np.sin(np.pi / 4 / beta) + (1 - 2 / np.pi) * np.cos(np.pi / 4 / beta))
    return h / h.sum() * sps


def chip_tx(levels, dev_outer_hz, repeat=1, beta=.2):
    """What the transmitter sends for symbol levels (+-1, +-3), each repeated: frequency in Hz at FS."""
    up = np.zeros(len(levels) * repeat * (FS // 4800))
    up[::FS // 4800] = np.repeat(np.asarray(levels, float), repeat)
    h = rrc(beta)
    return ss.oaconvolve(up, h, mode="full")[len(h) // 2:len(h) // 2 + len(up)] * dev_outer_hz / 3
