/*
 * Sensor Actor — client for /dev/sensor0 on QNX 8.0.
 *
 * Shows the client side of the native IPC:
 *   open()                     -> _IO_CONNECT handled by the resource manager
 *   MsgSend() with an _IO_MSG  -> sensor_msg(): configure, read statistics
 *   ionotify() + SIGEV_PULSE   -> poll()/select()-style wake-up through a pulse
 *                                 (the event is registered with MsgRegisterEvent)
 *   read()                     -> samples copied by the resource manager
 *   MsgReceivePulse()          -> wait for the "input available" pulse
 *
 * The client prints the wake-up latency histogram measured by the server
 * (ClockCycles / CLOCK_MONOTONIC grid) and an inter-arrival jitter histogram
 * computed from the ClockCycles() stamps carried in every sample.
 *
 * QNX SDP 8.0 C Library Reference: ionotify(), MsgRegisterEvent(), SIGEV_PULSE_INIT,
 * ChannelCreate(), ConnectAttach(), MsgReceivePulse(), MsgSend().
 */
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include "sensor_actor.h"
#include "sensor_core.h"
#include "sensor_platform.h"

#include <sys/iomsg.h>
#include <sys/neutrino.h>
#include <sys/netmgr.h>

#define CLIENT_BATCH 256u

typedef struct sensor_msg_req {
    io_msg_t         hdr;
    union {
        sensor_config_t  cfg;
        sensor_actuate_t act;
    } u;
} sensor_msg_req_t;

typedef struct client_hist {
    uint64_t count[SENSOR_HIST_BINS];
    uint64_t total;
    int64_t  min, max;
    double   sum;
} client_hist_t;

static void hist_add(client_hist_t *h, int64_t ns)
{
    h->count[sensor_hist_bin(ns)]++;
    h->total++;
    if (ns < h->min) h->min = ns;
    if (ns > h->max) h->max = ns;
    h->sum += (double)ns;
}

static void print_hist(const char *title, const uint64_t *count, uint64_t total)
{
    uint64_t peak = 0;
    char bar[41];

    for (uint32_t i = 0; i < SENSOR_HIST_BINS; i++) {
        if (count[i] > peak) peak = count[i];
    }
    printf("\n%s (%llu samples)\n", title, (unsigned long long)total);
    printf("%-16s %10s %7s  %s\n", "interval error (ns)", "count", "share", "");
    for (uint32_t i = 0; i < SENSOR_HIST_BINS; i++) {
        static const char *lo[SENSOR_HIST_BINS] = {
            "-inf", "1k", "2k", "5k", "10k", "20k", "50k", "100k", "200k", "500k", "1M", "2M", "5M", "10M"
        };
        uint32_t len = peak ? (uint32_t)((count[i] * 40u + peak - 1u) / peak) : 0u;
        if (len > 40u) len = 40u;
        memset(bar, '#', len);
        bar[len] = '\0';
        printf("%6s - %-6s %10llu %6.2f%%  %s\n",
               lo[i], i + 1u < SENSOR_HIST_BINS ? lo[i + 1u] : "+inf",
               (unsigned long long)count[i],
               total ? 100.0 * (double)count[i] / (double)total : 0.0, bar);
    }
}

static void print_info(const sensor_info_t *info)
{
    printf("\nSensor Actor /dev/sensor0 — %u Hz, window %u, threshold %d, rt priority %d\n",
           info->config.rate_hz, info->config.window, info->config.threshold, info->rt_priority);
    printf("clock: %llu cycles/s, clock period %llu ns; %d CPUs, sampling thread pinned to CPU %d\n",
           (unsigned long long)info->cycles_per_sec, (unsigned long long)info->clock_period_ns,
           info->cpu_count, info->pinned_cpu);
    printf("samples %llu, windows %llu, missed ticks %llu, stale pulses %llu\n",
           (unsigned long long)info->samples_produced, (unsigned long long)info->windows,
           (unsigned long long)info->missed_ticks, (unsigned long long)info->stale_pulses);
    printf("wake-up latency: min %lld ns, mean %.0f ns, max %lld ns, stddev %.0f ns\n",
           (long long)info->lat_min_ns, info->lat_mean_ns, (long long)info->lat_max_ns, info->lat_stddev_ns);
    printf("period jitter:   min %lld ns, mean %.0f ns, max %lld ns, stddev %.0f ns\n",
           (long long)info->jit_min_ns, info->jit_mean_ns, (long long)info->jit_max_ns, info->jit_stddev_ns);
    printf("actor: %llu threshold events, actuator %d, reaction max %lld ns, work max %lld ns\n",
           (unsigned long long)info->threshold_events, info->actuator_state,
           (long long)info->actuator_reaction_max_ns, (long long)info->work_max_ns);
}

