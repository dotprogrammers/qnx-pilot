/*
 * Sensor Actor — wire protocol shared by the resource manager (sensor_actor)
 * and its clients (sensor_client) on QNX 8.0.
 *
 * Everything here is plain C; it is compiled on the QNX target and also by the
 * host unit tests, so it must not depend on QNX headers.
 */
#ifndef SENSOR_ACTOR_H
#define SENSOR_ACTOR_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Pathname that the resource manager attaches with resmgr_attach(). */
#define SENSOR_DEVICE_PATH "/dev/sensor0"

/* Default configuration. */
#define SENSOR_DEFAULT_RATE_HZ      1000u    /* 1 kHz sampling loop */
#define SENSOR_DEFAULT_WINDOW       100u     /* samples per notification window (100 ms) */
#define SENSOR_DEFAULT_THRESHOLD    900      /* |value| that makes the actor react */
#define SENSOR_RING_ORDER           12u      /* ring holds 2^12 = 4096 samples (4 s at 1 kHz) */
#define SENSOR_HIST_BINS            14u
#define SENSOR_INFO_MAGIC           0x53454e53u /* "SENS" */

/* Flags in sensor_sample_t.flags. */
#define SENSOR_SAMPLE_THRESHOLD     0x0001u  /* the sample crossed the threshold (actor fired) */
#define SENSOR_SAMPLE_WINDOW_END    0x0002u  /* last sample of a notification window */

/* One sample as produced by the 1 kHz loop and returned by read(). */
typedef struct sensor_sample {
    uint64_t seq;      /* 1-based sequence number since the loop started */
    uint64_t cycles;   /* ClockCycles() stamp taken when the timer pulse was serviced */
    int32_t  value;    /* simulated ADC counts */
    uint32_t flags;    /* SENSOR_SAMPLE_* */
} sensor_sample_t;

/* Snapshot of a sensor_sample_t plus the latency of that sample (client side). */
#define SENSOR_SAMPLE_BYTES ((int)sizeof(sensor_sample_t))

/*
 * User-defined messages (_IO_MSG). The client builds sensor_msg_t and sends it
 * with MsgSend(); the resource manager answers it in its io_msg handler.
 * The first four members are the io_msg_t header (type, combine_len, mgrid,
 * subtype) — see "User-defined message I/O function handler" in the QNX 8.0
 * "Writing a Resource Manager" guide.
 */
#define SENSOR_MGRID            0x5345u  /* manager id "SE" — anything else is ignored */
#define SENSOR_MSG_GET_INFO     1        /* reply: sensor_info_t */
#define SENSOR_MSG_SET_CONFIG   2        /* request carries sensor_config_t; reply: sensor_info_t */
#define SENSOR_MSG_RESET_STATS  3        /* reply: sensor_info_t */
#define SENSOR_MSG_ACTUATE      4        /* request carries sensor_actuate_t (manual actuator poke) */

typedef struct sensor_config {
    uint32_t rate_hz;        /* sampling rate (period = 1e9 / rate_hz ns) */
    uint32_t window;         /* samples per notification window */
    int32_t  threshold;      /* actor threshold on |value| */
    int32_t  rt_priority;    /* sampling thread priority (0 = leave unchanged) */
} sensor_config_t;

typedef struct sensor_actuate {
    int32_t  value;          /* actuator output to apply */
    uint32_t reserved;
} sensor_actuate_t;

/* Reply to SENSOR_MSG_GET_INFO / SET_CONFIG / RESET_STATS. */
typedef struct sensor_info {
    uint32_t magic;                   /* SENSOR_INFO_MAGIC, endianness/alignment check */
    uint32_t ring_order;              /* SENSOR_RING_ORDER */
    sensor_config_t config;           /* configuration in effect */
    uint64_t cycles_per_sec;          /* conversion for sensor_sample_t.cycles */
    uint64_t clock_period_ns;         /* ClockPeriod() / clock_getres() of CLOCK_MONOTONIC */
    uint64_t samples_produced;        /* total samples pushed by the sampling loop */
    uint64_t windows;                 /* notification windows completed */
    uint64_t missed_ticks;            /* periods the loop was late for (estimated) */
    uint64_t threshold_events;        /* actor firings */
    uint64_t stale_pulses;            /* timer pulses drained after a late wake-up */
    /* Wake-up latency statistics in nanoseconds (latency = stamp - ideal grid). */
    int64_t  lat_min_ns, lat_max_ns;
    double   lat_mean_ns, lat_stddev_ns;
    /* Period jitter statistics in nanoseconds (delta between stamps - period). */
    int64_t  jit_min_ns, jit_max_ns;
    double   jit_mean_ns, jit_stddev_ns;
    /* Work done inside one tick (ADC conversion + bookkeeping). */
    int64_t  work_max_ns;
    int64_t  actuator_reaction_max_ns;  /* threshold crossing -> actuator write */
    int32_t  actuator_state;            /* last actuator output */
    int32_t  rt_priority;               /* sampling thread priority in effect */
    int32_t  pinned_cpu;                /* CPU the sampling thread is pinned to (-1 = any) */
    int32_t  cpu_count;                 /* processors on the target */
    uint64_t hist[SENSOR_HIST_BINS];    /* wake-up latency histogram */
    uint64_t reserved[4];
} sensor_info_t;

/* Upper edges of the wake-up latency histogram bins, in nanoseconds. */
extern const uint32_t sensor_hist_edges_ns[SENSOR_HIST_BINS];

/*
 * Pulse codes. Both are inside the range _PULSE_CODE_MINAVAIL ..
 * _PULSE_CODE_MAXAVAIL that QNX reserves for application pulses.
 */
#define SENSOR_PULSE_WINDOW  1   /* sampling thread -> dispatch thread: a window of samples is ready */
#define SENSOR_PULSE_CLIENT  2   /* resource manager -> client (ionotify): input is available */
#define SENSOR_PULSE_TICK    3   /* kernel timer -> sampling thread: one sampling period elapsed */
#define SENSOR_PULSE_STOP    4   /* any thread -> sampling thread: leave the loop */

#ifdef __cplusplus
}
#endif
#endif /* SENSOR_ACTOR_H */
