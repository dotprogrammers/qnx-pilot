/*
 * Sensor Actor — QNX 8.0 resource manager: attaches /dev/sensor0, runs the
 * 1 kHz sampling thread and serves clients over native message passing.
 *
 * QNX-specific services used here (QNX SDP 8.0 C Library Reference):
 *   dispatch_create(), dispatch_context_alloc(), dispatch_block(),
 *   dispatch_handler(), message_attach(), message_connect()
 *   resmgr_attach(), resmgr_detach(), resmgr_attr_t
 *   iofunc_attr_init(), iofunc_func_init(), iofunc_open(), iofunc_read_verify(),
 *   iofunc_notify(), iofunc_notify_trigger(), iofunc_notify_remove(),
 *   iofunc_close_ocb_default(), iofunc_mount_t / iofunc_funcs_t (OCB callouts)
 *   _IO_MSG user-defined messages (io_msg_t), _IO_SET_READ_NBYTES(), SETIOV()
 *
 * Threads:
 *   main (dispatch)  blocking in dispatch_block(); runs the connect/io handlers,
 *                    answers _IO_MSG, triggers ionotify()/poll() clients.
 *   sampling         SCHED_FIFO, driven by timer pulses (see sensor_rtic.c).
 *
 * Build on QNX:   qcc -V gcc_ntox86_64 -std=gnu11 -Wall -Wextra -O2 ...
 * (see the Makefile). The host stub only exists so that this file compiles
 * on a development machine; the real build happens with the QNX SDP.
 */
#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "sensor_actor.h"
#include "sensor_core.h"
#include "sensor_rtic.h"
#include "sensor_platform.h"

/* Extend the POSIX-layer structures: the library types RESMGR_OCB_T and
 * RESMGR_HANDLE_T then point at our structures (which must start with the
 * standard iofunc_ocb_t / iofunc_attr_t). */
struct sensor_ocb;
struct sensor_app;
#define IOFUNC_OCB_T  struct sensor_ocb
#define IOFUNC_ATTR_T struct sensor_app
#include <sys/iofunc.h>
#include <sys/dispatch.h>
#include <sys/resmgr.h>
#include <sys/iomsg.h>
#include <sys/neutrino.h>

#define SENSOR_STAGING_SAMPLES 256u    /* max samples returned by one read() */

typedef struct sensor_ocb {
    iofunc_ocb_t     ocb;               /* must be first */
    uint64_t         cursor;            /* next sample sequence number to read */
    uint64_t         lost;              /* samples skipped because the client lagged */
    uint32_t         reserved;
    sensor_sample_t *staging;           /* copy-out buffer used for the reply */
} sensor_ocb_t;

typedef struct sensor_app {
    iofunc_attr_t    attr;              /* must be first */
    iofunc_notify_t  notify[3];         /* input / output / out-of-band lists */
    sensor_rt_t      rt;
    sensor_config_t  cfg;
    int              conversion_us;
    pthread_t        rt_thread;
    int              rt_started;
    int              window_pulses;     /* window pulses handled so far */
    sensor_info_t    reply_info;        /* single dispatch thread: safe to reuse */
    volatile sig_atomic_t quit;
} sensor_app_t;

/* Client request carried after the io_msg_t header. */
typedef struct sensor_msg {
    io_msg_t         hdr;
    union {
        sensor_config_t  cfg;
        sensor_actuate_t act;
    } u;
} sensor_msg_t;

static sensor_app_t app;
static resmgr_connect_funcs_t connect_funcs;
static resmgr_io_funcs_t io_funcs;
static iofunc_funcs_t mount_funcs;
static iofunc_mount_t mount_pt;

/* ------------------------------------------------------------------------ */
/* OCB management (iofunc_funcs_t callouts in the mount structure)          */
/* ------------------------------------------------------------------------ */

/* QNX 8.0 ref: "Extending the OCB" — iofunc_funcs_t callouts in iofunc_mount_t;
 * topic/i/iofunc_ocb_calloc.html, topic/i/iofunc_mount_t.html */
