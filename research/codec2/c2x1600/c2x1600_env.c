// SPDX-License-Identifier: MIT
// Copyright (c) 2026 The DM32-M17-Link Authors
// Copied from c2fx 1.0.0 src/c2fx_envelope.c (Copyright (c) 2026 The c2fx Authors, MIT), unchanged except for the
// DFT: dft_paired takes the place of c2fx's dft_log_power2 (see c2x1600_env.h). Spec 6, revision 5 of c2fx: |A|^2 at
// the 256 bins of a 512-point DFT, the post filter in the log2 domain, the sum-preserving rescale, energy, bass boost,
// half-open band sums, square root and the first-harmonic scale. Used by the c2x1600 decoder only; c2fx's 3200 path
// is untouched.

#include "c2x1600_env.h"

#include "c2fx_dsp.h"
#include "c2fx_fxp.h"

#define SPECTRUM_BINS C2X1600_ENV_BINS

/* 0.275 in Q15. round(0.275 * 32768) = 9011. */
#define C2FX_BETA_Q15 9011

/* log2(1.96) in Q11. round(log2(1.96) * 2048) = 1988. Real value 1.96. */
#define C2FX_BASS_LOG2_Q11 1988

/* log2(0.032) in Q11. round(log2(0.032) * 2048) = -10170. Real value 0.032. */
#define C2FX_HARM1_LOG2_Q11 (-10170)

/* 1e-6 = 1125899907 * 2^-50. Relative error about 1.4e-10. */
#define C2FX_POWER_FLOOR_MANT 1125899907u
#define C2FX_POWER_FLOOR_EXP (-50)

/* gamma = 0.6. gamma^k in Q15, k = 1..10. k = 0 is exactly 1 and is not
 * multiplied. round(0.6^k * 32768).
 */
static const int16_t gamma_q15[C2FX_PRIV_LSP_ORDER + 1] = {
    32767, 19661, 11796, 7078, 4247, 2548, 1529, 917, 550, 330, 198
};

static uint32_t iabs32(int32_t x)
{
    if (x >= 0) {
        return (uint32_t)x;
    }
    return (uint32_t)(-(x + 1)) + 1u;
}

/* |X|^2 = mant * 2^exp, mant in [2^30, 2^31) or 0. */
static void mag2_norm(int32_t re, int32_t im, uint32_t *mant, int *exp)
{
    uint32_t ar = iabs32(re);
    uint32_t ai = iabs32(im);
    uint32_t peak = ar > ai ? ar : ai;
    int sh;
    uint32_t mag;
    int left;

    if (peak == 0u) {
        *mant = 0u;
        *exp = 0;
        return;
    }
    /* Bring the larger part into [2^14, 2^15) so the squares fit in 30 bits. */
    sh = 17 - c2fx_clz32(peak);
    if (sh > 0) {
        ar >>= sh;
        ai >>= sh;
    } else if (sh < 0) {
        ar <<= -sh;
        ai <<= -sh;
    }
    mag = ar * ar + ai * ai;
    left = c2fx_clz32(mag) - 1;
    *mant = mag << left;
    *exp = 2 * sh - left;
}

/* Both inputs normalized (or zero). Sum is normalized on output. */
static void add_norm(uint32_t *m0, int *e0, uint32_t m1, int e1)
{
    uint32_t a;
    uint32_t b;
    int ea;
    int eb;
    int d;
    uint64_t sum;
    int top;
    int sh;

    if (m1 == 0u) {
        return;
    }
    if (*m0 == 0u) {
        *m0 = m1;
        *e0 = e1;
        return;
    }
    a = *m0;
    ea = *e0;
    b = m1;
    eb = e1;
    if (eb > ea) {
        uint32_t tm = a;
        int te = ea;

        a = b;
        ea = eb;
        b = tm;
        eb = te;
    }
    d = ea - eb;
    if (d >= 32) {
        *m0 = a;
        *e0 = ea;
        return;
    }
    sum = (uint64_t)a + ((uint64_t)b >> d);
    top = 63 - c2fx_clz64(sum);
    sh = top - 30;
    if (sh > 0) {
        sum >>= sh;
    } else if (sh < 0) {
        sum <<= -sh;
    }
    *m0 = (uint32_t)sum;
    *e0 = ea + sh;
}

