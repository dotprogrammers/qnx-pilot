# Sensor Actor — QNX 8.0 resource manager + 1 kHz sampling loop + client
#
# QNX target (needs the QNX SDP 8.0 environment, e.g. `source qnxsdp-env.sh`):
#   make qnx              -> sensor_actor, sensor_client (x86_64 via qcc -V gcc_ntox86_64)
#   make qnx CPU=armle-v8 -> same for an AArch64 target
#
# Host (macOS/Linux) — unit tests of the sampling/statistics logic with a POSIX
# stand-in for the QNX kernel calls, plus a compile/link check of the QNX
# sources against stub headers:
#   make test             -> builds and runs tests/test_core and tests/test_loop
#   make host             -> everything above + build/sensor_actor.host (link check)

QNX_HOST  ?= /opt/qnx          # QNX SDP installation (QNX_HOST)
QNX_TARGET?= /opt/qnx/target/qnx8   # QNX_TARGET
CPU       ?= x86_64
CC_QNX    ?= qcc
CC_HOST   ?= cc

CFLAGS_COMMON = -std=gnu11 -Wall -Wextra -Werror -O2 -Iinclude
CFLAGS_HOST   = $(CFLAGS_COMMON) -g -Isrc -isystem host_stub/include

QNX_LDFLAGS = -lslog2 -lm
QNX_CFLAGS  = $(CFLAGS_COMMON) -V gcc_nto$(CPU)

CORE_SRC = src/sensor_core.c src/sensor_rtic.c
QNX_SRC  = src/qnx/sensor_platform_qnx.c
HOST_PLAT= host_stub/sensor_platform_host.c
SHIM     = host_stub/qnx_shim.c

.PHONY: all qnx host test clean
all: qnx

qnx: sensor_actor sensor_client

sensor_actor: src/sensor_actor.c $(CORE_SRC) $(QNX_SRC) include/sensor_actor.h src/sensor_core.h src/sensor_rtic.h src/sensor_platform.h
	$(CC_QNX) $(QNX_CFLAGS) -o $@ src/sensor_actor.c $(CORE_SRC) $(QNX_SRC) $(QNX_LDFLAGS)

sensor_client: src/sensor_client.c src/sensor_core.c $(QNX_SRC) include/sensor_actor.h
	$(CC_QNX) $(QNX_CFLAGS) -o $@ src/sensor_client.c src/sensor_core.c $(QNX_SRC) $(QNX_LDFLAGS)

# ---- host -----------------------------------------------------------------
build:
	mkdir -p build

build/test_core: tests/test_core.c $(CORE_SRC) $(HOST_PLAT) | build
	$(CC_HOST) $(CFLAGS_HOST) -o $@ tests/test_core.c $(CORE_SRC) $(HOST_PLAT) -lpthread -lm

build/test_loop: tests/test_loop.c $(CORE_SRC) $(HOST_PLAT) | build
	$(CC_HOST) $(CFLAGS_HOST) -o $@ tests/test_loop.c $(CORE_SRC) $(HOST_PLAT) -lpthread -lm

# Compile/link check of the real QNX sources against the stub headers.
build/sensor_actor.host: src/sensor_actor.c $(CORE_SRC) $(HOST_PLAT) $(SHIM) | build
	$(CC_HOST) $(CFLAGS_HOST) -o $@ src/sensor_actor.c $(CORE_SRC) $(HOST_PLAT) $(SHIM) -lpthread -lm

build/sensor_client.host: src/sensor_client.c src/sensor_core.c $(HOST_PLAT) $(SHIM) | build
	$(CC_HOST) $(CFLAGS_HOST) -o $@ src/sensor_client.c src/sensor_core.c $(HOST_PLAT) $(SHIM) -lpthread -lm

host: build/test_core build/test_loop build/sensor_actor.host build/sensor_client.host

test: build/test_core build/test_loop
	./build/test_core
	./build/test_loop

clean:
	rm -rf build sensor_actor sensor_client
