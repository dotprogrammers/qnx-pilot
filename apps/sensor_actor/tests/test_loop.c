/*
 * Host integration test: runs the real sampling loop (sensor_rt_main) with the
 * POSIX stand-in for the QNX timer/pulse layer at 1 kHz and 2 kHz and checks
 * the statistics, the ring contents, the window pulses and the stop path.
 */
#include <math.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "sensor_core.h"
#include "sensor_rtic.h"
#include "sensor_platform.h"

static int failures;
#define CHECK(cond) do { \
    if (!(cond)) { \
        failures++; \
        fprintf(stderr, "FAIL %s:%d: %s\n", __FILE__, __LINE__, #cond); \
    } \
} while (0)

typedef struct {
    sensor_rt_t *rt;
    int rc;
} thread_arg_t;

static void *rt_thread(void *arg)
{
    thread_arg_t *a = arg;
    a->rc = sensor_rt_main(a->rt);
    return NULL;
}

static void msleep(int ms)
{
    struct timespec ts = { ms / 1000, (long)(ms % 1000) * 1000000L };
    nanosleep(&ts, NULL);
}

static void run_loop(uint32_t rate_hz, double seconds, int with_window_pulses)
{
    sensor_rt_t rt;
    sensor_config_t cfg = { rate_hz, 100, 900, 0 };
    pthread_t tid;
    thread_arg_t arg = { &rt, -99 };
    sensor_stats_t st;
    int chid, coid, nchid = -1, ncoid = -1;
    int window_pulses = 0, bad_codes = 0, last_value = 0;

    sensor_rt_init(&rt, &cfg, 0);
    rt.seed = 7;
    chid = sp_channel_create();
    coid = sp_connect_self(chid);
    CHECK(chid >= 0 && coid >= 0);
    rt.chid = chid;
    rt.coid = coid;
    if (with_window_pulses) {
        nchid = sp_channel_create();
        ncoid = sp_connect_self(nchid);
        rt.notify_coid = ncoid;
        rt.notify_priority = -1;
    }
    CHECK(sensor_ring_init(&rt.ring, SENSOR_RING_ORDER) == 0);
    CHECK(pthread_create(&tid, NULL, rt_thread, &arg) == 0);

    /* Run until the loop has produced `target` samples (bounded by a generous
     * timeout: the host is not a real-time kernel and may stall for many
     * milliseconds), collecting the window pulses meanwhile. */
    const uint64_t target = (uint64_t)(rate_hz * seconds);
    int64_t t0 = sp_monotonic_ns();
    while (sp_monotonic_ns() - t0 < 5000000000ll) {
        int code, value;
        if (with_window_pulses) {
            while (sp_receive_pulse_nonblock(nchid, &code, &value) == 0) {
                window_pulses++;
                if (code != SENSOR_PULSE_WINDOW || value != last_value + 1) {
                    bad_codes++;
                }
                last_value = value;
            }
        }
        sensor_stats_snapshot(&rt.stats, &st);
        uint64_t histogram_total = 0;
        for (uint32_t i = 0; i < SENSOR_HIST_BINS; ++i) {
            histogram_total += st.hist[i];
        }
        CHECK(st.n == histogram_total && st.n == st.hist_total);
        CHECK(st.windows == st.n / cfg.window);
        if (st.n >= target) {
            break;
        }
        msleep(2);
    }

    sensor_stats_snapshot(&rt.stats, &st);
    CHECK(atomic_load(&rt.running) == 1);
    CHECK(st.n >= target);                                   /* produced the requested samples */
    CHECK(st.windows == st.n / 100);
    CHECK(st.lat_max < 200000000 && st.lat_min > -200000000);  /* sanity: within +-200 ms */
    CHECK(st.hist_total == st.n);
    CHECK(st.work_max >= 0);
    CHECK(st.threshold_events > 0);         /* the simulated spike fired the actor */
    CHECK(st.reaction_max >= 0);
    CHECK(st.jit_min <= 0 && st.jit_max >= 0);

    /* Read a snapshot of the available ring in order through small batches. */
    {
        sensor_sample_t buf[7];
        uint64_t cursor = 1, lost = 0;
        uint32_t got, total = 0, window_ends = 0, last_seq = 0, first_seq = 0;
        int ordered = 1;
        while ((got = sensor_ring_read(&rt.ring, &cursor, buf, 7, &lost)) > 0) {
            for (uint32_t i = 0; i < got; i++) {
                if (first_seq == 0) {
                    first_seq = (uint32_t)buf[i].seq;
                } else if (buf[i].seq != (uint64_t)last_seq + 1u) {
                    ordered = 0;
                }
                last_seq = (uint32_t)buf[i].seq;
                if (buf[i].flags & SENSOR_SAMPLE_WINDOW_END) {
                    window_ends++;
                    CHECK(buf[i].seq % 100 == 0);
                }
                CHECK(buf[i].cycles != 0);
                CHECK(buf[i].value >= -1900 && buf[i].value <= 1900);
            }
            total += got;
        }
        CHECK(ordered);
        CHECK(total == last_seq - first_seq + 1u);
        CHECK(last_seq >= (uint32_t)st.n);             /* everything produced so far */
        CHECK(window_ends == total / 100);
    }

    /* stop path: the STOP pulse wakes the thread out of its blocking receive */
    atomic_store(&rt.stop, 1);
    CHECK(sp_send_pulse(coid, -1, SENSOR_PULSE_STOP, 0) == 0);
    CHECK(pthread_join(tid, NULL) == 0);
    CHECK(arg.rc == 0);
    CHECK(atomic_load(&rt.running) == 0);
    if (with_window_pulses) {
        int code, value;
        while (sp_receive_pulse_nonblock(nchid, &code, &value) == 0) {
            ++window_pulses;
            CHECK(code == SENSOR_PULSE_WINDOW && value == window_pulses);
        }
        sensor_stats_snapshot(&rt.stats, &st);
        CHECK(bad_codes == 0);
        CHECK(window_pulses == (int)st.windows);
        sp_connect_detach(ncoid);
        sp_channel_destroy(nchid);
    }
    sensor_ring_destroy(&rt.ring);
    sp_connect_detach(coid);
    sp_channel_destroy(chid);
    printf("  %u Hz: %llu samples, %llu windows, %d window pulses, lat max %lld ns, jit max %lld ns, missed %llu, threshold events %llu\n",
           rate_hz, (unsigned long long)st.n, (unsigned long long)st.windows, window_pulses,
           (long long)st.lat_max, (long long)st.jit_max, (unsigned long long)st.missed,
           (unsigned long long)st.threshold_events);
}

int main(void)
{
    printf("test_loop: 1 kHz with window pulses\n");
    run_loop(1000, 0.5, 1);
    printf("test_loop: 2 kHz\n");
    run_loop(2000, 0.25, 0);
    if (failures) {
        fprintf(stderr, "test_loop: %d FAILURE(S)\n", failures);
        return EXIT_FAILURE;
    }
    printf("test_loop: all checks passed\n");
    return EXIT_SUCCESS;
}
