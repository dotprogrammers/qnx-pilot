/*
 * Sensor Actor — QNX 8.0 implementation of the platform layer.
 *
 * QNX-specific services used here (QNX SDP 8.0 C Library Reference,
 * https://www.qnx.com/developers/docs/8.0/com.qnx.doc.neutrino.lib_ref/):
 *   ChannelCreate(), ConnectAttach(), ChannelDestroy(), ConnectDetach()
 *   TimerCreate(), TimerSettime(), TimerDestroy(), TimerTimeout()
 *   MsgReceivePulse(), MsgSendPulse()
 *   ClockCycles(), SYSPAGE_ENTRY(qtime)->cycles_per_sec, ClockPeriod()
 *   nanospin_ns(), pthread_setschedparam() with SCHED_FIFO, mlockall()
 *   slog2_register(), slog2c()
 */
#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/netmgr.h>
#include <sys/neutrino.h>
#include <sys/slog2.h>
#include <sys/syspage.h>
#include <time.h>
#include <unistd.h>

#include "../sensor_platform.h"

/* ------------------------------------------------------------------------ */
/* Channels and connections                                                  */
/* ------------------------------------------------------------------------ */

/* QNX 8.0 ref: topic/c/channelcreate.html */
int sp_channel_create(void)
{
    return ChannelCreate(0);    /* pulses and messages; no special flags */
}

/* QNX 8.0 ref: topic/c/channeldestroy.html */
int sp_channel_destroy(int chid)
{
    return ChannelDestroy(chid);
}

/* QNX 8.0 ref: topic/c/connectattach.html (_NTO_SIDE_CHANNEL, _NTO_COF_CLOEXEC) */
int sp_connect_self(int chid)
{
    /* Side-channel connection: the coid is not a file descriptor. */
    return ConnectAttach(ND_LOCAL_NODE, 0, chid, _NTO_SIDE_CHANNEL, _NTO_COF_CLOEXEC);
}

/* QNX 8.0 ref: topic/c/connectdetach.html */
void sp_connect_detach(int coid)
{
    if (coid >= 0) {
        ConnectDetach(coid);
    }
}

/* ------------------------------------------------------------------------ */
/* Timer -> pulse                                                            */
/* ------------------------------------------------------------------------ */

/* QNX 8.0 ref: topic/s/sigevent.html (SIGEV_PULSE_INIT), topic/t/timercreate.html,
 * topic/t/timersettime.html (TIMER_ABSTIME, struct _itimer), topic/t/timerdestroy.html */
int sp_timer_start(sp_timer_t *t, int coid, int pulse_priority, int code,
                   int64_t start_ns, int64_t period_ns)
{
    struct sigevent ev;
    struct _itimer it;

    t->id = -1;
    t->priv = NULL;
    SIGEV_PULSE_INIT(&ev, coid, pulse_priority, code, 0);
    t->id = TimerCreate(CLOCK_MONOTONIC, &ev);
    if (t->id < 0) {
        return -1;
    }
    it.nsec = (uint64_t)start_ns;
    it.interval_nsec = (uint64_t)period_ns;
    if (TimerSettime(t->id, TIMER_ABSTIME, &it, NULL) < 0) {
        TimerDestroy(t->id);
        t->id = -1;
        return -1;
    }
    return 0;
}

void sp_timer_stop(sp_timer_t *t)
{
    if (t->id >= 0) {
        TimerDestroy(t->id);
        t->id = -1;
    }
}

/* ------------------------------------------------------------------------ */
/* Pulses                                                                    */
/* ------------------------------------------------------------------------ */

/* QNX 8.0 ref: topic/m/msgreceivepulse.html, topic/p/_pulse.html */
int sp_receive_pulse(int chid, int *code, int *value)
{
    struct _pulse pulse;
    int rc;

    rc = MsgReceivePulse(chid, &pulse, sizeof(pulse), NULL);
    if (rc < 0) {
        return -1;
    }
    if (code) {
        *code = pulse.code;
    }
    if (value) {
        *value = pulse.value.sival_int;
    }
    return 0;
}

/* QNX 8.0 ref: topic/t/timertimeout.html (_NTO_TIMEOUT_RECEIVE, NULL ntime = immediate) */
int sp_receive_pulse_nonblock(int chid, int *code, int *value)
{
    struct _pulse pulse;
    int rc;

    /* Immediate timeout on the next receive: polls the channel without blocking.
     * The timeout applies to the next blocking call only. */
    if (TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_RECEIVE, NULL, NULL, NULL) == -1) return -1;
    rc = MsgReceivePulse(chid, &pulse, sizeof(pulse), NULL);
    if (rc < 0) {
        return -1;                 /* ETIMEDOUT when nothing was pending */
    }
    if (code) {
        *code = pulse.code;
    }
    if (value) {
        *value = pulse.value.sival_int;
    }
    return 0;
}

/* QNX 8.0 ref: topic/m/msgsendpulse.html (priority -1 = calling thread's priority) */
int sp_send_pulse(int coid, int priority, int code, int value)
{
    return MsgSendPulse(coid, priority, code, value);
}

/* ------------------------------------------------------------------------ */
/* Time                                                                      */
/* ------------------------------------------------------------------------ */

/* QNX 8.0 ref: topic/c/clockcycles.html (RDTSC on x86_64) */
uint64_t sp_cycles(void)
{
    return ClockCycles();      /* RDTSC on x86_64 */
}

/* QNX 8.0 ref: topic/s/syspage_entry.html, cycles_per_sec per the ClockCycles page */
uint64_t sp_cycles_per_sec(void)
{
    return (uint64_t)SYSPAGE_ENTRY(qtime)->cycles_per_sec;
}