static IOFUNC_OCB_T *sensor_ocb_calloc(resmgr_context_t *ctp, IOFUNC_ATTR_T *attr)
{
    sensor_app_t *a = (sensor_app_t *)attr;
    sensor_ocb_t *ocb = calloc(1, sizeof(*ocb));
    (void)ctp;
    if (ocb == NULL) {
        return NULL;
    }
    ocb->staging = calloc(SENSOR_STAGING_SAMPLES, sizeof(sensor_sample_t));
    if (ocb->staging == NULL) {
        free(ocb);
        return NULL;
    }
    ocb->cursor = sensor_ring_head(&a->rt.ring) + 1u;   /* a new reader starts from now */
    return ocb;
}

static void sensor_ocb_free(IOFUNC_OCB_T *ocb)
{
    if (ocb) {
        free(ocb->staging);
        free(ocb);
    }
}

/* ------------------------------------------------------------------------ */
/* I/O handlers                                                              */
/* ------------------------------------------------------------------------ */

static void sensor_fill_info(sensor_app_t *a, sensor_info_t *info)
{
    sensor_stats_t st;
    sensor_stats_snapshot(&a->rt.stats, &st);
    sensor_info_from_stats(info, &st, &a->cfg, sp_cycles_per_sec(), sp_clock_period_ns(),
                           a->cfg.rt_priority, a->rt.cpu, sp_cpu_count());
}

/* QNX 8.0 ref: Writing a Resource Manager, "read I/O function handler"; iofunc_read_verify
 * topic/i/iofunc_read_verify.html (8.0: 4 arguments); _IO_SET_READ_NBYTES and
 * SETIOV per topic/r/resmgr_context_t.html and topic/s/setiov.html */
static int sensor_read(resmgr_context_t *ctp, io_read_t *msg, RESMGR_OCB_T *ocb)
{
    sensor_app_t *a = (sensor_app_t *)ocb->ocb.attr;
    int status, nonblock;
    uint32_t n;

    if ((status = iofunc_read_verify(ctp, msg, &ocb->ocb, &nonblock)) != EOK) {
        return status;
    }
    if (msg->i.xtype != 0) {
        return ENOSYS;             /* no pread()/readdir() support */
    }
    if (msg->i.nbytes == 0) {
        _IO_SET_READ_NBYTES(ctp, 0);
        return _RESMGR_NPARTS(0);
    }
    if (msg->i.nbytes < sizeof(sensor_sample_t)) {
        return EINVAL;
    }
    size_t limit = msg->i.nbytes / sizeof(sensor_sample_t);
    if (limit > SENSOR_STAGING_SAMPLES) limit = SENSOR_STAGING_SAMPLES;
    n = sensor_ring_read(&a->rt.ring, &ocb->cursor, ocb->staging, (uint32_t)limit, &ocb->lost);
    if (n == 0) {
        /* Streaming device: never block a reader. Clients wait with poll(),
         * select() or ionotify() and get a pulse when a window completes. */
        return EAGAIN;
    }
    _IO_SET_READ_NBYTES(ctp, n * sizeof(sensor_sample_t));
    SETIOV(ctp->iov, ocb->staging, n * sizeof(sensor_sample_t));
    return _RESMGR_NPARTS(1);
}

/* QNX 8.0 ref: topic/i/iofunc_notify.html — serves poll(), select() and ionotify() */
static int sensor_notify(resmgr_context_t *ctp, io_notify_t *msg, RESMGR_OCB_T *ocb)
{
    sensor_app_t *a = (sensor_app_t *)ocb->ocb.attr;
    int trig = (sensor_ring_available(&a->rt.ring, ocb->cursor) > 0) ? _NOTIFY_COND_INPUT : 0;

    /* Arms the client's (registered) event, or reports the condition now. */
    return iofunc_notify(ctp, msg, a->notify, trig, NULL, NULL);
}

