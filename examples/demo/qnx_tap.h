/* qnx_tap.h — tiny TAP (Test Anything Protocol) framework for QNX.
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