static void print_json(const sensor_info_t *info, const client_hist_t *jh,
                       uint64_t samples_read, uint64_t read_calls, uint64_t window_pulses,
                       uint64_t sequence_gaps)
{
    printf("{\"device\":\"%s\",\"rate_hz\":%u,\"window\":%u,\"threshold\":%d,\"rt_priority\":%d,",
           SENSOR_DEVICE_PATH, info->config.rate_hz, info->config.window, info->config.threshold,
           info->rt_priority);
    printf("\"cycles_per_sec\":%llu,\"clock_period_ns\":%llu,", (unsigned long long)info->cycles_per_sec,
           (unsigned long long)info->clock_period_ns);
    printf("\"samples\":%llu,\"windows\":%llu,\"missed_ticks\":%llu,\"stale_pulses\":%llu,",
           (unsigned long long)info->samples_produced, (unsigned long long)info->windows,
           (unsigned long long)info->missed_ticks, (unsigned long long)info->stale_pulses);
    printf("\"latency_ns\":{\"min\":%lld,\"mean\":%.1f,\"max\":%lld,\"stddev\":%.1f},",
           (long long)info->lat_min_ns, info->lat_mean_ns, (long long)info->lat_max_ns, info->lat_stddev_ns);
    printf("\"jitter_ns\":{\"min\":%lld,\"mean\":%.1f,\"max\":%lld,\"stddev\":%.1f},",
           (long long)info->jit_min_ns, info->jit_mean_ns, (long long)info->jit_max_ns, info->jit_stddev_ns);
    printf("\"histogram_bins_ns\":[");
    for (uint32_t i = 0; i < SENSOR_HIST_BINS; i++) {
        printf("%s%u", i ? "," : "", sensor_hist_edges_ns[i]);
    }
    printf("],\"latency_histogram\":[");
    for (uint32_t i = 0; i < SENSOR_HIST_BINS; i++) {
        printf("%s%llu", i ? "," : "", (unsigned long long)info->hist[i]);
    }
    printf("],\"client_interarrival_jitter_ns\":{\"min\":%lld,\"mean\":%.1f,\"max\":%lld,\"histogram\":[",
           (long long)jh->min, jh->total ? jh->sum / (double)jh->total : 0.0, (long long)jh->max);
    for (uint32_t i = 0; i < SENSOR_HIST_BINS; i++) {
        printf("%s%llu", i ? "," : "", (unsigned long long)jh->count[i]);
    }
    printf("]},\"threshold_events\":%llu,\"actuator_state\":%d,\"reaction_max_ns\":%lld,",
           (unsigned long long)info->threshold_events, info->actuator_state,
           (long long)info->actuator_reaction_max_ns);
    printf("\"work_max_ns\":%lld,\"read_calls\":%llu,\"samples_read\":%llu,"
           "\"window_pulses_received\":%llu,\"client_sequence_gaps\":%llu}\n",
           (long long)info->work_max_ns, (unsigned long long)read_calls, (unsigned long long)samples_read,
           (unsigned long long)window_pulses, (unsigned long long)sequence_gaps);
}

/* QNX 8.0 ref: topic/m/msgsend.html (long MsgSend(coid, smsg, sbytes, rmsg, rbytes)) */
static int get_info(int fd, sensor_info_t *info)
{
    sensor_msg_req_t req;
    memset(&req, 0, sizeof(req));
    req.hdr.i.type = _IO_MSG;
    req.hdr.i.combine_len = sizeof(req);
    req.hdr.i.mgrid = SENSOR_MGRID;
    req.hdr.i.subtype = SENSOR_MSG_GET_INFO;
    if (MsgSend(fd, &req, sizeof(req), info, sizeof(*info)) == -1) {
        return -1;
    }
    return info->magic == SENSOR_INFO_MAGIC ? 0 : -1;
}

static int set_config(int fd, const sensor_config_t *cfg, sensor_info_t *info)
{
    sensor_msg_req_t req;
    memset(&req, 0, sizeof(req));
    req.hdr.i.type = _IO_MSG;
    req.hdr.i.combine_len = sizeof(req);
    req.hdr.i.mgrid = SENSOR_MGRID;
    req.hdr.i.subtype = SENSOR_MSG_SET_CONFIG;
    req.u.cfg = *cfg;
    return MsgSend(fd, &req, sizeof(req), info, sizeof(*info)) == -1 ? -1 : 0;
}

static int actuate(int fd, int32_t value, sensor_info_t *info)
{
    sensor_msg_req_t req;
    memset(&req, 0, sizeof(req));
    req.hdr.i.type = _IO_MSG;
    req.hdr.i.combine_len = sizeof(req);
    req.hdr.i.mgrid = SENSOR_MGRID;
    req.hdr.i.subtype = SENSOR_MSG_ACTUATE;
    req.u.act.value = value;
    return MsgSend(fd, &req, sizeof(req), info, sizeof(*info)) == -1 ? -1 : 0;
}