static int32_t log2_mag(uint32_t mant, int exp)
{
    if (mant == 0u) {
        return -(64 << 11);
    }
    return c2fx_log2_q11(mant) + exp * 2048;
}

/* log2(|A|^2) or log2(|A|^2 + 1e-6) of one DFT bin, given the bin's
 * accumulated (re, im). |A|^2 = |acc|^2 * 2^(-2*q).
 */
static int32_t log_power_of(int32_t re, int32_t im, int q, int floored)
{
    uint32_t mant;
    int exp;
    int true_exp;

    mag2_norm(re, im, &mant, &exp);
    true_exp = exp - 2 * q;
    if (floored) {
        add_norm(&mant, &true_exp, C2FX_POWER_FLOOR_MANT, C2FX_POWER_FLOOR_EXP);
    }
    return log2_mag(mant, true_exp);
}

/* cos(2*pi*i/512) in Q30, i = 0..511: round(cos * 2^30). Every entry is at least 0.01 from a rounding edge, so any
 * correct libm regenerates it exactly. sin(2*pi*i/512) is cos512[(i + 384) & 511]. 2 KB of flash. */
static const int32_t cos512[512] = {
    1073741824, 1073660973, 1073418433, 1073014240, 1072448455, 1071721163,
    1070832474, 1069782521, 1068571464, 1067199483, 1065666786, 1063973603,
    1062120190, 1060106826, 1057933813, 1055601479, 1053110176, 1050460278,
    1047652185, 1044686319, 1041563127, 1038283080, 1034846671, 1031254418,
    1027506862, 1023604567, 1019548121, 1015338134, 1010975242, 1006460100,
    1001793390, 996975812, 992008094, 986890984, 981625251, 976211688,
    970651112, 964944360, 959092290, 953095785, 946955747, 940673101,
    934248793, 927683790, 920979082, 914135678, 907154608, 900036924,
    892783698, 885396022, 877875009, 870221790, 862437520, 854523370,
    846480531, 838310216, 830013654, 821592095, 813046808, 804379079,
    795590213, 786681534, 777654384, 768510122, 759250125, 749875788,
    740388522, 730789757, 721080937, 711263525, 701339000, 691308855,
    681174602, 670937767, 660599890, 650162530, 639627258, 628995660,
    618269338, 607449906, 596538995, 585538248, 574449320, 563273883,
    552013618, 540670223, 529245404, 517740883, 506158392, 494499676,
    482766489, 470960600, 459083786, 447137835, 435124548, 423045732,
    410903207, 398698801, 386434353, 374111709, 361732726, 349299266,
    336813204, 324276419, 311690799, 299058239, 286380643, 273659918,
    260897982, 248096755, 235258165, 222384147, 209476638, 196537583,
    183568930, 170572633, 157550647, 144504935, 131437462, 118350194,
    105245103, 92124163, 78989349, 65842639, 52686014, 39521455,
    26350943, 13176464, 0, -13176464, -26350943, -39521455,
    -52686014, -65842639, -78989349, -92124163, -105245103, -118350194,
    -131437462, -144504935, -157550647, -170572633, -183568930, -196537583,
    -209476638, -222384147, -235258165, -248096755, -260897982, -273659918,
    -286380643, -299058239, -311690799, -324276419, -336813204, -349299266,
    -361732726, -374111709, -386434353, -398698801, -410903207, -423045732,
    -435124548, -447137835, -459083786, -470960600, -482766489, -494499676,
    -506158392, -517740883, -529245404, -540670223, -552013618, -563273883,
    -574449320, -585538248, -596538995, -607449906, -618269338, -628995660,
    -639627258, -650162530, -660599890, -670937767, -681174602, -691308855,
    -701339000, -711263525, -721080937, -730789757, -740388522, -749875788,
    -759250125, -768510122, -777654384, -786681534, -795590213, -804379079,
    -813046808, -821592095, -830013654, -838310216, -846480531, -854523370,
    -862437520, -870221790, -877875009, -885396022, -892783698, -900036924,
    -907154608, -914135678, -920979082, -927683790, -934248793, -940673101,
    -946955747, -953095785, -959092290, -964944360, -970651112, -976211688,
    -981625251, -986890984, -992008094, -996975812, -1001793390, -1006460100,
    -1010975242, -1015338134, -1019548121, -1023604567, -1027506862, -1031254418,
    -1034846671, -1038283080, -1041563127, -1044686319, -1047652185, -1050460278,
    -1053110176, -1055601479, -1057933813, -1060106826, -1062120190, -1063973603,
    -1065666786, -1067199483, -1068571464, -1069782521, -1070832474, -1071721163,
    -1072448455, -1073014240, -1073418433, -1073660973, -1073741824, -1073660973,
    -1073418433, -1073014240, -1072448455, -1071721163, -1070832474, -1069782521,
    -1068571464, -1067199483, -1065666786, -1063973603, -1062120190, -1060106826,
    -1057933813, -1055601479, -1053110176, -1050460278, -1047652185, -1044686319,
    -1041563127, -1038283080, -1034846671, -1031254418, -1027506862, -1023604567,
    -1019548121, -1015338134, -1010975242, -1006460100, -1001793390, -996975812,
    -992008094, -986890984, -981625251, -976211688, -970651112, -964944360,
    -959092290, -953095785, -946955747, -940673101, -934248793, -927683790,
    -920979082, -914135678, -907154608, -900036924, -892783698, -885396022,
    -877875009, -870221790, -862437520, -854523370, -846480531, -838310216,
    -830013654, -821592095, -813046808, -804379079, -795590213, -786681534,
    -777654384, -768510122, -759250125, -749875788, -740388522, -730789757,
    -721080937, -711263525, -701339000, -691308855, -681174602, -670937767,
    -660599890, -650162530, -639627258, -628995660, -618269338, -607449906,
    -596538995, -585538248, -574449320, -563273883, -552013618, -540670223,
    -529245404, -517740883, -506158392, -494499676, -482766489, -470960600,
    -459083786, -447137835, -435124548, -423045732, -410903207, -398698801,
    -386434353, -374111709, -361732726, -349299266, -336813204, -324276419,
    -311690799, -299058239, -286380643, -273659918, -260897982, -248096755,
    -235258165, -222384147, -209476638, -196537583, -183568930, -170572633,
    -157550647, -144504935, -131437462, -118350194, -105245103, -92124163,
    -78989349, -65842639, -52686014, -39521455, -26350943, -13176464,
    0, 13176464, 26350943, 39521455, 52686014, 65842639,
    78989349, 92124163, 105245103, 118350194, 131437462, 144504935,
    157550647, 170572633, 183568930, 196537583, 209476638, 222384147,
    235258165, 248096755, 260897982, 273659918, 286380643, 299058239,
    311690799, 324276419, 336813204, 349299266, 361732726, 374111709,
    386434353, 398698801, 410903207, 423045732, 435124548, 447137835,
    459083786, 470960600, 482766489, 494499676, 506158392, 517740883,
    529245404, 540670223, 552013618, 563273883, 574449320, 585538248,
    596538995, 607449906, 618269338, 628995660, 639627258, 650162530,
    660599890, 670937767, 681174602, 691308855, 701339000, 711263525,
    721080937, 730789757, 740388522, 749875788, 759250125, 768510122,
    777654384, 786681534, 795590213, 804379079, 813046808, 821592095,
    830013654, 838310216, 846480531, 854523370, 862437520, 870221790,
    877875009, 885396022, 892783698, 900036924, 907154608, 914135678,
    920979082, 927683790, 934248793, 940673101, 946955747, 953095785,
    959092290, 964944360, 970651112, 976211688, 981625251, 986890984,
    992008094, 996975812, 1001793390, 1006460100, 1010975242, 1015338134,
    1019548121, 1023604567, 1027506862, 1031254418, 1034846671, 1038283080,
    1041563127, 1044686319, 1047652185, 1050460278, 1053110176, 1055601479,
    1057933813, 1060106826, 1062120190, 1063973603, 1065666786, 1067199483,
    1068571464, 1069782521, 1070832474, 1071721163, 1072448455, 1073014240,
    1073418433, 1073660973,
};

