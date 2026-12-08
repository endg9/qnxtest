/* test_timer.c — QNX ClockTime / timer tests.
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
