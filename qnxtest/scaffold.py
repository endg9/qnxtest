"""Project scaffolding for ``qnxtest init``.

All templates are embedded here so ``init`` works offline with no
network and no SDP. The generated project is a real QNX 8.0 test
project: real QNX message-passing / timer APIs under
``#ifdef __QNX__``, with honest host fallbacks for ``sim`` mode.
"""

import os

QNX_TAP_H = r"""/* qnx_tap.h — tiny TAP (Test Anything Protocol) framework for QNX.
 *
 * No dependencies, C89-friendly, stdlib only. A test binary prints:
 *     1..N
 *     ok 1 - test name
 *     not ok 2 - test name
 *     ok 3 - qnx-only test # SKIP requires QNX target
 * and exits 0 when nothing failed (skips do not fail the run).
 */
#ifndef QNX_TAP_H
#define QNX_TAP_H

#include <stdio.h>

static int _tap_planned = 0;
static int _tap_count = 0;
static int _tap_failed = 0;

static void tap_plan(int n)
{
    _tap_planned = n;
    printf("1..%d\n", n);
    fflush(stdout);
}

static void tap_ok(int cond, const char *name)
{
    _tap_count++;
    if (cond) {
        printf("ok %d - %s\n", _tap_count, name);
    } else {
        _tap_failed++;
        printf("not ok %d - %s\n", _tap_count, name);
    }
    fflush(stdout);
}

static void tap_skip(const char *name, const char *reason)
{
    _tap_count++;
    printf("ok %d - %s # SKIP %s\n", _tap_count, name, reason);
    fflush(stdout);
}

static void tap_diag(const char *msg)
{
    printf("# %s\n", msg);
    fflush(stdout);
}

/* Exit status for main(): 0 when nothing failed, 1 otherwise.
 * A run where every QNX-specific test was SKIPped still exits 0 —
 * a skip is an honest "not executed here", never a fake pass. */
static int tap_finish(void)
{
    if (_tap_count != _tap_planned) {
        printf("# WARNING: planned %d tests, ran %d\n",
               _tap_planned, _tap_count);
    }
    return _tap_failed ? 1 : 0;
}

#endif /* QNX_TAP_H */
"""

