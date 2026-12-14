/*
 * HOST STUB — not the QNX header. Only the names used by the Sensor Actor
 * sources are declared; the structures are stand-ins with the right members.
 * Signatures follow the QNX SDP 8.0 C Library Reference.
 */
#ifndef HOST_STUB_SYS_IOFUNC_H
#define HOST_STUB_SYS_IOFUNC_H

#include <pthread.h>
#include <stddef.h>
#include <stdint.h>
#include <sys/types.h>
#include <sys/stat.h>
#include <time.h>
#include <sys/neutrino.h>

#ifndef _IOFUNC_NFUNCS
#define _IOFUNC_NFUNCS 5
#endif
typedef struct resmgr_context resmgr_context_t;
typedef struct _dispatch dispatch_t;
typedef struct _resmgr_connect_funcs resmgr_connect_funcs_t;
typedef struct _resmgr_io_funcs resmgr_io_funcs_t;
typedef union _io_msg_union io_msg_t;
typedef struct _iofunc_funcs iofunc_funcs_t;
typedef struct _iofunc_mount iofunc_mount_t;

#define _RESMGR_CONNECT_NFUNCS 2
#define _RESMGR_IO_NFUNCS 30
#define _RESMGR_DETACH_PATHNAME 0x0001

#ifndef IOFUNC_OCB_T
#define IOFUNC_OCB_T iofunc_ocb_t
#endif
#ifndef IOFUNC_ATTR_T
#define IOFUNC_ATTR_T iofunc_attr_t
#endif
#define RESMGR_OCB_T   IOFUNC_OCB_T
#define RESMGR_HANDLE_T IOFUNC_ATTR_T

typedef struct _iovec {
    void *iov_base;
    size_t iov_len;
} iov_t;

#define SETIOV(iov, addr, len) do { (iov)->iov_base = (void *)(addr); (iov)->iov_len = (len); } while (0)
#define _RESMGR_NPARTS(n) (n)
#define _RESMGR_STATUS(ctp, st) ((ctp)->status = (int)(st))
#define _IO_SET_READ_NBYTES(ctp, n) ((ctp)->status = (int)(n))

typedef struct _client_info { int flags; uid_t euid; gid_t egid; uid_t ruid; pid_t pid; int nd; } client_info_t;

typedef struct _iofunc_notify_list iofunc_notify_list_t;
typedef struct _iofunc_notify {
    int rcvid;
    struct sigevent event;
    int flags;
    struct _iofunc_notify *next;
} iofunc_notify_t;

typedef struct _iofunc_attr {
    mode_t mode;
    uid_t uid;
    gid_t gid;
    uint64_t nbytes;
    off_t inode;
    uint16_t status;
    uint16_t count, rcount, wcount, rlocks, wlocks;
    uint16_t flags;
    iofunc_mount_t *mount;
    pthread_mutex_t lock;
} iofunc_attr_t;

typedef struct _iofunc_ocb {
    IOFUNC_ATTR_T *attr;
    int32_t ioflag;
    off_t offset;
} iofunc_ocb_t;

typedef struct _iofunc_funcs {
    unsigned nfuncs;
    IOFUNC_OCB_T *(*ocb_calloc)(resmgr_context_t *ctp, IOFUNC_ATTR_T *attr);
    void (*ocb_free)(IOFUNC_OCB_T *ocb);
    int (*attr_lock)(IOFUNC_ATTR_T *attr);
    int (*attr_unlock)(IOFUNC_ATTR_T *attr);
    int (*attr_trylock)(IOFUNC_ATTR_T *attr);
} iofunc_funcs_t;

typedef struct _iofunc_mount {
    uint32_t flags;
    uint32_t conf;
    dev_t dev;
    int32_t blocksize;
    iofunc_funcs_t *funcs;
    void *power;
    size_t size;
    uint32_t ext_flags;
    uint32_t timeres;
    uint64_t reserved[4];
} iofunc_mount_t;




struct _iofunc_notify_cond;

struct resmgr_context {
    rcvid_t rcvid;
    unsigned flags;
    int status;
    size_t offset;
    size_t size;
    iov_t iov[1];
    client_info_t info;
};

struct _io_read { uint16_t type; uint16_t combine_len; uint32_t nbytes; uint32_t xtype; uint32_t zero; };
typedef union { struct _io_read i; } io_read_t;

struct _io_notify { uint16_t type; uint16_t combine_len; int32_t action; int32_t flags; struct sigevent event; };
typedef union { struct _io_notify i; } io_notify_t;

struct _io_open { uint16_t type; uint16_t combine_len; int32_t ioflag; mode_t mode; uint16_t path_len; };
typedef union { struct _io_open connect; } io_open_t;

#ifndef S_IFNAM
#define S_IFNAM 0x00006000
#endif

#define IOFUNC_NOTIFY_INPUT  0
#define IOFUNC_NOTIFY_OUTPUT 1
#define IOFUNC_NOTIFY_OBAND  2

void iofunc_attr_init(iofunc_attr_t *attr, mode_t mode, iofunc_attr_t *dattr, struct _client_info *info);
void iofunc_func_init(unsigned nconnect, resmgr_connect_funcs_t *connect, unsigned nio, resmgr_io_funcs_t *io);
int  iofunc_open(resmgr_context_t *ctp, io_open_t *msg, iofunc_attr_t *attr, iofunc_attr_t *dattr,
                  struct _client_info *info);
int  iofunc_read_verify(resmgr_context_t *ctp, io_read_t *msg, iofunc_ocb_t *ocb, int *nonblock);
int  iofunc_notify(resmgr_context_t *ctp, io_notify_t *msg, iofunc_notify_t *nop, int trig,
                   const int *notifycounts, int *armed);
void iofunc_notify_trigger(iofunc_notify_t *nop, int count, int index);
void iofunc_notify_remove(resmgr_context_t *ctp, iofunc_notify_t *nop);
int  iofunc_close_ocb_default(resmgr_context_t *ctp, void *reserved, iofunc_ocb_t *ocb);

#include <sys/resmgr.h>
#include <sys/dispatch.h>
#endif
