/* test_timer.c — QNX ClockTime / timer tests.
 *
 * On QNX (__QNX__, qcc) the real ClockTime(CLOCK_MONOTONIC) is used.
 * On the host (sim backend, gcc) clock_gettime(CLOCK_MONOTONIC) stands
 * in — the test name says so ("(sim)"), so a host run is never
 * mistaken for a QNX run. The third test is QNX-only and SKIPped on
 * the host with an explicit reason.
 */
#include <stdio.h>
#include <time.h>
#include "qnx_tap.h"

#ifdef __QNX__
#include <sys/neutrino.h>
#include <stdint.h>
#endif

static int monotonic_non_decreasing(void)
{
#ifdef __QNX__
    struct timespec t1, t2;
    if (ClockTime(CLOCK_MONOTONIC, &t1, NULL) == -1)
        return 0;
    if (ClockTime(CLOCK_MONOTONIC, &t2, NULL) == -1)
        return 0;
#else
    struct timespec t1, t2;
    if (clock_gettime(CLOCK_MONOTONIC, &t1) != 0)
        return 0;
    if (clock_gettime(CLOCK_MONOTONIC, &t2) != 0)
        return 0;
#endif
    return (t2.tv_sec > t1.tv_sec) ||
           (t2.tv_sec == t1.tv_sec && t2.tv_nsec >= t1.tv_nsec);
}

static int sleep_measurable(void)
{
    struct timespec before, after, req;
#ifdef __QNX__
    if (ClockTime(CLOCK_MONOTONIC, &before, NULL) == -1)
        return 0;
    req.tv_sec = 0;
    req.tv_nsec = 20 * 1000 * 1000; /* 20 ms */
    nanosleep(&req, NULL);
    if (ClockTime(CLOCK_MONOTONIC, &after, NULL) == -1)
        return 0;
#else
    if (clock_gettime(CLOCK_MONOTONIC, &before) != 0)
        return 0;
    req.tv_sec = 0;
    req.tv_nsec = 20 * 1000 * 1000; /* 20 ms */
    nanosleep(&req, NULL);
    if (clock_gettime(CLOCK_MONOTONIC, &after) != 0)
        return 0;
#endif
    long elapsed_ms = (after.tv_sec - before.tv_sec) * 1000 +
                      (after.tv_nsec - before.tv_nsec) / 1000000;
    return elapsed_ms >= 15; /* allow scheduling slack */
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
        struct timespec rt;
        tap_ok(ClockTime(CLOCK_REALTIME, &rt, NULL) == 0 &&
                   rt.tv_sec > 0,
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
