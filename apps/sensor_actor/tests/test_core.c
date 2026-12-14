/*
 * Host unit tests for the platform-independent Sensor Actor logic:
 * histogram bins, simulated sensor, sample ring, per-tick statistics,
 * published snapshot and the sensor_info_t conversion.
 */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "sensor_core.h"
#include "sensor_platform.h"

static int failures;

#define CHECK(cond) do { \
    if (!(cond)) { \
        failures++; \
        fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
    } \
} while (0)

static void test_hist_bins(void)
{
    CHECK(sensor_hist_bin(-5) == 0);
    CHECK(sensor_hist_bin(0) == 0);
    CHECK(sensor_hist_bin(999) == 0);
    CHECK(sensor_hist_bin(1000) == 1);
    CHECK(sensor_hist_bin(1999) == 1);
    CHECK(sensor_hist_bin(2000) == 2);
    CHECK(sensor_hist_bin(4999) == 2);
    CHECK(sensor_hist_bin(5000) == 3);
    CHECK(sensor_hist_bin(999999) == 9);
    CHECK(sensor_hist_bin(1000000) == 10);
    CHECK(sensor_hist_bin(9999999) == 12);
    CHECK(sensor_hist_bin(10000000) == 13);
    CHECK(sensor_hist_bin((int64_t)5e9) == 13);
    CHECK(SENSOR_HIST_BINS == 14);
}

static void test_sim(void)
{
    sensor_sim_t a, b;
    int spikes = 0, max_abs = 0;
    sensor_sim_init(&a, 1000, 42);
    sensor_sim_init(&b, 1000, 42);
    for (int i = 0; i < 4000; i++) {
        int32_t v = sensor_sim_read(&a);
        CHECK(v == sensor_sim_read(&b));            /* deterministic */
        if (abs(v) > max_abs) max_abs = abs(v);
        if (abs(v) >= 900) spikes++;
    }
    CHECK(max_abs <= 1900);
    CHECK(max_abs >= 1700);                          /* the spike must show up */
    CHECK(spikes >= 6 && spikes <= 12);              /* 3-sample spike every 1.7 s */
    CHECK(a.n == 4000);
}

static void test_ring(void)
{
    sensor_ring_t r;
    sensor_sample_t s, out[300];
    uint64_t cursor = 1, lost = 0;
    uint32_t n;

    CHECK(sensor_ring_init(&r, 8) == 0);              /* 256 slots */
    CHECK(sensor_ring_init(&r, 2) == -1);             /* too small */

    memset(&s, 0, sizeof(s));
    for (uint64_t i = 0; i < 3; i++) {
        s.value = (int32_t)i;
        CHECK(sensor_ring_push(&r, &s) == i + 1);
    }
    CHECK(sensor_ring_available(&r, 1) == 3);
    n = sensor_ring_read(&r, &cursor, out, 300, &lost);
    CHECK(n == 3 && cursor == 4 && lost == 0);
    CHECK(out[0].value == 0 && out[2].value == 2);
    n = sensor_ring_read(&r, &cursor, out, 300, &lost);
    CHECK(n == 0 && cursor == 4);

    /* fill past the end: seq 4..300 -> 300 samples pushed, ring keeps 45..300 */
    for (uint64_t i = 4; i <= 300; i++) {
        s.value = (int32_t)i;
        sensor_ring_push(&r, &s);
    }
    n = sensor_ring_read(&r, &cursor, out, 300, &lost);
    CHECK(n == 256);                                  /* limited by the caller's max */
    CHECK(out[0].value == 45 && out[255].value == 300);
    CHECK(lost == 45 - 4);                            /* 4..44 were overwritten */
    CHECK(cursor == 301);
    CHECK(sensor_ring_available(&r, 301) == 0);

    /* Small reads advance in order without dropping still-buffered data. */
    for (uint64_t i = 301; i <= 310; i++) {
        s.value = (int32_t)i;
        sensor_ring_push(&r, &s);
    }
    cursor = 301;
    n = sensor_ring_read(&r, &cursor, out, 4, &lost);
    CHECK(n == 4 && out[0].value == 301 && out[3].value == 304 && cursor == 305);
    CHECK(out[0].seq == 301 && out[3].seq == 304);
    n = sensor_ring_read(&r, &cursor, out, 4, &lost);
    CHECK(n == 4 && out[0].seq == 305 && out[3].seq == 308);
    n = sensor_ring_read(&r, &cursor, out, 4, &lost);
    CHECK(n == 2 && out[0].seq == 309 && out[1].seq == 310 && cursor == 311);
    CHECK(lost == 45 - 4);

    /* reader that starts in the future (ring restarted) reads nothing */
    cursor = 5000;
    n = sensor_ring_read(&r, &cursor, out, 4, &lost);
    CHECK(n == 0 && cursor == 311);
    sensor_ring_destroy(&r);
}

