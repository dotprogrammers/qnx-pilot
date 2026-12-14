/* HOST STUB — not the QNX header. */
#ifndef HOST_STUB_SYS_SLOG2_H
#define HOST_STUB_SYS_SLOG2_H
#include <stdint.h>
#define SLOG2_MAX_BUFFERS 8
#define SLOG2_INFO 4
#define SLOG2_WARNING 3
#define SLOG2_ERROR 2
#define SLOG2_DEBUG1 6
typedef struct _slog2_buffer *slog2_buffer_t;
typedef struct { const char *buffer_name; int num_pages; } slog2_buffer_config_t;
typedef struct {
    int num_buffers;
    const char *buffer_set_name;
    uint8_t verbosity_level;
    slog2_buffer_config_t buffer_config[SLOG2_MAX_BUFFERS];
    uint32_t max_retries;
} slog2_buffer_set_config_t;
int slog2_register(slog2_buffer_set_config_t *config, slog2_buffer_t *handles, uint32_t flags);
int slog2c(slog2_buffer_t buffer, uint16_t code, uint8_t severity, const char *data);
#endif
