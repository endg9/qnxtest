# Makefile for demo — QNX 8.0 test project (qnxtest).
#
# QNX target build (needs the QNX SDP 8.0, qcc on PATH):
#     make            # builds test_ipc, test_timer with qcc
# Host simulation build (no SDP needed, gcc only):
#     make sim        # builds into ./build-sim/
#
# The .build file (mkifs) lists the same binaries; keep them in sync —
# `qnxtest check` verifies Makefile <-> .build consistency.

QCC ?= qcc
QCCFLAGS ?= -V gcc_ntox86_64 -O2 -Wall -I.
CC_HOST ?= gcc
CFLAGS_HOST ?= -O2 -Wall -Wextra -I.

BINARIES = test_ipc test_timer
SRCS = tests/test_ipc.c tests/test_timer.c

all: $(BINARIES)

test_ipc: tests/test_ipc.c qnx_tap.h
	$(QCC) $(QCCFLAGS) -o $@ tests/test_ipc.c

test_timer: tests/test_timer.c qnx_tap.h
	$(QCC) $(QCCFLAGS) -o $@ tests/test_timer.c

sim: $(BINARIES:%=build-sim/%)

build-sim/test_ipc: tests/test_ipc.c qnx_tap.h
	mkdir -p build-sim
	$(CC_HOST) $(CFLAGS_HOST) -o $@ tests/test_ipc.c

build-sim/test_timer: tests/test_timer.c qnx_tap.h
	mkdir -p build-sim
	$(CC_HOST) $(CFLAGS_HOST) -o $@ tests/test_timer.c

clean:
	rm -rf $(BINARIES) build-sim build-qnx

.PHONY: all sim clean
