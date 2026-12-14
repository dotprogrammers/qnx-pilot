/*
 * Sensor Actor — the thin layer between the portable sampling loop and the
 * operating system.
 *
 * Two implementations exist:
 *   src/qnx/sensor_platform_qnx.c   QNX 8.0: channels, pulses, TimerCreate /
 *                                   TimerSettime, ClockCycles, slog2, SCHED_FIFO
 *   host_stub/sensor_platform_host.c  POSIX stand-in used by the host tests
 *
 * Every function returns 0 (or a non-negative value) on success and -1 with
 * errno set on failure, unless documented otherwise.
 */
#ifndef SENSOR_PLATFORM_H
#define SENSOR_PLATFORM_H

#include <stdint.h>
#include <time.h>

#include "sensor_actor.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Opaque handle: the implementation stores what it needs in `id` and `priv`. */
typedef struct sp_timer {
    int    id;
    void  *priv;
} sp_timer_t;

/* Channel / connection (ChannelCreate, ConnectAttach on QNX). */
int      sp_channel_create(void);                 /* >= 0: chid */
int      sp_channel_destroy(int chid);
int      sp_connect_self(int chid);               /* >= 0: coid to our own channel */
void     sp_connect_detach(int coid);

/*
 * Periodic timer that delivers a pulse with `code` and `value` 0 on `coid`.
 * The first expiry is at the absolute CLOCK_MONOTONIC time start_ns; the
 * following expiries are period_ns apart, re-armed by the kernel from the
 * expiry time (so the loop does not drift).
 */
int      sp_timer_start(sp_timer_t *t, int coid, int pulse_priority, int code,
                        int64_t start_ns, int64_t period_ns);
void     sp_timer_stop(sp_timer_t *t);

/* Pulses (MsgReceivePulse / MsgSendPulse / TimerTimeout on QNX). */
int      sp_receive_pulse(int chid, int *code, int *value);   /* blocks; 0 or -1 (errno) */
int      sp_receive_pulse_nonblock(int chid, int *code, int *value);  /* 0, or -1 with EAGAIN/ETIMEDOUT when empty */
int      sp_send_pulse(int coid, int priority, int code, int value);

/* Time (ClockCycles, SYSPAGE_ENTRY(qtime)->cycles_per_sec, clock_gettime). */
uint64_t sp_cycles(void);
uint64_t sp_cycles_per_sec(void);
int64_t  sp_cycles_to_ns(uint64_t cycles, uint64_t cycles_per_sec);
int64_t  sp_monotonic_ns(void);
int64_t  sp_clock_period_ns(void);                /* ClockPeriod() / clock_getres() */
void     sp_busy_wait_ns(int64_t ns);            /* nanospin_ns() on QNX */

/* Scheduling and memory (SCHED_FIFO, mlockall). */
int      sp_priority_max(void);
int      sp_set_priority(int prio);               /* calling thread; >= 0: new priority */
int      sp_lock_memory(void);
int      sp_cpu_count(void);                       /* configured processors */
int      sp_pin_to_cpu(int cpu);                  /* calling thread runs only on `cpu`; 0 or -1 */

/* Logging (slog2 on QNX). */
#define SP_LOG_INFO      1
#define SP_LOG_WARNING   2
#define SP_LOG_ERROR     3
int      sp_log_register(const char *name);
void     sp_log(int severity, uint16_t code, const char *fmt, ...)
#if defined(__GNUC__)
    __attribute__((format(printf, 3, 4)))
#endif
    ;

/* The sampling loop (src/sensor_rtic.c) uses the layer above. */
struct sensor_rt;
int      sensor_rt_main(struct sensor_rt *rt);    /* thread body: returns 0 when asked to stop */

#ifdef __cplusplus
}
#endif
#endif /* SENSOR_PLATFORM_H */
