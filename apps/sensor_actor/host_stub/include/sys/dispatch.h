/* HOST STUB — not the QNX header. */
#ifndef HOST_STUB_SYS_DISPATCH_H
#define HOST_STUB_SYS_DISPATCH_H
#include <sys/iofunc.h>

typedef struct _dispatch dispatch_t;
typedef resmgr_context_t dispatch_context_t;
typedef resmgr_context_t message_context_t;

#define MSG_FLAG_TYPE_PULSE 0x00000001

typedef struct _message_attr {
    unsigned flags;
    unsigned nparts_max;
    size_t msg_max_size;
} message_attr_t;

dispatch_t *dispatch_create(void);
int dispatch_destroy(dispatch_t *dpp);
dispatch_context_t *dispatch_context_alloc(dispatch_t *dpp);
dispatch_context_t *dispatch_block(dispatch_context_t *ctp);
int dispatch_handler(dispatch_context_t *ctp);
int message_attach(dispatch_t *dpp, message_attr_t *attr, int low, int high,
                   int (*func)(message_context_t *ctp, int type, unsigned flags, void *handle),
                   void *handle);
int message_connect(dispatch_t *dpp, int flags);
#endif
