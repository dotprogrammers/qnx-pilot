/*
 * HOST STUB — not the QNX header. io_msg_t layout follows the QNX 8.0
 * "Writing a Resource Manager" guide (type, combine_len, mgrid, subtype).
 */
#ifndef HOST_STUB_SYS_IOMSG_H
#define HOST_STUB_SYS_IOMSG_H

#include <stdint.h>
#include <sys/neutrino.h>

#define _IO_MSG 0x1007

struct _io_msg {
    uint16_t type;
    uint16_t combine_len;
    uint16_t mgrid;
    uint16_t subtype;
};
typedef union _io_msg_union {
    struct _io_msg i;
} io_msg_t;

#define _NOTIFY_COND_INPUT  0x10000000
#define _NOTIFY_COND_OUTPUT 0x20000000
#define _NOTIFY_COND_OBAND  0x40000000
#define _NOTIFY_ACTION_POLL     4
#define _NOTIFY_ACTION_POLLARM  5

int ionotify(int fd, int action, int flags, const struct sigevent *event);

#endif
