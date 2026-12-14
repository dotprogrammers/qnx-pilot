/*
 * HOST STUB — link-only placeholders for the QNX kernel calls and resource
 * manager library used by sensor_actor.c / sensor_client.c. Every function
 * fails with ENOSYS so that the host build proves the sources compile and link
 * against the stub headers; nothing here is executed by the tests.
 */
#include <errno.h>
#include <stddef.h>
#include <sys/dispatch.h>
#include <sys/iomsg.h>
#include <sys/neutrino.h>
#include <sys/resmgr.h>
#include <sys/slog2.h>

#define STUB(name, ret) \
    ret name(void) { errno = ENOSYS; return (ret)-1; }

int ChannelCreate(unsigned flags) { (void)flags; errno = ENOSYS; return -1; }
int ChannelDestroy(int chid) { (void)chid; errno = ENOSYS; return -1; }
int ConnectAttach(uint32_t r, pid_t pid, int chid, unsigned index, int flags)
{ (void)r; (void)pid; (void)chid; (void)index; (void)flags; errno = ENOSYS; return -1; }
int ConnectDetach(int coid) { (void)coid; errno = ENOSYS; return -1; }
int TimerCreate(clockid_t id, const struct sigevent *event) { (void)id; (void)event; errno = ENOSYS; return -1; }
int TimerSettime(int id, int flags, const struct _itimer *itime, struct _itimer *oitime)
{ (void)id; (void)flags; (void)itime; (void)oitime; errno = ENOSYS; return -1; }
int TimerDestroy(int id) { (void)id; errno = ENOSYS; return -1; }
int TimerTimeout(clockid_t id, uint32_t flags, const struct sigevent *notify, const uint64_t *ntime, uint64_t *otime)
{ (void)id; (void)flags; (void)notify; (void)ntime; (void)otime; errno = ENOSYS; return -1; }
int MsgReceivePulse(int chid, void *pulse, size_t bytes, struct _msg_info_stub *info)
{ (void)chid; (void)pulse; (void)bytes; (void)info; errno = ENOSYS; return -1; }
int MsgSendPulse(int coid, int priority, int code, int value)
{ (void)coid; (void)priority; (void)code; (void)value; errno = ENOSYS; return -1; }
long MsgSend(int coid, const void *smsg, size_t sbytes, void *rmsg, size_t rbytes)
{ (void)coid; (void)smsg; (void)sbytes; (void)rmsg; (void)rbytes; errno = ENOSYS; return -1; }
int MsgRegisterEvent(struct sigevent *event, int coid) { (void)event; (void)coid; errno = ENOSYS; return -1; }
uint64_t ClockCycles(void) { return 0; }
int ClockPeriod(clockid_t id, const struct _clockperiod *n, struct _clockperiod *o, int reserved)
{ (void)id; (void)n; (void)o; (void)reserved; errno = ENOSYS; return -1; }
int nanospin_ns(unsigned long nsec) { (void)nsec; return 0; }
int ionotify(int fd, int action, int flags, const struct sigevent *event)
{ (void)fd; (void)action; (void)flags; (void)event; errno = ENOSYS; return -1; }

void iofunc_attr_init(iofunc_attr_t *attr, mode_t mode, iofunc_attr_t *dattr, struct _client_info *info)
{ (void)attr; (void)mode; (void)dattr; (void)info; }
void iofunc_func_init(unsigned nconnect, resmgr_connect_funcs_t *connect, unsigned nio, resmgr_io_funcs_t *io)
{ (void)nconnect; (void)connect; (void)nio; (void)io; }
int iofunc_open(resmgr_context_t *ctp, io_open_t *msg, iofunc_attr_t *attr, iofunc_attr_t *dattr, struct _client_info *info)
{ (void)ctp; (void)msg; (void)attr; (void)dattr; (void)info; errno = ENOSYS; return -1; }
int iofunc_read_verify(resmgr_context_t *ctp, io_read_t *msg, iofunc_ocb_t *ocb, int *nonblock)
{ (void)ctp; (void)msg; (void)ocb; (void)nonblock; errno = ENOSYS; return -1; }
int iofunc_notify(resmgr_context_t *ctp, io_notify_t *msg, iofunc_notify_t *nop, int trig, const int *notifycounts, int *armed)
{ (void)ctp; (void)msg; (void)nop; (void)trig; (void)notifycounts; (void)armed; errno = ENOSYS; return -1; }
void iofunc_notify_trigger(iofunc_notify_t *nop, int count, int index) { (void)nop; (void)count; (void)index; }
void iofunc_notify_remove(resmgr_context_t *ctp, iofunc_notify_t *nop) { (void)ctp; (void)nop; }
int iofunc_close_ocb_default(resmgr_context_t *ctp, void *reserved, iofunc_ocb_t *ocb)
{ (void)ctp; (void)reserved; (void)ocb; errno = ENOSYS; return -1; }

int resmgr_attach(dispatch_t *dpp, resmgr_attr_t *attr, const char *path, int file_type, unsigned flags,
                          const resmgr_connect_funcs_t *connect_funcs, const resmgr_io_funcs_t *io_funcs, RESMGR_HANDLE_T *handle)
{ (void)dpp; (void)attr; (void)path; (void)file_type; (void)flags; (void)connect_funcs; (void)io_funcs; (void)handle; errno = ENOSYS; return -1; }
int resmgr_detach(dispatch_t *dpp, int id, unsigned flags) { (void)dpp; (void)id; (void)flags; return -1; }

dispatch_t *dispatch_create(void) { errno = ENOSYS; return NULL; }
int dispatch_destroy(dispatch_t *dpp) { (void)dpp; return -1; }
dispatch_context_t *dispatch_context_alloc(dispatch_t *dpp) { (void)dpp; errno = ENOSYS; return NULL; }
dispatch_context_t *dispatch_block(dispatch_context_t *ctp) { (void)ctp; errno = ENOSYS; return NULL; }
int dispatch_handler(dispatch_context_t *ctp) { (void)ctp; return -1; }
int message_attach(dispatch_t *dpp, message_attr_t *attr, int low, int high,
                   int (*func)(message_context_t *ctp, int type, unsigned flags, void *handle), void *handle)
{ (void)dpp; (void)attr; (void)low; (void)high; (void)func; (void)handle; errno = ENOSYS; return -1; }
int message_connect(dispatch_t *dpp, int flags) { (void)dpp; (void)flags; errno = ENOSYS; return -1; }

int slog2_register(slog2_buffer_set_config_t *config, slog2_buffer_t *handles, uint32_t flags)
{ (void)config; (void)handles; (void)flags; errno = ENOSYS; return -1; }
int slog2c(slog2_buffer_t buffer, uint16_t code, uint8_t severity, const char *data)
{ (void)buffer; (void)code; (void)severity; (void)data; return -1; }
