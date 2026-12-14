#define _QNX_SOURCE 1

#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include <sys/neutrino.h>
#include <sys/syspage.h>

static const int upper_us[] = {1, 5, 10, 25, 50, 100, 250, 500};
#define FINITE_BINS (sizeof(upper_us) / sizeof(upper_us[0]))

static int parse_range(const char *text, long low, long high, long *result)
{
    char *end;
    errno = 0;
    const long value = strtol(text, &end, 10);
    if (errno || end == text || *end || value < low || value > high) {
        return -1;
    }
    *result = value;
    return 0;
}

static int compare_offsets(const void *left, const void *right)
{
    const double a = *(const double *)left;
    const double b = *(const double *)right;
    return (a > b) - (a < b);
}

static double percentile(const double *sorted_offsets, size_t count, unsigned int percent)
{
    return sorted_offsets[(count * percent + 99) / 100 - 1];
}

int main(int argc, char **argv)
{
    long samples = 1000;
    long period_us = 1000;
    if (argc > 3 || (argc > 1 && parse_range(argv[1], 1, 10000, &samples)) ||
        (argc > 2 && parse_range(argv[2], 100, 10000, &period_us))) {
        fprintf(stderr, "usage: %s [samples:1-10000] [period_us:100-10000]\n", argv[0]);
        return EXIT_FAILURE;
    }

    const uint64_t cycles_per_sec = SYSPAGE_ENTRY(qtime)->cycles_per_sec;
    if (!cycles_per_sec) {
        fputs("QNX system page reports a zero ClockCycles frequency\n", stderr);
        return EXIT_FAILURE;
    }

    double *offsets = malloc((size_t)samples * sizeof(*offsets));
    if (offsets == NULL) {
        perror("malloc");
        return EXIT_FAILURE;
    }
    struct timespec deadline;
    if (clock_gettime(CLOCK_MONOTONIC, &deadline) == -1) {
        perror("clock_gettime");
        free(offsets);
        return EXIT_FAILURE;
    }
    uint64_t previous = ClockCycles();
    unsigned int counts[FINITE_BINS + 1] = {0};
    double total = 0.0;

    for (long sample = 0; sample < samples; ++sample) {
        deadline.tv_nsec += period_us * 1000L;
        if (deadline.tv_nsec >= 1000000000L) {
            deadline.tv_nsec -= 1000000000L;
            ++deadline.tv_sec;
        }
        int status;
        do {
            status = clock_nanosleep(CLOCK_MONOTONIC, TIMER_ABSTIME, &deadline, NULL);
        } while (status == EINTR);
        if (status != 0) {
            fprintf(stderr, "clock_nanosleep: %s\n", strerror(status));
            free(offsets);
            return EXIT_FAILURE;
        }

        const uint64_t now = ClockCycles();
        const double interval_us = (double)(now - previous) * 1000000.0 / cycles_per_sec;
        previous = now;
        const double error = interval_us - (double)period_us;
        const double jitter = error < 0.0 ? -error : error;
        offsets[sample] = jitter;
        total += jitter;

        size_t bin = 0;
        while (bin < FINITE_BINS && jitter >= upper_us[bin]) {
            ++bin;
        }
        ++counts[bin];
    }

    const size_t count = (size_t)samples;
    qsort(offsets, count, sizeof(*offsets), compare_offsets);
    printf("QNX_PILOT_LATENCY {\"samples\":%ld,\"period_us\":%ld,"
           "\"min_us\":%.3f,\"mean_us\":%.3f,\"p50_us\":%.3f,\"p90_us\":%.3f,"
           "\"p99_us\":%.3f,\"max_us\":%.3f,\"histogram\":[",
           samples, period_us, offsets[0], total / samples,
           percentile(offsets, count, 50), percentile(offsets, count, 90),
           percentile(offsets, count, 99), offsets[count - 1]);
    for (size_t bin = 0; bin < FINITE_BINS; ++bin) {
        printf("{\"upper_us\":%d,\"count\":%u},", upper_us[bin], counts[bin]);
    }
    printf("{\"upper_us\":null,\"count\":%u}]}\n", counts[FINITE_BINS]);
    free(offsets);
    return EXIT_SUCCESS;
}