/* One polynomial at bins b and 256 - b: the even-k and odd-k sums of its cos and sin products. */
static inline void poly_pair(const int32_t p[11], const int32_t c[11], const int32_t s[11], int32_t *er, int32_t *or_,
                             int32_t *ei, int32_t *oi)
{
    int32_t a = p[0], b = 0, d = 0, e = 0;

    for (int k = 1; k <= C2FX_PRIV_LSP_ORDER; k += 2) {
        b += c2fx_mulshr(p[k], c[k], 30);
        e += c2fx_mulshr(p[k], s[k], 30);
        a += c2fx_mulshr(p[k + 1], c[k + 1], 30);
        d += c2fx_mulshr(p[k + 1], s[k + 1], 30);
    }
    *er = a;
    *or_ = b;
    *ei = d;
    *oi = e;
}

/* c2fx's dft_log_power2 (the 11-tap polynomials den and num at the 256 bins of a 512-point DFT), changed in two ways:
 *   - cis(k * bin) comes from the exact table cos512, not from c2fx's per-bin rotation recurrence (which differs from
 *     the exact value by a few Q30 counts);
 *   - bins b and 256 - b are evaluated together. At pi - x, cos(k x) becomes (-1)^k cos(k x) and sin(k x) becomes
 *     -(-1)^k sin(k x), so the even-k and odd-k sums of one set of products give both bins: half the multiplies.
 * Each product is a Q30 product truncated alone, as in c2fx, so the result differs from c2fx's only through the cis
 * values and the truncation of the mirrored products: harmonic amplitudes within 8 counts of log2 in Q11
 * (test_c2x1600 check 9). */