TEST_IPC_C = r"""/* test_ipc.c — QNX native message-passing tests.
 *
 * On a real QNX 8.0 target (__QNX__ defined, built with qcc) this
 * exercises the real kernel IPC: ChannelCreate / MsgSend / MsgReceive
 * / MsgReply / ChannelDestroy. On the host (sim backend, built with
 * gcc) the QNX-only tests are reported as TAP SKIP — clearly labelled,
 * never a fake pass. One pure-logic test (payload round-trip) runs on
 * both, because it does not need the kernel.
 *
 * NOTE: MsgSend() blocks the calling thread until the server replies,
 * so the receive side must run on a second thread — a single thread
 * that MsgSends to its own channel and then MsgReceives would
 * deadlock (nobody is left to receive). The server thread below does
 * MsgReceive/MsgReply while the main thread is blocked in MsgSend.
 * (pthread lives in QNX libc: no extra -l flag is needed with qcc.)
 */
#include <stdio.h>
#include <string.h>
#include "qnx_tap.h"

#ifdef __QNX__
#include <pthread.h>
#include <sys/neutrino.h>
#include <sys/netmgr.h>
#include <errno.h>
#endif

/* Payload shared with the server thread: a tiny request. */
struct ipc_msg {
    int id;
    char text[32];
};

/* Pure logic: encode a payload and decode it back. Runs everywhere. */
static int payload_roundtrip(void)
{
    struct ipc_msg out, in;
    memset(&out, 0, sizeof(out));
    out.id = 42;
    strcpy(out.text, "qnxtest");
    /* Simulate the wire: byte copy, as a channel would deliver. */
    memcpy(&in, &out, sizeof(in));
    return in.id == 42 && strcmp(in.text, "qnxtest") == 0;
}

#ifdef __QNX__
/* Server thread: receive one message on the channel, check it, and
 * reply with the same payload (echo). Runs while the main thread is
 * blocked in MsgSend. */
static int _server_chid;
static int _server_ok;

static void *ipc_server(void *arg)
{
    struct ipc_msg msg;
    int rcvid;
    (void)arg;
    rcvid = MsgReceive(_server_chid, &msg, sizeof(msg), NULL);
    if (rcvid == -1)
        return NULL;
    _server_ok = (msg.id == 7 && strcmp(msg.text, "ping") == 0);
    /* Reply even if the payload check failed: the client must not
     * stay blocked in MsgSend. */
    MsgReply(rcvid, EOK, &msg, sizeof(msg));
    return NULL;
}

/* Real QNX message passing: create a channel, send a message to our
 * own connection from the main thread, receive + reply it on the
 * server thread, and destroy the channel. Each step is reported
 * honestly — no hardcoded passes. Results are left in the
 * _create_ok / _roundtrip_ok / _destroy_ok flags for main(). */
static int _create_ok;
static int _roundtrip_ok;
static int _destroy_ok;

static void channel_roundtrip(void)
{
    int chid, coid;
    pthread_t server;
    struct ipc_msg msg, reply;

    _create_ok = 0;
    _roundtrip_ok = 0;
    _destroy_ok = 0;

    chid = ChannelCreate(0);
    if (chid == -1)
        return;
    _create_ok = 1;

    coid = ConnectAttach(ND_LOCAL_NODE, 0, chid, _NTO_SIDE_CHANNEL, 0);
    if (coid == -1) {
        ChannelDestroy(chid);
        return;
    }
    _server_chid = chid;
    _server_ok = 0;
    if (pthread_create(&server, NULL, ipc_server, NULL) != 0) {
        ConnectDetach(coid);
        ChannelDestroy(chid);
        return;
    }
    memset(&msg, 0, sizeof(msg));
    msg.id = 7;
    strcpy(msg.text, "ping");
    memset(&reply, 0, sizeof(reply));
    if (MsgSend(coid, &msg, sizeof(msg), &reply, sizeof(reply)) == -1) {
        /* No message was queued, so the server is still blocked in
         * MsgReceive: cancel it (a cancellation point) before
         * joining, instead of hanging here. */
        pthread_cancel(server);
        pthread_join(server, NULL);
        ConnectDetach(coid);
        ChannelDestroy(chid);
        return;
    }
    pthread_join(server, NULL);
    _roundtrip_ok = _server_ok &&
        reply.id == 7 && strcmp(reply.text, "ping") == 0;
    ConnectDetach(coid);
    _destroy_ok = (ChannelDestroy(chid) == 0);
}
#endif /* __QNX__ */

int main(void)
{
    tap_plan(4);
    tap_ok(payload_roundtrip(),
           "ipc payload encode/decode round-trip");
#ifdef __QNX__
    tap_diag("running on QNX: real ChannelCreate/MsgSend path");
    channel_roundtrip();
    tap_ok(_create_ok, "ChannelCreate succeeds");
    tap_ok(_roundtrip_ok,
           "MsgSend/MsgReceive/MsgReply round-trip on own channel");
    tap_ok(_destroy_ok, "ChannelDestroy succeeds");
#else
    tap_diag("host build (sim): QNX kernel IPC not available here");
    tap_skip("ChannelCreate succeeds",
             "requires QNX target (ChannelCreate)");
    tap_skip("MsgSend/MsgReceive/MsgReply round-trip on own channel",
             "requires QNX target (MsgSend/MsgReceive/MsgReply)");
    tap_skip("ChannelDestroy succeeds",
             "requires QNX target (ChannelDestroy)");
#endif
    return tap_finish();
}
"""

