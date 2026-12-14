/*
 * Sensor Actor — real-time sampling loop. See sensor_rtic.h.
 *
 * Per iteration (one kernel timer pulse):
 *
 *   sp_cycles()           TSC stamp (cost: one instruction)
 *   sp_monotonic_ns()     CLOCK_MONOTONIC stamp used for wake-up latency
 *   nonblocking receive  discard queued timer pulses
 *   sensor_sim_read()     the "ADC conversion" (plus an optional busy wait)
 *   sensor_stats_tick()   latency, jitter, histogram, missed ticks, actor
 *   sensor_ring_push()    publish the sample to readers
 *   sp_send_pulse()       once per window -> dispatch thread -> poll()/ionotify()
 *
 * Nothing in the loop allocates, locks or logs.
 */
#include "sensor_rtic.h"

#include <errno.h>
#include <stdlib.h>
#include <string.h>

void sensor_rt_init(sensor_rt_t *rt, const sensor_config_t *cfg, int rt_priority)
{
    memset(rt, 0, sizeof(*rt));
    rt->cfg = *cfg;
    rt->rt_priority = rt_priority;
    rt->chid = -1;
    rt->coid = -1;
    rt->notify_coid = -1;
    rt->notify_priority = -1;    /* SIGEV_PULSE_PRIO_INHERIT on QNX */
    atomic_init(&rt->actuator, 0);
    atomic_init(&rt->stop, 0);
    atomic_init(&rt->running, 0);
    atomic_init(&rt->loop_ns_max, 0);
    atomic_init(&rt->reset_stats, 0);
    atomic_init(&rt->window_config, ((sensor_window_config_t){cfg->threshold, cfg->window}));
    sensor_stats_pub_init(&rt->stats);
}