static void usage(const char *argv0)
{
    fprintf(stderr,
            "usage: %s [-n path] [-d seconds] [-r rate_hz] [-w window] [-t threshold] [-p priority]\n"
            "                 [-a actuator_value] [-P] [-j]\n"
            "  -d  how long to stream samples (default 5 s)\n"
            "  -r/-w/-t/-p  change the sampling rate, window, threshold or sampling priority first\n"
            "  -a  write a value to the actuator (the actor side of Sensor Actor)\n"
            "  -P  wait with poll() instead of ionotify() + pulses\n"
            "  -j  print a JSON summary instead of text\n",
            argv0);
}

int main(int argc, char **argv)
{
    const char *path = SENSOR_DEVICE_PATH;
    double seconds = 5.0;
    int use_poll = 0, json = 0, actuator = 0, have_actuator = 0;
    int fd, chid = -1, coid = -1, rc = EXIT_FAILURE;
    sensor_info_t info;
    sensor_config_t cfg;
    int have_cfg = 0;
    sensor_sample_t buf[CLIENT_BATCH];
    client_hist_t jh;
    struct sigevent client_event;
    uint64_t prev_cycles = 0, prev_seq = 0, total = 0, sequence_gaps = 0;
    uint64_t read_calls = 0, threshold_seen = 0, window_pulses = 0;
    int64_t t_start;
    int opt;

    memset(&cfg, 0, sizeof(cfg));
    while ((opt = getopt(argc, argv, "n:d:r:w:t:p:a:Pjh")) != -1) {
        switch (opt) {
        case 'n': path = optarg; break;
        case 'd': seconds = atof(optarg); break;
        case 'r': cfg.rate_hz = (uint32_t)atoi(optarg); have_cfg = 1; break;
        case 'w': cfg.window = (uint32_t)atoi(optarg); have_cfg = 1; break;
        case 't': cfg.threshold = atoi(optarg); have_cfg = 1; break;
        case 'p': cfg.rt_priority = atoi(optarg); have_cfg = 1; break;
        case 'a': actuator = atoi(optarg); have_actuator = 1; break;
        case 'P': use_poll = 1; break;
        case 'j': json = 1; break;
        case 'h': usage(argv[0]); return EXIT_SUCCESS;
        default: usage(argv[0]); return EXIT_FAILURE;
        }
    }

    /* 1. open the device: the resource manager's connect path allocates an OCB.
     * QNX 8.0 ref: Writing a Resource Manager, "The client's view" */
    if ((fd = open(path, O_RDONLY)) == -1) {
        fprintf(stderr, "open(%s): %s\n", path, strerror(errno));
        return EXIT_FAILURE;
    }
    if (get_info(fd, &info) != 0) {
        fprintf(stderr, "get_info: %s\n", strerror(errno));
        goto out;
    }
    if (have_cfg) {
        sensor_config_t n = info.config;
        if (cfg.rate_hz) n.rate_hz = cfg.rate_hz;
        if (cfg.window) n.window = cfg.window;
        if (cfg.threshold) n.threshold = cfg.threshold;
        if (cfg.rt_priority) n.rt_priority = cfg.rt_priority;
        if (set_config(fd, &n, &info) != 0) {
            fprintf(stderr, "set_config: %s\n", strerror(errno));
            goto out;
        }
        if (get_info(fd, &info) != 0) {
            goto out;
        }
    }

    /* 2. a private channel and a connection to it: the resource manager will
     *    deliver our pulse through this connection when input is available.
     *    QNX 8.0: the event must be registered against the connection to the
     *    server (MsgRegisterEvent) before it can be delivered by that server. */
    if (!use_poll) {
        struct sigevent ev;
        /* QNX 8.0 ref: topic/c/channelcreate.html, topic/c/connectattach.html */
        if ((chid = ChannelCreate(0)) == -1 ||
            (coid = ConnectAttach(ND_LOCAL_NODE, 0, chid, _NTO_SIDE_CHANNEL, _NTO_COF_CLOEXEC)) == -1) {
            fprintf(stderr, "channel setup: %s\n", strerror(errno));
            goto out;
        }
        /* QNX 8.0 ref: topic/s/sigevent.html (SIGEV_PULSE_INIT, SIGEV_PULSE_PRIO_INHERIT),
         * topic/m/msgregisterevent.html, topic/m/msgdeliverevent.html */
        SIGEV_PULSE_INIT(&ev, coid, SIGEV_PULSE_PRIO_INHERIT, SENSOR_PULSE_CLIENT, 0);
        if (MsgRegisterEvent(&ev, fd) == -1) {
            fprintf(stderr, "MsgRegisterEvent: %s\n", strerror(errno));
            goto out;
        }
        client_event = ev;   /* the handle that replaces the event */
    }

    if (!json) {
        print_info(&info);
        printf("streaming for %.1f s via %s ...\n", seconds, use_poll ? "poll()" : "ionotify() + pulse");
    }
    memset(&jh, 0, sizeof(jh));
    jh.min = INT64_MAX;
    jh.max = INT64_MIN;
    t_start = sp_monotonic_ns();

    /* 3. stream until the time is up. */
    while (sp_monotonic_ns() - t_start < (int64_t)(seconds * 1e9)) {
        struct _pulse pulse;
        ssize_t n;
        int64_t period_ns = (int64_t)(1000000000ull / info.config.rate_hz);

        if (use_poll) {
            struct pollfd pfd = { .fd = fd, .events = POLLIN, .revents = 0 };
            if (poll(&pfd, 1, 1000) <= 0) {   /* topic/p/poll.html: same _IO_NOTIFY path */
                continue;
            }
        } else {
            /* Arm the notification: if input is already available we get the
             * condition back, otherwise the registered pulse is delivered later. */
            /* QNX 8.0 ref: topic/i/ionotify.html (_NOTIFY_ACTION_POLLARM, _NOTIFY_COND_INPUT) */
            int ready = ionotify(fd, _NOTIFY_ACTION_POLLARM, _NOTIFY_COND_INPUT, &client_event);
            if (ready == -1) {
                fprintf(stderr, "ionotify: %s\n", strerror(errno));
                goto out;
            }
            /* POLLARM does not arm an event if data is already available. */
            if (!(ready & _NOTIFY_COND_INPUT)) {
                uint64_t wait_ns = 1000000000ULL;
                if (TimerTimeout(CLOCK_MONOTONIC, _NTO_TIMEOUT_RECEIVE, NULL, &wait_ns, NULL) == -1) {
                    perror("TimerTimeout");
                    goto out;
                }
                if (MsgReceivePulse(chid, &pulse, sizeof(pulse), NULL) == -1) {
                    if (errno == ETIMEDOUT || errno == EINTR) continue;
                    perror("MsgReceivePulse");
                    goto out;
                }
                if (pulse.code != SENSOR_PULSE_CLIENT) continue;
                window_pulses++;
            }
        }

        /* 4. drain what is available; read() never blocks on this device. */
        while ((n = read(fd, buf, sizeof(buf))) > 0) {
            size_t count = (size_t)n / sizeof(sensor_sample_t);
            for (size_t i = 0; i < count; i++) {
                if (prev_seq && buf[i].seq == prev_seq + 1 && buf[i].cycles >= prev_cycles) {
                    int64_t delta_ns = sp_cycles_to_ns(buf[i].cycles - prev_cycles, info.cycles_per_sec);
                    hist_add(&jh, delta_ns - period_ns);
                } else if (prev_seq && buf[i].seq > prev_seq + 1) {
                    sequence_gaps += buf[i].seq - prev_seq - 1;
                }
                prev_seq = buf[i].seq;
                prev_cycles = buf[i].cycles;
                if (buf[i].flags & SENSOR_SAMPLE_THRESHOLD) {
                    threshold_seen++;
                }
            }
            total += count;
            read_calls++;
            if (sp_monotonic_ns() - t_start >= (int64_t)(seconds * 1e9)) break;
        }
        if (n == -1 && errno != EAGAIN) {
            fprintf(stderr, "read: %s\n", strerror(errno));
            goto out;
        }
    }

    if (jh.total == 0) {
        fprintf(stderr, "Too few consecutive samples to measure inter-arrival jitter.\n");
        goto out;
    }
    if (have_actuator) {
        if (actuate(fd, actuator, &info) != 0) {
            fprintf(stderr, "actuate: %s\n", strerror(errno));
            goto out;
        }
    }
    if (get_info(fd, &info) != 0) {
        fprintf(stderr, "get_info: %s\n", strerror(errno));
        goto out;
    }
    if (json) {
        print_json(&info, &jh, total, read_calls, window_pulses, sequence_gaps);
    } else {
        printf("read %llu samples in %llu read() calls (%llu window pulses), %llu threshold samples seen\n",
               (unsigned long long)total, (unsigned long long)read_calls,
               (unsigned long long)window_pulses, (unsigned long long)threshold_seen);
        print_info(&info);
        print_hist("Wake-up latency histogram (resource manager, CLOCK_MONOTONIC grid)", info.hist, info.samples_produced);
        print_hist("Inter-arrival jitter histogram (client, ClockCycles() stamps)", jh.count, jh.total);
    }
    rc = EXIT_SUCCESS;

out:
    if (!use_poll && coid >= 0) {
        ConnectDetach(coid);
    }
    if (!use_poll && chid >= 0) {
        ChannelDestroy(chid);
    }
    close(fd);
    return rc;
}