TEST_TIMER_C = r"""/* test_timer.c — QNX ClockTime / timer tests.
 *
 * On QNX (__QNX__, qcc) the real QNX-native ClockTime() is used.
 * ClockTime() is NOT clock_gettime(): its signature is
 *   int ClockTime(clockid_t id, const uint64_t *new, uint64_t *old);
 * i.e. it reads/writes the clock as a raw nanosecond count, not a
 * struct timespec. (An earlier version passed a struct timespec*
 * here and failed spuriously on the target.) To read the clock,
 * pass NULL as `new` and a uint64_t* as `old`.
 * On the host (sim backend, gcc) clock_gettime(CLOCK_MONOTONIC)
 * stands in — the test name says so ("(sim)"), so a host run is
 * never mistaken for a QNX run. The third test is QNX-only and
 * SKIPped on the host with an explicit reason.
 */
#include <stdio.h>
#include <time.h>
#include "qnx_tap.h"

#ifdef __QNX__
#include <sys/neutrino.h>
#include <stdint.h>
#endif

/* Nanoseconds in 15 ms — the sleep test allows scheduling slack. */
#define SLEEP_MIN_NS (15ULL * 1000ULL * 1000ULL)
/* 1e15 ns ~ 11.5 days after the epoch: a wall clock above this is a
 * sane real time, well below the real epoch (~1.8e18 ns). */
#define SANE_WALL_NS (1000000000000000ULL)

static int monotonic_non_decreasing(void)
{
#ifdef __QNX__
    uint64_t t1, t2;
    if (ClockTime(CLOCK_MONOTONIC, NULL, &t1) == -1)
        return 0;
    if (ClockTime(CLOCK_MONOTONIC, NULL, &t2) == -1)
        return 0;
    return t2 >= t1;
#else
    struct timespec t1, t2;
    if (clock_gettime(CLOCK_MONOTONIC, &t1) != 0)
        return 0;
    if (clock_gettime(CLOCK_MONOTONIC, &t2) != 0)
        return 0;
    return (t2.tv_sec > t1.tv_sec) ||
           (t2.tv_sec == t1.tv_sec && t2.tv_nsec >= t1.tv_nsec);
#endif
}

static int sleep_measurable(void)
{
#ifdef __QNX__
    uint64_t before, after;
    struct timespec req;
    if (ClockTime(CLOCK_MONOTONIC, NULL, &before) == -1)
        return 0;
    req.tv_sec = 0;
    req.tv_nsec = 20 * 1000 * 1000; /* 20 ms */
    nanosleep(&req, NULL);
    if (ClockTime(CLOCK_MONOTONIC, NULL, &after) == -1)
        return 0;
    return (after - before) >= SLEEP_MIN_NS;
#else
    struct timespec before, after, req;
    if (clock_gettime(CLOCK_MONOTONIC, &before) != 0)
        return 0;
    req.tv_sec = 0;
    req.tv_nsec = 20 * 1000 * 1000; /* 20 ms */
    nanosleep(&req, NULL);
    if (clock_gettime(CLOCK_MONOTONIC, &after) != 0)
        return 0;
    long elapsed_ms = (after.tv_sec - before.tv_sec) * 1000 +
                      (after.tv_nsec - before.tv_nsec) / 1000000;
    return elapsed_ms >= 15; /* allow scheduling slack */
#endif
}

int main(void)
{
    tap_plan(3);
#ifdef __QNX__
    tap_diag("running on QNX: real ClockTime(CLOCK_MONOTONIC)");
    tap_ok(monotonic_non_decreasing(),
           "ClockTime(CLOCK_MONOTONIC) is non-decreasing");
    tap_ok(sleep_measurable(),
           "20 ms nanosleep measures >= 15 ms via ClockTime");
    {
        uint64_t rt;
        tap_ok(ClockTime(CLOCK_REALTIME, NULL, &rt) == 0 &&
                   rt > SANE_WALL_NS,
               "ClockTime(CLOCK_REALTIME) returns a sane wall time");
    }
#else
    tap_diag("host build (sim): clock_gettime stands in for ClockTime");
    tap_ok(monotonic_non_decreasing(),
           "monotonic clock is non-decreasing (sim: clock_gettime "
           "stands in for ClockTime)");
    tap_ok(sleep_measurable(),
           "20 ms nanosleep measures >= 15 ms (sim: clock_gettime "
           "stands in for ClockTime)");
    tap_skip("ClockTime(CLOCK_REALTIME) returns a sane wall time",
             "requires QNX target (ClockTime)");
#endif
    return tap_finish();
}
"""

MAKEFILE_TMPL = """# Makefile for {name} — QNX 8.0 test project (qnxtest).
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
\t$(QCC) $(QCCFLAGS) -o $@ tests/test_ipc.c

test_timer: tests/test_timer.c qnx_tap.h
\t$(QCC) $(QCCFLAGS) -o $@ tests/test_timer.c

sim: $(BINARIES:%=build-sim/%)

build-sim/test_ipc: tests/test_ipc.c qnx_tap.h
\tmkdir -p build-sim
\t$(CC_HOST) $(CFLAGS_HOST) -o $@ tests/test_ipc.c

build-sim/test_timer: tests/test_timer.c qnx_tap.h
\tmkdir -p build-sim
\t$(CC_HOST) $(CFLAGS_HOST) -o $@ tests/test_timer.c

clean:
\trm -rf $(BINARIES) build-sim build-qnx

.PHONY: all sim clean
"""