/* QNX 8.0 ref: topic/i/iofunc_notify_remove.html, topic/i/iofunc_close_ocb_default.html */
static int sensor_close_ocb(resmgr_context_t *ctp, void *reserved, RESMGR_OCB_T *ocb)
{
    sensor_app_t *a = (sensor_app_t *)ocb->ocb.attr;

    iofunc_notify_remove(ctp, a->notify);
    return iofunc_close_ocb_default(ctp, reserved, &ocb->ocb);   /* calls ocb_free */
}

static int sensor_rt_start(sensor_app_t *a);
static void sensor_rt_stop(sensor_app_t *a);

/* Apply a configuration request. Rate changes restart the sampling thread. */
static int sensor_apply_config(sensor_app_t *a, const sensor_config_t *cfg)
{
    int restart = 0;

    if (cfg->rate_hz < 100u || cfg->rate_hz > 10000u ||
        cfg->window < 1u || cfg->window > 100000u) {
        return EINVAL;
    }
    if (cfg->rt_priority < 0 || cfg->rt_priority > sp_priority_max()) {
        return EINVAL;
    }
    if (cfg->rate_hz != a->cfg.rate_hz) {
        restart = 1;               /* the timer period is fixed while the loop runs */
    }
    if (a->cfg.rt_priority <= 0) {
        a->cfg.rt_priority = cfg->rt_priority;
    }
    a->cfg.threshold = cfg->threshold;
    a->cfg.window = cfg->window;
    atomic_store_explicit(&a->rt.window_config,
        ((sensor_window_config_t){cfg->threshold, cfg->window}), memory_order_relaxed);

    if (restart) {
        sensor_rt_stop(a);
        a->cfg.rate_hz = cfg->rate_hz;
        if (sensor_rt_start(a) != 0) {
            return EIO;
        }
        sp_log(SP_LOG_INFO, 0, "sampling thread restarted at %u Hz", cfg->rate_hz);
    }

    if (cfg->rt_priority > 0 && a->rt_started && cfg->rt_priority != a->cfg.rt_priority) {
        struct sched_param sp;
        memset(&sp, 0, sizeof(sp));
        sp.sched_priority = cfg->rt_priority;
        if (pthread_setschedparam(a->rt_thread, SCHED_FIFO, &sp) == 0) {
            a->cfg.rt_priority = cfg->rt_priority;
            sp_log(SP_LOG_INFO, 0, "sampling thread priority -> %d", cfg->rt_priority);
        } else {
            sp_log(SP_LOG_WARNING, 0, "could not change sampling priority (errno %d)", errno);
        }
    }
    return EOK;
}

/* QNX 8.0 ref: Writing a Resource Manager, "User-defined message I/O function handler"
 * (com.qnx.doc.neutrino.getting_started/topic/s1_resmgr_io_msg.html): io_msg_t has
 * type, combine_len, mgrid and subtype; data follows the header in the message. */
static int sensor_msg(resmgr_context_t *ctp, io_msg_t *msg, RESMGR_OCB_T *ocb)
{
    sensor_app_t *a = (sensor_app_t *)ocb->ocb.attr;
    sensor_msg_t *m = (sensor_msg_t *)msg;
    int rc = EOK;

    if (msg->i.mgrid != SENSOR_MGRID) {
        return ENOSYS;           /* not addressed to this manager */
    }
    switch (msg->i.subtype) {
    case SENSOR_MSG_GET_INFO:
        break;
    case SENSOR_MSG_SET_CONFIG:
        rc = sensor_apply_config(a, &m->u.cfg);
        break;
    case SENSOR_MSG_RESET_STATS:
        atomic_store_explicit(&a->rt.reset_stats, 1, memory_order_relaxed);
        break;
    case SENSOR_MSG_ACTUATE:
        atomic_store_explicit(&a->rt.actuator, m->u.act.value, memory_order_relaxed);
        sp_log(SP_LOG_INFO, 0, "client pid %d wrote actuator %d", (int)ctp->info.pid, m->u.act.value);
        break;
    default:
        return ENOSYS;
    }
    if (rc != EOK) {
        return rc;
    }
    sensor_fill_info(a, &a->reply_info);
    SETIOV(ctp->iov, &a->reply_info, sizeof(a->reply_info));
    return _RESMGR_NPARTS(1);
}

