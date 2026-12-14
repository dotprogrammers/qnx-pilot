/*
 * Sensor Actor — core logic (see sensor_core.h). Pure C11, no QNX calls.
 */
#include "sensor_core.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

/* Upper (exclusive) edges of the wake-up latency histogram bins, in ns. */
const uint32_t sensor_hist_edges_ns[SENSOR_HIST_BINS] = {
    1000u, 2000u, 5000u, 10000u, 20000u, 50000u, 100000u, 200000u,
    500000u, 1000000u, 2000000u, 5000000u, 10000000u, 0xFFFFFFFFu
};

/* ------------------------------------------------------------------------ */
/* Simulated sensor                                                          */
/* ------------------------------------------------------------------------ */

/* 64-point sine table, Q14 (8192 = 0.5, 16384 = 1.0). */
static const int16_t sine_q13[64] = {
       0,  3212,  6270,  9102, 11585, 13623, 15137, 16069,
   16384, 16069, 15137, 13623, 11585,  9102,  6270,  3212,
       0, -3212, -6270, -9102,-11585,-13623,-15137,-16069,
  -16384,-16069,-15137,-13623,-11585, -9102, -6270, -3212,
       0,  3212,  6270,  9102, 11585, 13623, 15137, 16069,
   16384, 16069, 15137, 13623, 11585,  9102,  6270,  3212,
       0, -3212, -6270, -9102,-11585,-13623,-15137,-16069,
  -16384,-16069,-15137,-13623,-11585, -9102, -6270, -3212
};

static inline uint32_t xorshift32(uint32_t *s)
{
    uint32_t x = *s;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    *s = x;
    return x;
}

void sensor_sim_init(sensor_sim_t *sim, uint32_t rate_hz, uint32_t seed)
{
    memset(sim, 0, sizeof(*sim));
    sim->lcg = seed ? seed : 0x9E3779B9u;
    sim->amp = 800;
    sim->freq_mHz = 50000;   /* 50 Hz */
    sim->rate_hz = rate_hz ? rate_hz : SENSOR_DEFAULT_RATE_HZ;
}

int32_t sensor_sim_read(sensor_sim_t *sim)
{
    /* phase advance per sample in Q16 table units: 64 * 65536 * f / rate */
    const uint64_t inc = ((uint64_t)64 << 16) * sim->freq_mHz / ((uint64_t)sim->rate_hz * 1000u);
    uint32_t phase;
    int32_t v;
    uint32_t spike_period = sim->rate_hz * 17u / 10u;   /* every 1.7 s ... */

    phase = (uint32_t)(sim->n * inc);
    v = (int32_t)sine_q13[(phase >> 16) & 63u] * (int32_t)sim->amp >> 14;
    v += (int32_t)(xorshift32(&sim->lcg) % 81u) - 40;      /* +-40 counts noise */
    if (spike_period && (sim->n % spike_period) < 3u) {     /* ... a 3-sample spike */
        v += (v >= 0) ? 1000 : -1000;
    }
    sim->n++;
    return v;
}

/* ------------------------------------------------------------------------ */
/* Ring                                                                       */
/* ------------------------------------------------------------------------ */

struct sensor_ring_slot {
    _Atomic uint64_t seq;
    _Atomic uint64_t cycles;
    _Atomic int32_t value;
    _Atomic uint32_t flags;
};

int sensor_ring_init(sensor_ring_t *r, uint32_t order)
{
    if (order < 4 || order > 20) {
        return -1;
    }
    r->order = order;
    r->mask = (1u << order) - 1u;
    atomic_init(&r->head, 0);
    r->slots = calloc((size_t)1 << order, sizeof(*r->slots));
    if (!r->slots) {
        return -1;
    }
    for (uint32_t i = 0; i <= r->mask; ++i) {
        atomic_init(&r->slots[i].seq, 0);
        atomic_init(&r->slots[i].cycles, 0);
        atomic_init(&r->slots[i].value, 0);
        atomic_init(&r->slots[i].flags, 0);
    }
    return 0;
}

void sensor_ring_destroy(sensor_ring_t *r)
{
    free(r->slots);
    r->slots = NULL;
}