BUILDFILE_TMPL = """# {name}.build — QNX 8.0 mkifs buildfile (x86_64, QEMU).
# Used by `qnxtest run --backend qemu` via mkifs.
# Boot file is `multiboot` (not `bios`): QEMU boots the image with
# `-kernel`, which needs a multiboot-capable image; `bios` is for
# booting real BIOS hardware.
# -D8250.0x3f8.115200 routes the console to COM1 (serial) so the
# test output appears on QEMU's serial console (`-serial mon:stdio`);
# without it the output goes to the VGA console, which the harness
# cannot read.
# Boot order matters and is checked by `qnxtest check`:
# startup-* first, procnto last in .bootstrap.
# Kernel name: procnto-smp-instr is the variant shipped by the
# SDP 8.0 base install; if your install ships procnto-smp instead,
# use that name here.

[image=0x100000]
[virtual=x86_64,multiboot +compress] .bootstrap = {{
    startup-x86 -v -D8250.0x3f8.115200
    PATH=/proc/boot:/bin:/usr/bin LD_LIBRARY_PATH=/proc/boot:/lib:/usr/lib:/lib/dll procnto-smp-instr -v
}}

[+script] .script = {{
    devc-pty &
    waitfor /dev/pty 5
    # Run the qnxtest suite; TAP output goes to the serial console.
    test_ipc
    test_timer
    [+session] sh
}}

# The dynamic linker is a real file (not a symlink to libc):
# binaries request /usr/lib/ldqnx-64.so.2 as their interpreter.
/usr/lib/ldqnx-64.so.2 = ldqnx-64.so.2
libc.so
libm.so
libgcc_s.so.1

# Console / shell used by the boot script.
devc-pty
sh

# Test binaries (must match the Makefile targets and qnxtest.toml).
test_ipc = test_ipc
test_timer = test_timer
"""

TOML_TMPL = """# qnxtest.toml — project configuration for qnxtest.
[project]
name = "{name}"
qnx_version = "8.0"
target = "x86_64"

[tests]
binaries = ["test_ipc", "test_timer"]

[run]
backend = "sim"
timeout = 60
"""

SECPOL_TMPL = """# {name}.secpol — minimal QNX security policy (secpol) for the tests.
# Format: "<binary> <capability> ..." — checked by `qnxtest check`.
# The test binaries only need to run; they request no extra abilities.
test_ipc run
test_timer run
"""

PROJECT_README_TMPL = """# {name}

QNX 8.0 test project, created by `qnxtest init {name}`.

## Layout

- `tests/test_ipc.c` — QNX native message passing
  (ChannelCreate / MsgSend / MsgReceive / MsgReply / ChannelDestroy).
- `tests/test_timer.c` — ClockTime / timer tests.
- `qnx_tap.h` — tiny dependency-free TAP framework.
- `Makefile` — `make` (qcc, QNX target) or `make sim` (gcc, host).
- `{name}.build` — mkifs buildfile for the QEMU image.
- `{name}.secpol` — minimal security policy.
- `qnxtest.toml` — qnxtest configuration.

## Commands (run from the repository root)

```sh
python3 -m qnxtest check {name}              # static checks, offline, no SDP needed
python3 -m qnxtest run --backend sim {name}  # host simulation (gcc, no SDP needed)
python3 -m qnxtest run --backend qemu {name} # real QNX 8.0 target in QEMU (needs SDP)
```

On the host, QNX-only tests are reported as TAP `SKIP` — never a
fake pass. On the real target they run for real.
"""


def scaffold_project(dest_dir, name):
    """Create the scaffold in ``dest_dir``. Returns list of files."""
    os.makedirs(os.path.join(dest_dir, "tests"), exist_ok=True)
    files = {
        "qnx_tap.h": QNX_TAP_H,
        os.path.join("tests", "test_ipc.c"): TEST_IPC_C,
        os.path.join("tests", "test_timer.c"): TEST_TIMER_C,
        "Makefile": MAKEFILE_TMPL.format(name=name),
        "%s.build" % name: BUILDFILE_TMPL.format(name=name),
        "qnxtest.toml": TOML_TMPL.format(name=name),
        "%s.secpol" % name: SECPOL_TMPL.format(name=name),
        "README.md": PROJECT_README_TMPL.format(name=name),
    }
    written = []
    for rel, content in files.items():
        path = os.path.join(dest_dir, rel)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(content)
        written.append(rel)
    return written
