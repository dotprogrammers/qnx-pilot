/*
 * HOST STUB — not the QNX header. Minimal declarations so that the QNX
 * sources compile on macOS/Linux. Layouts and values are placeholders; the
 * real build uses the QNX SDP 8.0 headers.
 */
#ifndef HOST_STUB_SYS_NEUTRINO_H
#define HOST_STUB_SYS_NEUTRINO_H

#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <signal.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/types.h>
#include <time.h>
#include <unistd.h>

typedef int rcvid_t;
struct _msg_info_stub;
#ifndef EOK
#define EOK 0
#endif

#define ND_LOCAL_NODE 0
#define _NTO_SIDE_CHANNEL 1
#define _NTO_COF_CLOEXEC 2
#define _NTO_TIMEOUT_RECEIVE 0x00000004
#define TIMER_ABSTIME 1
#define SIGEV_PULSE (-1)
#define SIGEV_PULSE_PRIO_INHERIT (-1)

struct _pulse {
    uint16_t type;
    uint16_t subtype;
    int8_t code;
    uint8_t zero[3];
    union sigval value;
    int32_t scoid;
};

struct _itimer {
    uint64_t nsec;
    uint64_t interval_nsec;
};

struct _clockperiod {
    uint32_t nsec;
    int32_t fract;
};

#ifndef SIGEV_PULSE_INIT
#define SIGEV_PULSE_INIT(ev, coid, prio, code, value) do { \
        struct sigevent *__e = (ev); \
        memset(__e, 0, sizeof(*__e)); \
        __e->sigev_notify = SIGEV_PULSE; \
        __e->sigev_signo = (coid); \
        __e->sigev_value.sival_int = (code); \
    } while (0)
#endif

int ChannelCreate(unsigned flags);
int ChannelDestroy(int chid);
int ConnectAttach(uint32_t reserved, pid_t pid, int chid, unsigned index, int flags);
int ConnectDetach(int coid);
int TimerCreate(clockid_t id, const struct sigevent *event);
int TimerSettime(int id, int flags, const struct _itimer *itime, struct _itimer *oitime);
int TimerDestroy(int id);
int TimerTimeout(clockid_t id, uint32_t flags, const struct sigevent *notify,
                 const uint64_t *ntime, uint64_t *otime);
int MsgReceivePulse(int chid, void *pulse, size_t bytes, struct _msg_info_stub *info);
int MsgSendPulse(int coid, int priority, int code, int value);
long MsgSend(int coid, const void *smsg, size_t sbytes, void *rmsg, size_t rbytes);
int MsgRegisterEvent(struct sigevent *event, int coid);
uint64_t ClockCycles(void);
int ClockPeriod(clockid_t id, const struct _clockperiod *new, struct _clockperiod *old, int reserved);
int nanospin_ns(unsigned long nsec);

#endif