uint64_t sensor_ring_push(sensor_ring_t *r, const sensor_sample_t *s)
{
    uint64_t head = atomic_load_explicit(&r->head, memory_order_relaxed);
    uint64_t seq = head + 1u;                 /* sequence numbers are 1-based */
    uint32_t idx = (uint32_t)seq & r->mask;   /* slot for seq s is (s & mask) */
    sensor_ring_slot_t *slot = &r->slots[idx];
    /* Invalidate a reused slot before updating the payload. The reader
     * observes these operations in order and checks the sequence twice. */
    atomic_store(&slot->seq, 0);
    atomic_store(&slot->cycles, s->cycles);
    atomic_store(&slot->value, s->value);
    atomic_store(&slot->flags, s->flags);
    atomic_store(&slot->seq, seq);
    atomic_store_explicit(&r->head, seq, memory_order_release);
    return seq;
}

uint32_t sensor_ring_read(sensor_ring_t *r, uint64_t *cursor, sensor_sample_t *out,
                          uint32_t max, uint64_t *lost)
{
    const uint64_t head = sensor_ring_head(r);          /* last sequence number pushed */
    const uint64_t size = (uint64_t)1 << r->order;
    const uint64_t oldest = (head >= size) ? head - size + 1u : 1u;
    uint64_t cur = *cursor;
    uint32_t copied = 0;

    if (max == 0 || r->slots == NULL) {
        return 0;
    }

    if (cur > head + 1u) {
        cur = head + 1u;                    /* ring restarted: nothing new to read */
    }
    if (cur < oldest) {
        if (lost) {                         /* reader lagged behind the producer */
            *lost += oldest - cur;
        }
        cur = oldest;
    }
    while (cur <= head && copied < max) {
        sensor_ring_slot_t *slot = &r->slots[(uint32_t)cur & r->mask];
        if (atomic_load(&slot->seq) != cur) {
            break;
        }
        sensor_sample_t sample = {
            .seq = cur,
            .cycles = atomic_load(&slot->cycles),
            .value = atomic_load(&slot->value),
            .flags = atomic_load(&slot->flags)
        };
        if (atomic_load(&slot->seq) != cur) {
            break;
        }
        out[copied++] = sample;
        ++cur;
    }
    *cursor = cur;
    return copied;
}

/* ------------------------------------------------------------------------ */
/* Statistics                                                                 */
/* ------------------------------------------------------------------------ */

void sensor_stats_init(sensor_stats_t *st, uint64_t period_ns, int32_t threshold, uint32_t window)
{
    memset(st, 0, sizeof(*st));
    st->period_ns = period_ns ? period_ns : 1000000u;
    st->threshold = threshold;
    st->window = window ? window : SENSOR_DEFAULT_WINDOW;
    st->lat_min = INT64_MAX;
    st->lat_max = INT64_MIN;
    st->jit_min = INT64_MAX;
    st->jit_max = INT64_MIN;
}

uint32_t sensor_hist_bin(int64_t ns)
{
    if (ns <= 0) {
        return 0;
    }
    for (uint32_t i = 0; i < SENSOR_HIST_BINS; i++) {
        if ((uint64_t)ns < sensor_hist_edges_ns[i]) {
            return i;
        }
    }
    return SENSOR_HIST_BINS - 1u;
}

uint32_t sensor_stats_tick(sensor_stats_t *st, sensor_sample_t *sample,
                           int64_t stamp_ns, uint64_t cycles, int64_t work_ns,
                           int32_t value, int64_t reaction_ns)
{
    uint32_t flags = 0;
    uint64_t missed_now = 0;
    int64_t lat;

    if (st->n > 0) {
        int64_t delta = stamp_ns - st->prev_ns;
        int64_t jit = delta - (int64_t)st->period_ns;
        if (delta >= (int64_t)(st->period_ns + st->period_ns / 2u)) {
            missed_now = (uint64_t)(delta / (int64_t)st->period_ns) - 1u;
            st->missed += missed_now;
        }
        if (jit < st->jit_min) st->jit_min = jit;
        if (jit > st->jit_max) st->jit_max = jit;
        st->jit_sum += (double)jit;
        st->jit_sum_sq += (double)jit * (double)jit;
    }
    st->prev_ns = stamp_ns;

    lat = stamp_ns - st->grid_ns;
    if (lat < st->lat_min) st->lat_min = lat;
    if (lat > st->lat_max) st->lat_max = lat;
    st->lat_sum += (double)lat;
    st->lat_sum_sq += (double)lat * (double)lat;
    st->hist[sensor_hist_bin(lat)]++;
    st->hist_total++;
    st->grid_ns += (int64_t)st->period_ns * (int64_t)(missed_now + 1u);

    if (work_ns > st->work_max) st->work_max = work_ns;

    if (st->threshold > 0 && (value >= st->threshold || value <= -st->threshold)) {
        flags |= SENSOR_TICK_THRESHOLD;
        st->threshold_events++;
        st->actuator = (value > 0) ? 1000 : -1000;
        if (reaction_ns > st->reaction_max) st->reaction_max = reaction_ns;
    } else if (st->actuator != 0) {
        st->actuator /= 2;            /* decay back to idle */
        if (st->actuator == 1 || st->actuator == -1) st->actuator = 0;
    }

    st->n++;
    if (st->window && (st->n % st->window) == 0u) {
        flags |= SENSOR_TICK_WINDOW_DONE;
        st->windows++;
    }

    sample->seq = st->n;
    sample->cycles = cycles;
    sample->value = value;
    sample->flags = ((flags & SENSOR_TICK_THRESHOLD) ? SENSOR_SAMPLE_THRESHOLD : 0u)
                  | ((flags & SENSOR_TICK_WINDOW_DONE) ? SENSOR_SAMPLE_WINDOW_END : 0u);
    return flags;
}