/* ------------------------------------------------------------------------ */
/* Window pulse from the sampling thread: wake ionotify()/poll() clients     */
/* ------------------------------------------------------------------------ */

/* QNX 8.0 ref: topic/i/iofunc_notify_trigger.html (count >= trigger -> MsgDeliverEvent) */
static int sensor_window_pulse(message_context_t *ctp, int type, unsigned flags, void *handle)
{
    sensor_app_t *a = handle;
    (void)ctp;
    (void)flags;
    (void)type;

    a->window_pulses++;
    /* Every armed client whose trigger count (>= 1 sample) is met gets its event. */
    iofunc_notify_trigger(a->notify, 1, IOFUNC_NOTIFY_INPUT);

    if (a->window_pulses % 100 == 0) {       /* every 100 windows: 10 s at 1 kHz/100 */
        sensor_stats_t st;
        sensor_stats_snapshot(&a->rt.stats, &st);
        sp_log(SP_LOG_INFO, 0, "samples=%llu missed=%llu lat(max)=%lldns jit(max)=%lldns actuator=%d",
               (unsigned long long)st.n, (unsigned long long)st.missed,
               (long long)st.lat_max, (long long)st.jit_max, st.actuator);
    }
    return 0;
}

/* ------------------------------------------------------------------------ */
/* Sampling thread life cycle                                                */
/* ------------------------------------------------------------------------ */

static void *sensor_rt_thread(void *arg)
{
    sensor_rt_t *rt = arg;
    sensor_rt_main(rt);
    return NULL;
}

static int sensor_rt_start(sensor_app_t *a)
{
    pthread_attr_t attr;
    int rc;

    if (a->rt.chid < 0) {
        a->rt.chid = sp_channel_create();
        if (a->rt.chid < 0) {
            sp_log(SP_LOG_ERROR, 0, "ChannelCreate failed (errno %d)", errno);
            return -1;
        }
        a->rt.coid = sp_connect_self(a->rt.chid);
        if (a->rt.coid < 0) {
            sp_log(SP_LOG_ERROR, 0, "ConnectAttach failed (errno %d)", errno);
            return -1;
        }
    }
    a->rt.cfg = a->cfg;
    a->rt.rt_priority = a->cfg.rt_priority;
    a->rt.conversion_ns = (int64_t)a->conversion_us * 1000;
    atomic_store(&a->rt.stop, 0);
    sensor_stats_pub_init(&a->rt.stats);
    if (sensor_ring_init(&a->rt.ring, SENSOR_RING_ORDER) != 0) {
        sp_log(SP_LOG_ERROR, 0, "sample ring allocation failed");
        return -1;
    }

    pthread_attr_init(&attr);
    pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_JOINABLE);
    pthread_attr_setstacksize(&attr, 256u * 1024u);
    rc = pthread_create(&a->rt_thread, &attr, sensor_rt_thread, &a->rt);
    pthread_attr_destroy(&attr);
    if (rc != 0) {
        sensor_ring_destroy(&a->rt.ring);
        sp_log(SP_LOG_ERROR, 0, "pthread_create failed (errno %d)", rc);
        return -1;
    }
    a->rt_started = 1;
    return 0;
}

static void sensor_rt_stop(sensor_app_t *a)
{
    if (!a->rt_started) {
        return;
    }
    atomic_store(&a->rt.stop, 1);
    sp_send_pulse(a->rt.coid, -1, SENSOR_PULSE_STOP, 0);
    pthread_join(a->rt_thread, NULL);
    a->rt_started = 0;
    sensor_ring_destroy(&a->rt.ring);
    atomic_store(&a->rt.ring.head, 0);
    sp_connect_detach(a->rt.coid);
    sp_channel_destroy(a->rt.chid);
    a->rt.coid = -1;
    a->rt.chid = -1;
}

/* ------------------------------------------------------------------------ */
/* Background load: N busy threads at a low priority, to show scheduling     */
/* ------------------------------------------------------------------------ */