int sensor_rt_main(sensor_rt_t *rt)
{
    sensor_stats_t local_stats;
    sensor_stats_t *st = &local_stats;
    sensor_sample_t sample;
    const uint64_t period_ns = (uint64_t)1000000000u / (rt->cfg.rate_hz ? rt->cfg.rate_hz : SENSOR_DEFAULT_RATE_HZ);
    const uint64_t cps = sp_cycles_per_sec();
    int rc = 0;

    if (rt->cpu >= 0) {
        if (sp_pin_to_cpu(rt->cpu) == 0) {
            sp_log(SP_LOG_INFO, 0, "sampling thread: pinned to CPU %d of %d", rt->cpu, sp_cpu_count());
        } else {
            sp_log(SP_LOG_WARNING, 0, "sampling thread: could not pin to CPU %d (errno %d)", rt->cpu, errno);
        }
    }
    if (rt->rt_priority > 0) {
        int got = sp_set_priority(rt->rt_priority);
        if (got < 0) {
            sp_log(SP_LOG_WARNING, 0, "sampling thread: could not set priority %d (errno %d)",
                   rt->rt_priority, errno);
        } else {
            sp_log(SP_LOG_INFO, 0, "sampling thread: running at priority %d", got);
        }
    }
    sp_lock_memory();

    sensor_sim_init(&rt->sim, rt->cfg.rate_hz, rt->seed);
    sensor_stats_init(st, period_ns, rt->cfg.threshold, rt->cfg.window);
    st->stale_pulses = 0;

    /*
     * Arm the timer. The first expiry is one full period ahead; the kernel
     * re-arms it from the expiry time, so the ideal grid is
     * start + n * period for every n and never drifts.
     */
    {
        int64_t start = sp_monotonic_ns() + (int64_t)period_ns;
        st->grid_ns = start;   /* first stamp is taken when the first expiry is serviced */
        if (sp_timer_start(&rt->timer, rt->coid, rt->rt_priority, SENSOR_PULSE_TICK,
                           start, (int64_t)period_ns) != 0) {
            sp_log(SP_LOG_ERROR, 0, "sp_timer_start failed (errno %d)", errno);
            return -1;
        }
        rt->timer_armed = 1;
    }

    atomic_store_explicit(&rt->running, 1, memory_order_release);
    while (!atomic_load_explicit(&rt->stop, memory_order_relaxed)) {
        int code = 0, value = 0;
        uint64_t cyc0, cyc_det;
        int64_t stamp_ns, work_ns;
        int32_t v;
        uint32_t flags;

        if (sp_receive_pulse(rt->chid, &code, &value) < 0) {
            if (errno == EINTR || errno == ETIMEDOUT) {
                continue;
            }
            sp_log(SP_LOG_ERROR, 0, "sp_receive_pulse failed (errno %d)", errno);
            rc = -1;
            break;
        }
        if (code == SENSOR_PULSE_STOP) {
            break;
        }
        if (code != SENSOR_PULSE_TICK) {
            continue;             /* unrelated pulse: ignore */
        }

        sensor_window_config_t config = atomic_load_explicit(&rt->window_config, memory_order_relaxed);
        if (atomic_exchange_explicit(&rt->reset_stats, 0, memory_order_relaxed)) {
            int64_t grid_ns = st->grid_ns;
            sensor_stats_init(st, period_ns, config.threshold, config.window);
            st->grid_ns = grid_ns;
        }
        st->threshold = config.threshold;
        st->window = config.window;

        cyc0 = sp_cycles();
        stamp_ns = sp_monotonic_ns();

        /* Bound polling even when the timer outpaces the guest CPU.
         * Count discarded timer pulses separately from estimated missed ticks. */
        for (int i = 0; i < 32 && sp_receive_pulse_nonblock(rt->chid, &code, NULL) == 0; ++i) {
            if (code == SENSOR_PULSE_STOP) {
                atomic_store_explicit(&rt->stop, 1, memory_order_relaxed);
                break;
            }
            if (code == SENSOR_PULSE_TICK) {
                ++st->stale_pulses;
            }
        }
        if (atomic_load_explicit(&rt->stop, memory_order_relaxed)) {
            break;
        }

        if (rt->conversion_ns > 0) {
            sp_busy_wait_ns(rt->conversion_ns);    /* ADC conversion */
        }
        v = sensor_sim_read(&rt->sim);
        cyc_det = sp_cycles();
        work_ns = sp_cycles_to_ns(cyc_det - cyc0, cps);

        flags = sensor_stats_tick(st, &sample, stamp_ns, cyc0, work_ns, v, 0);
        if (flags & SENSOR_TICK_THRESHOLD) {
            /* The actor reacts: write the actuator register and time it. */
            uint64_t cyc_act;
            atomic_store_explicit(&rt->actuator, st->actuator, memory_order_relaxed);
            cyc_act = sp_cycles();
            int64_t reaction = sp_cycles_to_ns(cyc_act - cyc_det, cps);
            if (reaction > st->reaction_max) {
                st->reaction_max = reaction;
            }
        }

        sensor_ring_push(&rt->ring, &sample);
        sensor_stats_publish(&rt->stats, st);

        if ((flags & SENSOR_TICK_WINDOW_DONE) && rt->notify_coid >= 0) {
            sp_send_pulse(rt->notify_coid, rt->notify_priority, SENSOR_PULSE_WINDOW, (int)st->windows);
        }

        {
            int64_t loop_ns = sp_cycles_to_ns(sp_cycles() - cyc0, cps);
            uint64_t prev = atomic_load_explicit(&rt->loop_ns_max, memory_order_relaxed);
            if (loop_ns > (int64_t)prev) {
                atomic_store_explicit(&rt->loop_ns_max, (uint64_t)loop_ns, memory_order_relaxed);
            }
        }
    }
    atomic_store_explicit(&rt->running, 0, memory_order_release);

    if (rt->timer_armed) {
        sp_timer_stop(&rt->timer);
        rt->timer_armed = 0;
    }
    sensor_stats_publish(&rt->stats, st);
    sp_log(SP_LOG_INFO, 0, "sampling thread: %llu samples, %llu missed, %llu windows",
           (unsigned long long)st->n, (unsigned long long)st->missed, (unsigned long long)st->windows);
    return rc;
}