/* The middle slot holds a publication until the reader takes ownership.
 * An exchange releases the caller's slot and acquires the other slot. The
 * writer and reader therefore never access the same stats object at once. */
#define STATS_SLOT_DIRTY 4u

void sensor_stats_pub_init(sensor_stats_pub_t *pub)
{
    memset(pub->slots, 0, sizeof(pub->slots));
    pub->writer_slot = 0;
    pub->reader_slot = 1;
    atomic_init(&pub->middle, 2u);
}

void sensor_stats_publish(sensor_stats_pub_t *pub, const sensor_stats_t *st)
{
    pub->slots[pub->writer_slot] = *st;
    pub->writer_slot = atomic_exchange_explicit(&pub->middle,
        pub->writer_slot | STATS_SLOT_DIRTY, memory_order_acq_rel) & ~STATS_SLOT_DIRTY;
}

void sensor_stats_snapshot(sensor_stats_pub_t *pub, sensor_stats_t *out)
{
    if (atomic_load_explicit(&pub->middle, memory_order_acquire) & STATS_SLOT_DIRTY) {
        pub->reader_slot = atomic_exchange_explicit(&pub->middle,
            pub->reader_slot, memory_order_acq_rel) & ~STATS_SLOT_DIRTY;
    }
    *out = pub->slots[pub->reader_slot];
}

static double stddev(double sum, double sum_sq, uint64_t n)
{
    double mean, var;
    if (n == 0) {
        return 0.0;
    }
    mean = sum / (double)n;
    var = sum_sq / (double)n - mean * mean;
    return var > 0.0 ? sqrt(var) : 0.0;
}

void sensor_info_from_stats(sensor_info_t *info, const sensor_stats_t *st,
                            const sensor_config_t *cfg, uint64_t cycles_per_sec,
                            uint64_t clock_period_ns, int32_t rt_prio, int32_t pinned_cpu,
                            int32_t cpu_count)
{
    memset(info, 0, sizeof(*info));
    info->magic = SENSOR_INFO_MAGIC;
    info->ring_order = SENSOR_RING_ORDER;
    info->config = *cfg;
    info->cycles_per_sec = cycles_per_sec;
    info->clock_period_ns = clock_period_ns;
    info->samples_produced = st->n;
    info->windows = st->windows;
    info->missed_ticks = st->missed;
    info->threshold_events = st->threshold_events;
    info->stale_pulses = st->stale_pulses;
    info->lat_min_ns = st->n ? st->lat_min : 0;
    info->lat_max_ns = st->n ? st->lat_max : 0;
    info->lat_mean_ns = st->n ? st->lat_sum / (double)st->n : 0.0;
    info->lat_stddev_ns = stddev(st->lat_sum, st->lat_sum_sq, st->n);
    info->jit_min_ns = st->n > 1 ? st->jit_min : 0;
    info->jit_max_ns = st->n > 1 ? st->jit_max : 0;
    info->jit_mean_ns = st->n > 1 ? st->jit_sum / (double)(st->n - 1u) : 0.0;
    info->jit_stddev_ns = st->n > 1 ? stddev(st->jit_sum, st->jit_sum_sq, st->n - 1u) : 0.0;
    info->work_max_ns = st->work_max;
    info->actuator_reaction_max_ns = st->reaction_max;
    info->actuator_state = st->actuator;
    info->rt_priority = rt_prio;
    info->pinned_cpu = pinned_cpu;
    info->cpu_count = cpu_count;
    memcpy(info->hist, st->hist, sizeof(info->hist));
}