static volatile uint64_t g_load_sink;

typedef struct {
    int cpu;        /* -1: no pinning */
} load_arg_t;

static void *load_thread(void *arg)
{
    load_arg_t *la = arg;
    uint64_t x = 0;
    if (la->cpu >= 0 && sp_pin_to_cpu(la->cpu) == 0) {
        sp_log(SP_LOG_INFO, 0, "load thread: pinned to CPU %d", la->cpu);
    }
    for (;;) {
        for (int i = 0; i < 1000000; i++) {
            x += (uint64_t)i ^ ((uint64_t)i << 3);
        }
        g_load_sink = x;
    }
    return NULL;
}

/* ------------------------------------------------------------------------ */
/* main                                                                      */
/* ------------------------------------------------------------------------ */

static void usage(const char *argv0)
{
    fprintf(stderr,
            "usage: %s [-n path] [-r rate_hz] [-w window] [-t threshold] [-p rt_priority]\n"
            "          [-a cpu] [-c conversion_us] [-l load_threads] [-T seconds] [-s seed]\n"
            "  -n  path to attach (default " SENSOR_DEVICE_PATH ")\n"
            "  -r  sampling rate in Hz (default %u)\n"
            "  -w  samples per notification window (default %u)\n"
            "  -t  actor threshold on |value| (default %d)\n"
            "  -p  sampling thread priority, SCHED_FIFO (default: max - 10)\n"
            "  -a  pin the sampling thread to this CPU; load threads go to the other CPUs\n"
            "  -c  simulated ADC conversion time in microseconds (busy wait)\n"
            "  -l  number of busy-loop threads to run at low priority\n"
            "  -T  run for N seconds, then exit (default: until SIGINT/SIGTERM)\n",
            argv0, SENSOR_DEFAULT_RATE_HZ, SENSOR_DEFAULT_WINDOW, SENSOR_DEFAULT_THRESHOLD);
}

static volatile sig_atomic_t g_quit;

static void on_signal(int sig)
{
    (void)sig;
    g_quit = 1;
}

