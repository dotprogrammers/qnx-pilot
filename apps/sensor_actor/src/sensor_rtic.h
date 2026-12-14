/*
 * Sensor Actor — the real-time sampling loop ("rtic": real-time interrupt-like
 * component). The same code runs on QNX 8.0 and under the host stub.
 *
 * Thread model: one dedicated thread, SCHED_FIFO at a fixed priority, blocked
 * in MsgReceivePulse() on its own channel. A kernel timer (TimerCreate /
 * TimerSettime with an interval) delivers a pulse every period; the thread
 * reads the sensor, updates the statistics, pushes the sample into the ring
 * and, once per window, sends a pulse to the resource manager's dispatch
 * thread so that it can wake clients blocked in poll()/ionotify().
 */
#ifndef SENSOR_RTIC_H
#define SENSOR_RTIC_H

#include <stdatomic.h>

#include "sensor_core.h"
#include "sensor_platform.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct sensor_window_config {
    int32_t threshold;
    uint32_t window;
} sensor_window_config_t;

typedef struct sensor_rt {
    /* Configuration, set by the owner before pthread_create(). */
    sensor_config_t  cfg;
    int              rt_priority;        /* 0 = leave the thread priority alone */
    int              cpu;                /* >= 0: pin the sampling thread to this CPU */
    int64_t          conversion_ns;      /* simulated ADC conversion time (busy wait) */
    uint32_t         seed;

    /* Channel used by the timer; created by the owner with sp_channel_create()
     * and sp_connect_self() before the thread starts so that it can be stopped
     * with a SENSOR_PULSE_STOP pulse at any time. */
    int              chid;
    int              coid;

    /* Where to send SENSOR_PULSE_WINDOW when a window completes (may be -1). */
    int              notify_coid;
    int              notify_priority;

    /* Outputs, valid from the moment the thread is running. */
    sensor_ring_t        ring;
    sensor_stats_pub_t   stats;          /* published statistics */
    _Atomic int          actuator;       /* the "actuator output register" */
    _Atomic int          stop;           /* set to 1 to ask the thread to leave */
    _Atomic int          running;        /* 1 while the loop is servicing pulses */
    _Atomic int          reset_stats;    /* set to 1 to zero the statistics at the next tick */
    _Atomic sensor_window_config_t window_config;  /* threshold/window applied together */
    _Atomic uint64_t     loop_ns_max;    /* longest total time spent in one iteration */

    /* Private to the sampling thread. */
    sp_timer_t      timer;
    sensor_sim_t    sim;
    int             timer_armed;
} sensor_rt_t;

void sensor_rt_init(sensor_rt_t *rt, const sensor_config_t *cfg, int rt_priority);
int  sensor_rt_main(sensor_rt_t *rt);    /* thread body */

#ifdef __cplusplus
}
#endif
#endif /* SENSOR_RTIC_H */