static void test_stats(void)
{
    sensor_stats_t st;
    sensor_sample_t s;
    const int64_t P = 1000000;
    uint32_t flags;

    sensor_stats_init(&st, (uint64_t)P, 900, 10);
    st.grid_ns = 5000000000ll;
    st.stale_pulses = 7;

    /* ten perfectly on-time ticks */
    for (int i = 0; i < 10; i++) {
        flags = sensor_stats_tick(&st, &s, st.grid_ns, 1000 * (uint64_t)(i + 1), 2000, 10, 0);
        CHECK(((flags & SENSOR_TICK_WINDOW_DONE) != 0) == (i == 9));   /* window of 10 */
        CHECK(s.seq == (uint64_t)i + 1);
    }
    CHECK(st.n == 10 && st.windows == 1);
    CHECK(st.lat_min == 0 && st.lat_max == 0);
    CHECK(st.jit_min == 0 && st.jit_max == 0);
    CHECK(st.hist[0] == 10 && st.hist_total == 10);
    CHECK(st.missed == 0 && st.threshold_events == 0 && st.actuator == 0);
    CHECK((s.flags & SENSOR_SAMPLE_WINDOW_END) != 0);

    /* a tick that is one and a half periods late: one missed period */
    flags = sensor_stats_tick(&st, &s, st.grid_ns + P + P / 2, 0, 2000, 950, 0);
    CHECK(flags == SENSOR_TICK_THRESHOLD);
    CHECK(st.missed == 1);
    CHECK(st.lat_max == P + P / 2);
    CHECK(st.hist[10] == 1);                             /* 1.5 ms -> bin [1 ms, 2 ms) */
    CHECK(st.jit_max == P + P / 2);                       /* interval was 2.5 periods */
    CHECK(st.threshold_events == 1 && st.actuator == 1000);
    CHECK(st.grid_ns == 5000000000ll + 12 * P);          /* grid skipped the missed period */

    /* back on the new grid: latency 0 again; the interval was only half a period */
    flags = sensor_stats_tick(&st, &s, st.grid_ns, 0, 2000, 100, 0);
    CHECK(flags == 0);
    CHECK(st.jit_min == -P / 2 && st.jit_max == P + P / 2);
    CHECK(st.lat_min == 0);
    CHECK(st.actuator == 500);                            /* decays */
    CHECK(st.n == 12);
}

static void test_publish_and_info(void)
{
    sensor_stats_pub_t pub;
    sensor_stats_t st, copy;
    sensor_info_t info;
    sensor_sample_t s;
    sensor_config_t cfg = { 1000, 100, 900, 50 };

    sensor_stats_pub_init(&pub);
    sensor_stats_snapshot(&pub, &copy);
    CHECK(copy.n == 0 && copy.hist_total == 0);
    sensor_stats_init(&st, 1000000, 900, 100);
    st.grid_ns = 0;
    for (int i = 0; i < 100; i++) {
        sensor_stats_tick(&st, &s, (int64_t)i * 1000000 + 250, 0, 1000, 1, 0);
    }
    sensor_stats_publish(&pub, &st);
    sensor_stats_snapshot(&pub, &copy);
    CHECK(copy.n == 100 && copy.lat_min == 250 && copy.lat_max == 250);
    CHECK(copy.jit_min == 0 && copy.jit_max == 0);
    CHECK(copy.lat_sum == 25000.0);

    sensor_info_from_stats(&info, &copy, &cfg, 1000000000ull, 1000000, 50, -1, 4);
    CHECK(info.magic == SENSOR_INFO_MAGIC);
    CHECK(info.lat_mean_ns == 250.0 && info.lat_stddev_ns == 0.0);
    CHECK(info.jit_mean_ns == 0.0 && info.jit_stddev_ns == 0.0);
    CHECK(info.hist[0] == 100);
    CHECK(info.config.rate_hz == 1000 && info.rt_priority == 50);
    CHECK(info.pinned_cpu == -1 && info.cpu_count == 4);
    CHECK(info.clock_period_ns == 1000000 && info.cycles_per_sec == 1000000000ull);
    CHECK(info.samples_produced == 100 && info.windows == 1);
}

static void test_cycles_conversion(void)
{
    /* the QNX implementation uses a split multiply; exercise it with a large value */
    uint64_t cps = 3000000000ull;
    CHECK(sp_cycles_to_ns(3000000000ull, cps) == 1000000000ll);
    CHECK(sp_cycles_to_ns(1500000000ull, cps) == 500000000ll);
    CHECK(sp_cycles_to_ns(3ull, cps) == 1);
    CHECK(sp_cycles_to_ns(90000000000ull, cps) == 30000000000ll);
}

int main(void)
{
    test_hist_bins();
    test_sim();
    test_ring();
    test_stats();
    test_publish_and_info();
    test_cycles_conversion();
    if (failures) {
        fprintf(stderr, "test_core: %d FAILURE(S)\n", failures);
        return EXIT_FAILURE;
    }
    printf("test_core: all checks passed\n");
    return EXIT_SUCCESS;
}