int main(int argc, char **argv)
{
    resmgr_attr_t resmgr_attr;
    message_attr_t msg_attr;
    dispatch_t *dpp;
    dispatch_context_t *ctp;
    int id = -1;
    int opt, rc = EXIT_FAILURE;
    double seconds = 0.0;
    int64_t t0 = 0;
    int load_threads = 0;
    const char *path = SENSOR_DEVICE_PATH;
    int cpu = 0;
    uint32_t seed = 0;

    memset(&app, 0, sizeof(app));
    app.cfg.rate_hz = SENSOR_DEFAULT_RATE_HZ;
    app.cfg.window = SENSOR_DEFAULT_WINDOW;
    app.cfg.threshold = SENSOR_DEFAULT_THRESHOLD;
    app.cfg.rt_priority = 0;

    while ((opt = getopt(argc, argv, "n:r:w:t:p:a:c:l:T:s:h")) != -1) {
        switch (opt) {
        case 'n': path = optarg; break;
        case 'r': app.cfg.rate_hz = (uint32_t)atoi(optarg); break;
        case 'w': app.cfg.window = (uint32_t)atoi(optarg); break;
        case 't': app.cfg.threshold = atoi(optarg); break;
        case 'p': app.cfg.rt_priority = atoi(optarg); break;
        case 'a': cpu = atoi(optarg); break;
        case 'c': app.conversion_us = atoi(optarg); break;
        case 'l': load_threads = atoi(optarg); break;
        case 'T': seconds = atof(optarg); break;
        case 's': seed = (uint32_t)strtoul(optarg, NULL, 0); break;
        case 'h': usage(argv[0]); return EXIT_SUCCESS;
        default: usage(argv[0]); return EXIT_FAILURE;
        }
    }
    if (app.cfg.rate_hz < 100u || app.cfg.rate_hz > 10000u) {
        fprintf(stderr, "%s: rate must be between 100 and 10000 Hz\n", argv[0]);
        return EXIT_FAILURE;
    }
    if (app.cfg.window < 1u || app.cfg.window > 100000u) {
        fprintf(stderr, "%s: window must be between 1 and 100000 samples\n", argv[0]);
        return EXIT_FAILURE;
    }
    if (app.cfg.rt_priority <= 0) {
        app.cfg.rt_priority = sp_priority_max() - 10;
    }

    sensor_rt_init(&app.rt, &app.cfg, app.cfg.rt_priority);
    app.rt.cpu = cpu;
    app.rt.seed = seed;
    sp_log_register("sensor_actor");
    sp_log(SP_LOG_INFO, 0, "starting: path=%s rate=%u Hz window=%u threshold=%d prio=%d cpu=%d of %d",
           path, app.cfg.rate_hz, app.cfg.window, app.cfg.threshold, app.cfg.rt_priority,
           app.rt.cpu, sp_cpu_count());

    /* --- dispatch framework and the window pulse handler ------------------- */
    /* QNX 8.0 ref: topic/d/dispatch_create.html */
    if ((dpp = dispatch_create()) == NULL) {
        sp_log(SP_LOG_ERROR, 0, "dispatch_create failed (errno %d)", errno);
        return EXIT_FAILURE;
    }
    memset(&msg_attr, 0, sizeof(msg_attr));
    msg_attr.flags = MSG_FLAG_TYPE_PULSE;
    /* QNX 8.0 ref: topic/m/message_attach.html, topic/m/message_connect.html */
    if (message_attach(dpp, &msg_attr, SENSOR_PULSE_WINDOW, SENSOR_PULSE_WINDOW,
                       sensor_window_pulse, &app) == -1) {
        sp_log(SP_LOG_ERROR, 0, "message_attach failed (errno %d)", errno);
        goto done;
    }
    /* Connection from the sampling thread to this channel. */
    app.rt.notify_coid = message_connect(dpp, _NTO_SIDE_CHANNEL);
    app.rt.notify_priority = -1;      /* use the sending thread's priority */
    if (app.rt.notify_coid < 0) {
        sp_log(SP_LOG_ERROR, 0, "message_connect failed (errno %d)", errno);
        goto done;
    }

    /* --- POSIX-layer tables and the device attribute ----------------------- */
    /* QNX 8.0 ref: topic/r/resmgr_attach.html (resmgr_attr_t), topic/i/iofunc_func_init.html,
     * topic/r/resmgr_io_funcs_t.html, topic/i/iofunc_mount_t.html, topic/i/iofunc_attr_init.html */
    memset(&resmgr_attr, 0, sizeof(resmgr_attr));
    resmgr_attr.nparts_max = 2;             /* one IOV for read replies, one spare */
    resmgr_attr.msg_max_size = 0;           /* 0: the library picks a usable receive size */
    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect_funcs, _RESMGR_IO_NFUNCS, &io_funcs);
    io_funcs.read = sensor_read;
    io_funcs.notify = sensor_notify;
    io_funcs.msg = sensor_msg;
    io_funcs.close_ocb = sensor_close_ocb;

    memset(&mount_funcs, 0, sizeof(mount_funcs));
    mount_funcs.nfuncs = _IOFUNC_NFUNCS;
    mount_funcs.ocb_calloc = sensor_ocb_calloc;
    mount_funcs.ocb_free = sensor_ocb_free;
    memset(&mount_pt, 0, sizeof(mount_pt));
    mount_pt.funcs = &mount_funcs;

    /* QNX 8.0 signature: (attr, mode, dattr, client_info). */
    iofunc_attr_init(&app.attr, S_IFNAM | 0666, NULL, NULL);
    app.attr.mount = &mount_pt;

    /* --- publish the pathname ---------------------------------------------- */
    /* QNX 8.0 ref: topic/r/resmgr_attach.html (needs PROCMGR_AID_PATHSPACE, granted by default) */
    if ((id = resmgr_attach(dpp, &resmgr_attr, path, _FTYPE_ANY, 0,
                            &connect_funcs, &io_funcs, &app)) == -1) {
        sp_log(SP_LOG_ERROR, 0, "resmgr_attach(%s) failed (errno %d)", path, errno);
        goto done;
    }
    sp_log(SP_LOG_INFO, 0, "attached %s (clock period %lld ns, %llu cycles/s)",
           path, (long long)sp_clock_period_ns(), (unsigned long long)sp_cycles_per_sec());

    /* --- sampling thread and optional background load ---------------------- */
    /* load threads: SCHED_FIFO at a low priority and, with -a, pinned to other CPUs
     * (ThreadCtl(_NTO_TCTL_RUNMASK), topic/t/threadctl.html) */
    if (sensor_rt_start(&app) != 0) {
        goto done;
    }
    {
        int ncpus = sp_cpu_count();
        for (int i = 0; i < load_threads; i++) {
            pthread_t tid;
            pthread_attr_t attr;
            struct sched_param sp;
            static load_arg_t la[16];
            pthread_attr_init(&attr);
            pthread_attr_setdetachstate(&attr, PTHREAD_CREATE_DETACHED);
            /* Keep the busy threads off the sampling CPU when there is more
             * than one processor; otherwise priority alone protects the loop. */
            la[i % 16].cpu = (app.rt.cpu >= 0 && ncpus > 1)
                             ? (app.rt.cpu + 1 + (i % (ncpus - 1))) % ncpus : -1;
            if (pthread_create(&tid, &attr, load_thread, &la[i % 16]) == 0) {
                memset(&sp, 0, sizeof(sp));
                sp.sched_priority = app.cfg.rt_priority > 20 ? app.cfg.rt_priority - 20 : 1;
                pthread_setschedparam(tid, SCHED_FIFO, &sp);
            }
            pthread_attr_destroy(&attr);
        }
    }

    /* --- signals and the dispatch loop ------------------------------------- */
    {
        struct sigaction sa;
        memset(&sa, 0, sizeof(sa));
        sa.sa_handler = on_signal;
        sigaction(SIGINT, &sa, NULL);
        sigaction(SIGTERM, &sa, NULL);
    }
    signal(SIGPIPE, SIG_IGN);

    /* QNX 8.0 ref: topic/d/dispatch_context_alloc.html, topic/d/dispatch_block.html,
     * topic/d/dispatch_handler.html */
    if ((ctp = dispatch_context_alloc(dpp)) == NULL) {
        sp_log(SP_LOG_ERROR, 0, "dispatch_context_alloc failed (errno %d)", errno);
        goto done;
    }
    app.quit = 0;
    sp_log(SP_LOG_INFO, 0, "ready; read %s with sensor_client", path);
    while (!app.quit && !g_quit) {
        if (dispatch_block(ctp) == NULL) {
            sp_log(SP_LOG_ERROR, 0, "dispatch_block failed (errno %d)", errno);
            break;
        }
        if (dispatch_handler(ctp) == -1) {
            sp_log(SP_LOG_ERROR, 0, "dispatch_handler failed (errno %d)", errno);
            break;
        }
        if (seconds > 0.0) {
            int64_t now = sp_monotonic_ns();
            if (t0 == 0) {
                t0 = now;
            } else if ((double)(now - t0) >= seconds * 1e9) {
                app.quit = 1;
            }
        }
    }
    rc = EXIT_SUCCESS;

done:
    sp_log(SP_LOG_INFO, 0, "stopping");
    sensor_rt_stop(&app);
    if (id != -1) {
        /* QNX 8.0 ref: topic/r/resmgr_detach.html, topic/d/dispatch_destroy.html */
        resmgr_detach(dpp, id, _RESMGR_DETACH_PATHNAME);
    }
    if (app.rt.notify_coid >= 0) {
        sp_connect_detach(app.rt.notify_coid);
    }
    if (dpp) {
        dispatch_destroy(dpp);
    }
    if (app.rt.coid >= 0) {
        sp_connect_detach(app.rt.coid);
    }
    if (app.rt.chid >= 0) {
        sp_channel_destroy(app.rt.chid);
    }
    return rc;
}