int64_t sp_cycles_to_ns(uint64_t cycles, uint64_t cycles_per_sec)
{
    /* Split to avoid overflow: cycles < 2^64, cycles_per_sec < 9.2e9. */
    uint64_t q = cycles / cycles_per_sec;
    uint64_t r = cycles % cycles_per_sec;
    return (int64_t)(q * 1000000000ull + r * 1000000000ull / cycles_per_sec);
}

/* QNX 8.0 ref: topic/c/clocktime.html (clock_gettime is built on ClockTime) */
int64_t sp_monotonic_ns(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);     /* ClockTime(CLOCK_MONOTONIC) */
    return (int64_t)ts.tv_sec * 1000000000ll + ts.tv_nsec;
}

/* QNX 8.0 ref: topic/c/clockperiod.html — read-only since 8.0 (new == NULL, else ENOTSUP) */
int64_t sp_clock_period_ns(void)
{
    struct _clockperiod cp;
    struct timespec res;

    memset(&cp, 0, sizeof(cp));
    /* In QNX 8.0 the clock period is read-only: ClockPeriod() rejects a non-NULL
     * "new" argument with ENOTSUP because the microkernel is tickless. */
    if (ClockPeriod(CLOCK_MONOTONIC, NULL, &cp, 0) == 0 && cp.nsec) {
        return (int64_t)cp.nsec;
    }
    if (clock_getres(CLOCK_MONOTONIC, &res) == 0) {
        return (int64_t)res.tv_sec * 1000000000ll + res.tv_nsec;
    }
    return 1000000ll;
}

/* QNX 8.0 ref: topic/n/nanospin_ns.html */
void sp_busy_wait_ns(int64_t ns)
{
    nanospin_ns((unsigned long)ns);
}

/* ------------------------------------------------------------------------ */
/* Scheduling and memory                                                     */
/* ------------------------------------------------------------------------ */

/* QNX 8.0 ref: topic/s/sched_get_priority_max.html (SCHED_FIFO: 1..255 on x86_64) */
int sp_priority_max(void)
{
    return sched_get_priority_max(SCHED_FIFO);
}

/* QNX 8.0 ref: topic/p/pthread_setschedparam.html, topic/s/sched_param.html */
int sp_set_priority(int prio)
{
    struct sched_param sp;
    struct sched_param got;
    int policy;

    memset(&sp, 0, sizeof(sp));
    sp.sched_priority = prio;
    int error = pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp);
    if (error != 0) {
        errno = error;
        return -1;
    }
    memset(&got, 0, sizeof(got));
    if (pthread_getschedparam(pthread_self(), &policy, &got) != 0) {
        return prio;
    }
    return got.sched_priority;
}

/* QNX 8.0 ref: topic/m/mlockall.html */
int sp_lock_memory(void)
{
    /* Prevent page faults in the loop: lock everything now and in the future. */
    return mlockall(MCL_CURRENT | MCL_FUTURE);
}

int sp_cpu_count(void)
{
    long n = sysconf(_SC_NPROCESSORS_CONF);   /* from the system page on QNX */
    return n > 0 ? (int)n : 1;
}

int sp_pin_to_cpu(int cpu)
{
    /* QNX 8.0 ref: topic/t/threadctl.html — _NTO_TCTL_RUNMASK sets the
     * calling thread's runmask; each bit is a processor it may run on.
     * Fails with EINVAL if the mask does not match a cluster defined by the
     * startup program, so callers treat a failure as non-fatal. */
    uint64_t runmask = (uint64_t)1 << cpu;
    return ThreadCtl(_NTO_TCTL_RUNMASK, (void *)(uintptr_t)runmask);
}

/* ------------------------------------------------------------------------ */
/* slog2 logging                                                             */
/* ------------------------------------------------------------------------ */

static slog2_buffer_t s_hbuf;
static int s_registered;

/* QNX 8.0 ref: topic/s/slog2_register.html (slog2_buffer_set_config_t) */
int sp_log_register(const char *name)
{
    slog2_buffer_set_config_t cfg;
    slog2_buffer_t hbuf;

    memset(&cfg, 0, sizeof(cfg));
    memset(&hbuf, 0, sizeof(hbuf));
    cfg.num_buffers = 1;
    cfg.buffer_set_name = name;
    cfg.verbosity_level = SLOG2_DEBUG1;
    cfg.buffer_config[0].buffer_name = "sensor";
    cfg.buffer_config[0].num_pages = 4;
    if (slog2_register(&cfg, &hbuf, 0) < 0) {
        return -1;
    }
    s_hbuf = hbuf;
    s_registered = 1;
    return 0;
}

/* QNX 8.0 ref: topic/s/slog2c.html — 8.0 takes the text as a fourth argument */
void sp_log(int severity, uint16_t code, const char *fmt, ...)
{
    char buf[192];
    va_list ap;
    uint8_t sev;

    va_start(ap, fmt);
    vsnprintf(buf, sizeof(buf), fmt, ap);
    va_end(ap);

    sev = (severity == SP_LOG_ERROR) ? SLOG2_ERROR
          : (severity == SP_LOG_WARNING) ? SLOG2_WARNING : SLOG2_INFO;
    if (s_registered) {
        slog2c(s_hbuf, code, sev, buf);
    }
    fprintf(stderr, "%s: %s\n",
            severity == SP_LOG_ERROR ? "sensor-actor ERROR" :
            severity == SP_LOG_WARNING ? "sensor-actor WARNING" : "sensor-actor", buf);
}
