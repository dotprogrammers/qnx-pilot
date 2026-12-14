/*
 * Sensor Actor — POSIX stand-in for the QNX platform layer (host tests only).
 *
 * Channel   -> pipe(); a pulse is an 8-byte record {code, value}
 * Timer     -> a pthread that sleeps with clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME)
 *              and writes one pulse per period
 * ClockCycles -> clock_gettime(CLOCK_MONOTONIC) in ns, cycles_per_sec = 1e9
 * Priority  -> not changed (the host is not a real-time kernel)
 * slog2     -> stderr
 */
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "../src/sensor_platform.h"

typedef struct host_pulse {
    int32_t code;
    int32_t value;
} host_pulse_t;

typedef struct host_chan {
    int rfd;
    int wfd;
} host_chan_t;

static host_chan_t chans[8];
static int nchans;
static pthread_mutex_t chans_lock = PTHREAD_MUTEX_INITIALIZER;

typedef struct host_timer {
    pthread_t thread;
    int wfd;
    int64_t start_ns;
    int64_t period_ns;
    int code;
    volatile int stop;
} host_timer_t;

int sp_channel_create(void)
{
    int fds[2];
    int idx = -1;
    if (pipe(fds) != 0) {
        return -1;
    }
    fcntl(fds[0], F_SETFL, fcntl(fds[0], F_GETFL) | O_CLOEXEC);
    fcntl(fds[1], F_SETFL, fcntl(fds[1], F_GETFL) | O_CLOEXEC);
    pthread_mutex_lock(&chans_lock);
    if (nchans < (int)(sizeof(chans) / sizeof(chans[0]))) {
        idx = nchans++;
        chans[idx].rfd = fds[0];
        chans[idx].wfd = fds[1];
    }
    pthread_mutex_unlock(&chans_lock);
    if (idx < 0) {
        close(fds[0]);
        close(fds[1]);
        errno = ENOMEM;
    }
    return idx;
}

int sp_channel_destroy(int chid)
{
    if (chid < 0 || chid >= nchans) {
        errno = EBADF;
        return -1;
    }
    close(chans[chid].rfd);
    close(chans[chid].wfd);
    return 0;
}

int sp_connect_self(int chid)
{
    if (chid < 0 || chid >= nchans) {
        errno = EBADF;
        return -1;
    }
    return dup(chans[chid].wfd);
}

void sp_connect_detach(int coid)
{
    if (coid >= 0) {
        close(coid);
    }
}

static void *timer_thread(void *arg)
{
    host_timer_t *t = arg;
    struct timespec ts;
    host_pulse_t p;
    int64_t next = t->start_ns;

    while (!t->stop) {
        /* absolute wait: sleep until the CLOCK_MONOTONIC deadline `next` */
        int64_t remaining;
        while ((remaining = next - sp_monotonic_ns()) > 0 && !t->stop) {
            ts.tv_sec = (time_t)(remaining / 1000000000ll);
            ts.tv_nsec = (long)(remaining % 1000000000ll);
            nanosleep(&ts, NULL);
        }
        if (t->stop) {
            break;
        }
        p.code = t->code;
        p.value = 0;
        if (write(t->wfd, &p, sizeof(p)) != (ssize_t)sizeof(p)) {
            break;
        }
        next += t->period_ns;
    }
    return NULL;
}

int sp_timer_start(sp_timer_t *t, int coid, int pulse_priority, int code,
                   int64_t start_ns, int64_t period_ns)
{
    host_timer_t *ht = calloc(1, sizeof(*ht));
    (void)pulse_priority;
    if (!ht) {
        errno = ENOMEM;
        return -1;
    }
    ht->wfd = coid;
    ht->start_ns = start_ns;
    ht->period_ns = period_ns;
    ht->code = code;
    if (pthread_create(&ht->thread, NULL, timer_thread, ht) != 0) {
        free(ht);
        errno = EAGAIN;
        return -1;
    }
    t->id = 1;
    t->priv = ht;
    return 0;
}