static void dft_paired(const int32_t den[11], const int32_t num[11], int q,
                           int32_t out_den[SPECTRUM_BINS], int32_t out_num[SPECTRUM_BINS])
{
    {   /* bin 0: cis = 1, the plain sums */
        int32_t dr = 0, nr = 0;

        for (int k = 0; k <= C2FX_PRIV_LSP_ORDER; k++) {
            dr += den[k];
            nr += num[k];
        }
        out_den[0] = log_power_of(dr, 0, q, 1);
        out_num[0] = log_power_of(nr, 0, q, 0);
    }
    for (int bin = 1; bin <= SPECTRUM_BINS / 2; bin++) {
        int32_t c[C2FX_PRIV_LSP_ORDER + 1], s[C2FX_PRIV_LSP_ORDER + 1];
        int32_t er, or_, ei, oi;
        unsigned n = 0;

        for (int k = 1; k <= C2FX_PRIV_LSP_ORDER; k++) {
            n = (n + (unsigned)bin) & 511u;
            c[k] = cos512[n];
            s[k] = cos512[(n + 384u) & 511u];
        }
        /* 256 - bin: cos(k (pi - x)) = (-1)^k cos(k x), sin(k (pi - x)) = -(-1)^k sin(k x) */
        poly_pair(den, c, s, &er, &or_, &ei, &oi);
        out_den[bin] = log_power_of(er + or_, ei + oi, q, 1);
        if (bin < SPECTRUM_BINS / 2) {
            out_den[SPECTRUM_BINS - bin] = log_power_of(er - or_, oi - ei, q, 1);
        }
        poly_pair(num, c, s, &er, &or_, &ei, &oi);
        out_num[bin] = log_power_of(er + or_, ei + oi, q, 0);
        if (bin < SPECTRUM_BINS / 2) {
            out_num[SPECTRUM_BINS - bin] = log_power_of(er - or_, oi - ei, q, 0);
        }
    }
}

/* trunc((m ± 0.5) * w0 / r + 0.5) on the exact rational.
 * Grid: w0 scale = (128 + 7*index) / 40, and numer = 2*(m ± 0.5),
 * so the edge is (numer * (128 + 7*index) + 40) / 80.
 * Midpoint of two indices uses their sum: scale (256 + 7*sum) / 80,
 * edge (numer * (256 + 7*sum) + 80) / 160.
 * An exact integer stays that integer.
 */
static int band_edge(int numer, int key, int midpoint)
{
    int num = midpoint ? 256 + 7 * key : 128 + 7 * key;
    int div = midpoint ? 160 : 80;
    int edge = (numer * num + div / 2) / div;

    if (edge < 0) {
        return 0;
    }
    if (edge > SPECTRUM_BINS) {
        return SPECTRUM_BINS;
    }
    return edge;
}

