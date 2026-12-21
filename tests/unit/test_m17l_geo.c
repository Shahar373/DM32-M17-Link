/* SPDX-License-Identifier: MIT */
/* Host tests for m17l_geo (RC2.3 Phase C1): the integer distance and bearing against the haversine formula in double
 * precision (the test only; the firmware code has no floating point), the longitude wrap, and the refusals. HOST */
#include "m17l_geo.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>

static int fails, checks;
#define CHECK(c) do { checks++; if (!(c)) { fails++; printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); } } while (0)

static const double R = 6371008.8, PI = 3.14159265358979323846;

static void ref(double la1, double lo1, double la2, double lo2, double *m, double *b)
{
    double p1 = la1 * PI / 180, p2 = la2 * PI / 180, dl = (lo2 - lo1) * PI / 180;
    double a = sin((p2 - p1) / 2) * sin((p2 - p1) / 2) + cos(p1) * cos(p2) * sin(dl / 2) * sin(dl / 2);
    *m = 2 * R * atan2(sqrt(a), sqrt(1 - a));
    double y = sin(dl) * cos(p2), x = cos(p1) * sin(p2) - sin(p1) * cos(p2) * cos(dl);
    *b = fmod(atan2(y, x) * 180 / PI + 360, 360);
}

static double angdiff(double a, double b)
{
    double d = fabs(a - b);
    return d > 180 ? 360 - d : d;
}

static int32_t e7(double d) { return (int32_t)llround(d * 1e7); }

/* the computed range within 0.5 % (+ 2 m) and the bearing within 1.5 degree of the haversine values */
static void near(double la1, double lo1, double la2, double lo2)
{
    double rm, rb;
    uint32_t m = 0;
    uint16_t b = 999;
    ref(la1, lo1, la2, lo2, &rm, &rb);
    bool ok = m17l_geo_range(e7(la1), e7(lo1), e7(la2), e7(lo2), &m, &b);
    CHECK(ok);
    if (!ok)
        return;
    CHECK(fabs(m - rm) <= rm * 0.005 + 2.0);
    CHECK(b < 360);
    if (rm > 50.0)               /* a bearing over a few metres is noise at 1e-7 degree */
        CHECK(angdiff(b, rb) <= 1.5);
    if (fabs(m - rm) > rm * 0.005 + 2.0 || (rm > 50.0 && angdiff(b, rb) > 1.5))
        printf("  (%f,%f)->(%f,%f): %u m %u deg, ref %.1f m %.1f deg\n", la1, lo1, la2, lo2, m, b, rm, rb);
}

int main(void)
{
    uint32_t m;
    uint16_t b;

    /* known pairs */
    near(32.0853, 34.7818, 31.7683, 35.2137);          /* Tel Aviv -> Jerusalem, about 54 km SE */
    CHECK(m17l_geo_range(e7(32.0853), e7(34.7818), e7(31.7683), e7(35.2137), &m, &b));
    CHECK(m > 53000 && m < 56000);
    CHECK(b >= 125 && b <= 133);
    near(51.5007, -0.1246, 51.5014, -0.1419);           /* across the prime meridian's neighbourhood, 1.2 km W */
    near(-33.8688, 151.2093, -33.8915, 151.2767);       /* southern hemisphere */
    near(0, 0, 0, 0.001);
    CHECK(m17l_geo_range(0, 0, 0, 0, &m, &b) && m == 0 && b == 0);

    /* each cardinal direction */
    CHECK(m17l_geo_range(0, 0, e7(0.01), 0, &m, &b) && b == 0);
    CHECK(m17l_geo_range(0, 0, 0, e7(0.01), &m, &b) && b == 90);
    CHECK(m17l_geo_range(0, 0, e7(-0.01), 0, &m, &b) && b == 180);
    CHECK(m17l_geo_range(0, 0, 0, e7(-0.01), &m, &b) && b == 270);

    /* the longitude wrap at +-180: a short hop, either side, either way */
    CHECK(m17l_geo_range(0, e7(179.99), 0, e7(-179.99), &m, &b) && m > 2200 && m < 2250 && b == 90);
    CHECK(m17l_geo_range(0, e7(-179.99), 0, e7(179.99), &m, &b) && m > 2200 && m < 2250 && b == 270);
    near(-16.5, 179.95, -16.6, -179.95);                /* Fiji across the antimeridian */
    near(52.0, -179.9, 52.1, 179.9);
    CHECK(m17l_geo_dlon_e7(e7(179.0), e7(-179.0)) == e7(2.0));
    CHECK(m17l_geo_dlon_e7(e7(-179.0), e7(179.0)) == -e7(2.0));
    CHECK(m17l_geo_dlon_e7(0, e7(180.0)) == e7(180.0));

    /* refusals */
    m = 7;
    b = 7;
    CHECK(!m17l_geo_range(e7(81), 0, e7(81.01), 0, &m, &b) && b == 7);            /* near a pole */
    CHECK(!m17l_geo_range(0, e7(181), 0, 0, &m, &b));                             /* out of range */
    CHECK(!m17l_geo_range(e7(32), e7(34), e7(40), e7(34), &m, &b) && m > M17L_GEO_RANGE_MAX_M);   /* 890 km */
    CHECK(!m17l_geo_range(0, 0, 0, 0, NULL, &b));

    /* random pairs up to about 450 km, |lat| <= 78 */
    srand(17);
    for (int i = 0; i < 200000; i++) {
        double la1 = (rand() / (double)RAND_MAX) * 156 - 78, lo1 = (rand() / (double)RAND_MAX) * 360 - 180;
        double d = (rand() / (double)RAND_MAX), dist = d * d * 3.0;    /* mostly short ranges */
        double ang = (rand() / (double)RAND_MAX) * 2 * PI;
        double la2 = la1 + dist * cos(ang), lo2 = lo1 + dist * sin(ang) / cos(la1 * PI / 180);
        if (la2 > 79.9 || la2 < -79.9)
            continue;
        if (lo2 > 180) lo2 -= 360;
        if (lo2 < -180) lo2 += 360;
        double rm, rb;
        ref(la1, lo1, la2, lo2, &rm, &rb);
        if (rm > 450000.0)
            continue;
        near(la1, lo1, la2, lo2);
        if (fails > 20)
            break;
    }

    printf("m17l_geo: %d checks, %d failed\n", checks, fails);
    return fails != 0;
}