void sp_timer_stop(sp_timer_t *t)
{
    host_timer_t *ht = t->priv;
    if (!ht) {
        return;
    }
    ht->stop = 1;
    pthread_join(ht->thread, NULL);
    free(ht);
    t->priv = NULL;
    t->id = -1;
}

int sp_receive_pulse(int chid, int *code, int *value)
{
    host_pulse_t p;
    ssize_t n;
    if (chid < 0 || chid >= nchans) {
        errno = EBADF;
        return -1;
    }
    do {
        n = read(chans[chid].rfd, &p, sizeof(p));
    } while (n < 0 && errno == EINTR);
    if (n != (ssize_t)sizeof(p)) {
        return -1;
    }
    if (code) *code = p.code;
    if (value) *value = p.value;
    return 0;
}

int sp_receive_pulse_nonblock(int chid, int *code, int *value)
{
    host_pulse_t p;
    ssize_t n;
    int flags;
    if (chid < 0 || chid >= nchans) {
        errno = EBADF;
        return -1;
    }
    flags = fcntl(chans[chid].rfd, F_GETFL);
    fcntl(chans[chid].rfd, F_SETFL, flags | O_NONBLOCK);
    n = read(chans[chid].rfd, &p, sizeof(p));
    fcntl(chans[chid].rfd, F_SETFL, flags);
    if (n != (ssize_t)sizeof(p)) {
        errno = EAGAIN;
        return -1;
    }
    if (code) *code = p.code;
    if (value) *value = p.value;
    return 0;
}

int sp_send_pulse(int coid, int priority, int code, int value)
{
    host_pulse_t p = { code, value };
    (void)priority;
    if (write(coid, &p, sizeof(p)) != (ssize_t)sizeof(p)) {
        return -1;
    }
    return 0;
}

uint64_t sp_cycles(void)
{
    return (uint64_t)sp_monotonic_ns();
}

uint64_t sp_cycles_per_sec(void)
{
    return 1000000000ull;
}

int64_t sp_cycles_to_ns(uint64_t cycles, uint64_t cycles_per_sec)
{
    uint64_t seconds = cycles / cycles_per_sec;
    uint64_t remainder = cycles % cycles_per_sec;
    return (int64_t)(seconds * 1000000000ull + remainder * 1000000000ull / cycles_per_sec);
}

int64_t sp_monotonic_ns(void)
{
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000000000ll + ts.tv_nsec;
}

int64_t sp_clock_period_ns(void)
{
    struct timespec res;
    if (clock_getres(CLOCK_MONOTONIC, &res) == 0) {
        return (int64_t)res.tv_sec * 1000000000ll + res.tv_nsec;
    }
    return 1000ll;
}

void sp_busy_wait_ns(int64_t ns)
{
    int64_t end = sp_monotonic_ns() + ns;
    while (sp_monotonic_ns() < end) {
        /* spin */
    }
}

int sp_priority_max(void)
{
    return 0;
}

int sp_set_priority(int prio)
{
    return prio;
}

int sp_lock_memory(void)
{
    return 0;
}

int sp_cpu_count(void)
{
    long n = sysconf(_SC_NPROCESSORS_CONF);
    return n > 0 ? (int)n : 1;
}

int sp_pin_to_cpu(int cpu)
{
    (void)cpu;
    return 0;   /* no pinning on a non-real-time host */
}

int sp_log_register(const char *name)
{
    (void)name;
    return 0;
}

void sp_log(int severity, uint16_t code, const char *fmt, ...)
{
    va_list ap;
    (void)code;
    fprintf(stderr, "sensor-actor(host) %c: ", severity == SP_LOG_ERROR ? 'E' : severity == SP_LOG_WARNING ? 'W' : 'I');
    va_start(ap, fmt);
    vfprintf(stderr, fmt, ap);
    va_end(ap);
    fputc('\n', stderr);
}