static int harmonic_count(int key, int midpoint)
{
    if (!midpoint) {
        return 10240 / (128 + 7 * key);
    }
    return 20480 / (256 + 7 * key);
}

static int harm1_scaled(int key, int midpoint)
{
    /* Strictly below 150 Hz. Index 36 is 148.4 Hz, 37 is 151.2 Hz.
     * A midpoint sum of 73 is still under 150 Hz; 74 is over.
     */
    if (!midpoint) {
        return key <= 36;
    }
    return key <= 73;
}

static int16_t sat_q11(int32_t x)
{
    if (x > 32767) {
        return 32767;
    }
    if (x < -32768) {
        return -32768;
    }
    return (int16_t)x;
}

static int32_t half_q11(int32_t x)
{
    if (x >= 0) {
        return (x + 1) / 2;
    }
    return -((-x + 1) / 2);
}

void c2x1600_envelope(c2fx_priv_subframe *sub, int32_t log_den[SPECTRUM_BINS], int32_t log_num[SPECTRUM_BINS],
                      int32_t log_p[SPECTRUM_BINS])
{
    int32_t wide[C2FX_PRIV_LSP_ORDER + 1];
    int32_t gamma[C2FX_PRIV_LSP_ORDER + 1];
    int q;
    int32_t log_scale;
    int count;
    int scale_h1;

    for (int m = 0; m < C2FX_PRIV_MAX_HARMONICS; m++) {
        sub->amp_log2_q11[m] = 0;
    }
    /* log_den is not live until the DFT below. The LSP step borrows its
     * first 39 words for P, Q and the quadratic product.
     */
    c2fx_lsp_to_lpc(sub->lsp_q1, wide, &q, log_den);
    gamma[0] = wide[0];
    for (int k = 1; k <= C2FX_PRIV_LSP_ORDER; k++) {
        gamma[k] = c2fx_mulshr(wide[k], gamma_q15[k], 15);
    }

    dft_paired(wide, gamma, q, log_den, log_num);

    for (int bin = 0; bin < SPECTRUM_BINS; bin++) {
        int32_t diff = log_num[bin] - log_den[bin];
        int32_t beta_term = c2fx_mulshr(diff, C2FX_BETA_Q15, 15);

        /* log2(P') = -log2(|A|^2+eps) + beta * (log2(|Ag|^2) - log2(|A|^2+eps)). */
        log_p[bin] = -log_den[bin] + beta_term;
    }

    /* log2(P) = -log2(|A|^2 + eps). Rescale so sum(P') matches sum(P),
     * with 1e-4 added to each sum.
     */
    for (int bin = 0; bin < SPECTRUM_BINS; bin++) {
        log_den[bin] = -log_den[bin];
    }
    log_scale = c2fx_log2_sum(log_den, SPECTRUM_BINS, C2FX_SUM_EPS_LOG2_Q11) -
                c2fx_log2_sum(log_p, SPECTRUM_BINS, C2FX_SUM_EPS_LOG2_Q11);
    for (int bin = 0; bin < SPECTRUM_BINS; bin++) {
        log_p[bin] += log_scale;
        log_p[bin] += sub->energy_log2_q11;
    }
    for (int bin = 0; bin < 64; bin++) {
        log_p[bin] += C2FX_BASS_LOG2_Q11;
    }

    count = harmonic_count(sub->pitch_key, sub->pitch_mid);
    if (count > C2FX_PRIV_MAX_HARMONICS) {
        count = C2FX_PRIV_MAX_HARMONICS;
    }
    sub->count = count;
    scale_h1 = harm1_scaled(sub->pitch_key, sub->pitch_mid);
    for (int m = 1; m <= count; m++) {
        int lo = band_edge(2 * m - 1, sub->pitch_key, sub->pitch_mid);
        int hi = band_edge(2 * m + 1, sub->pitch_key, sub->pitch_mid);
        int32_t log_amp;

        if (hi <= lo) {
            sub->amp_log2_q11[m - 1] = -32768;
            continue;
        }
        log_amp = half_q11(c2fx_log2_sum(log_p + lo, hi - lo, -(64 << 11)));
        if (m == 1 && scale_h1) {
            log_amp += C2FX_HARM1_LOG2_Q11;
        }
        sub->amp_log2_q11[m - 1] = sat_q11(log_amp);
    }
}
