/*
 * Sensor Actor — platform-independent core: sample ring, simulated sensor,
 * per-tick statistics and histogram. No QNX headers here; this file is built
 * for the QNX target and also by the host unit tests.
 */
#ifndef SENSOR_CORE_H
#define SENSOR_CORE_H

#include <stdint.h>
#include <stdatomic.h>

#include "sensor_actor.h"

#ifdef __cplusplus
extern "C" {
#endif

/* ------------------------------------------------------------------------ */
/* Simulated sensor: a 50 Hz sine plus noise, with a spike every ~1.7 s so   */
/* the "actor" (threshold detector) fires regularly in the demo.            */
/* ------------------------------------------------------------------------ */

typedef struct sensor_sim {
    uint32_t lcg;        /* xorshift-style state for the noise generator */
    uint64_t n;          /* sample counter */
    uint32_t amp;        /* sine amplitude in counts */
    uint32_t freq_mHz;   /* sine frequency in millihertz (50000 = 50 Hz) at rate_hz */
    uint32_t rate_hz;
} sensor_sim_t;

void    sensor_sim_init(sensor_sim_t *sim, uint32_t rate_hz, uint32_t seed);
int32_t sensor_sim_read(sensor_sim_t *sim);   /* one ADC conversion (pure, deterministic) */

/* ------------------------------------------------------------------------ */
/* Single-producer / multi-reader ring of samples. The sampling thread is   */
/* the only producer; readers (resource manager) never consume, they keep   */
/* their own cursor and detect overwrite via the head distance.             */
/* ------------------------------------------------------------------------ */

typedef struct sensor_ring_slot sensor_ring_slot_t;

typedef struct sensor_ring {
    uint32_t          order;    /* size = 1 << order */
    uint32_t          mask;
    _Atomic uint64_t  head;     /* number of samples ever pushed */
    sensor_ring_slot_t *slots;    /* 1 << order entries */
} sensor_ring_t;

int            sensor_ring_init(sensor_ring_t *r, uint32_t order);
void           sensor_ring_destroy(sensor_ring_t *r);
static inline uint64_t sensor_ring_head(const sensor_ring_t *r)
{
    return atomic_load_explicit(&r->head, memory_order_acquire);
}
/* Producer: publish one sample. Returns the 1-based sequence number assigned. */
uint64_t       sensor_ring_push(sensor_ring_t *r, const sensor_sample_t *s);
/*
 * Copy up to `max` samples starting at `*cursor` (the next sequence number to
 * read) into `out`, and advance `*cursor`. If the reader lagged behind the
 * ring, the cursor is moved to the oldest sample still available and the
 * number of skipped samples is added to `*lost`. Returns the number copied.
 */
uint32_t       sensor_ring_read(sensor_ring_t *r, uint64_t *cursor, sensor_sample_t *out,
                                uint32_t max, uint64_t *lost);
/* Number of samples currently available for a reader whose next cursor is `cursor`. */
static inline uint64_t sensor_ring_available(const sensor_ring_t *r, uint64_t cursor)
{
    uint64_t next = sensor_ring_head(r) + 1u;
    return (next > cursor) ? next - cursor : 0;
}

/* ------------------------------------------------------------------------ */
/* Per-tick statistics, written only by the sampling thread and published    */
/* to other threads through a triple buffer (sensor_stats_snapshot).              */
/* ------------------------------------------------------------------------ */

typedef struct sensor_stats {
    /* configuration */
    uint64_t period_ns;
    int32_t  threshold;
    uint32_t window;
    /* grid bookkeeping (kernel clock) */
    uint64_t n;              /* ticks processed */
    int64_t  grid_ns;        /* expected time of the next tick */
    int64_t  prev_ns;        /* stamp of the previous tick */
    /* counters */
    uint64_t windows;
    uint64_t missed;
    uint64_t threshold_events;
    uint64_t stale_pulses;
    /* wake-up latency = stamp - grid (ns) */
    int64_t  lat_min, lat_max;
    double   lat_sum, lat_sum_sq;
    /* period jitter = (stamp - prev) - period (ns) */
    int64_t  jit_min, jit_max;
    double   jit_sum, jit_sum_sq;
    /* work time inside the tick (ns) */
    int64_t  work_max;
    int64_t  reaction_max;   /* threshold crossing -> actuator write */
    int32_t  actuator;       /* last actuator output */
    uint64_t hist[SENSOR_HIST_BINS];
    uint64_t hist_total;
} sensor_stats_t;

void sensor_stats_init(sensor_stats_t *st, uint64_t period_ns, int32_t threshold, uint32_t window);

/* Result bits of sensor_stats_tick(). */
#define SENSOR_TICK_WINDOW_DONE  0x1u
#define SENSOR_TICK_THRESHOLD    0x2u

/*
 * Record one tick.
 *   stamp_ns    clock_gettime(CLOCK_MONOTONIC) taken first thing in the tick
 *   work_ns     duration of the tick's work, from ClockCycles()
 *   value       sample value; |value| >= threshold makes the actor fire
 *   reaction_ns ClockCycles() duration from the read to the actuator write
 * Returns SENSOR_TICK_* bits and fills `sample` (seq, cycles stamp, flags).
 */
uint32_t sensor_stats_tick(sensor_stats_t *st, sensor_sample_t *sample,
                           int64_t stamp_ns, uint64_t cycles, int64_t work_ns,
                           int32_t value, int64_t reaction_ns);

/* Index of the histogram bin for a latency in ns. */
uint32_t sensor_hist_bin(int64_t ns);

/* Single writer and single reader each own a slot and exchange it with middle. */
typedef struct sensor_stats_pub {
    _Atomic unsigned middle;
    unsigned writer_slot;
    unsigned reader_slot;
    sensor_stats_t slots[3];
} sensor_stats_pub_t;

void sensor_stats_pub_init(sensor_stats_pub_t *pub);
void sensor_stats_publish(sensor_stats_pub_t *pub, const sensor_stats_t *st);
void sensor_stats_snapshot(sensor_stats_pub_t *pub, sensor_stats_t *out);

/* Fill a sensor_info_t from a statistics snapshot (means, stddevs, histogram). */
void sensor_info_from_stats(sensor_info_t *info, const sensor_stats_t *st,
                            const sensor_config_t *cfg, uint64_t cycles_per_sec,
                            uint64_t clock_period_ns, int32_t rt_prio, int32_t pinned_cpu,
                            int32_t cpu_count);

#ifdef __cplusplus
}
#endif
#endif /* SENSOR_CORE_H */
