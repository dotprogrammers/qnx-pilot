/*
 * QNX guest regression: run against a live Sensor Actor. A short read may
 * return one sample at a time even when several are queued for this client.
 */
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>
#include <unistd.h>

#include "sensor_actor.h"

int main(void)
{
    sensor_sample_t one, next;
    const struct timespec wait = { .tv_sec = 0, .tv_nsec = 300000000 };
    int fd = open(SENSOR_DEVICE_PATH, O_RDONLY);
    if (fd == -1) {
        perror("open");
        return EXIT_FAILURE;
    }

    int result = EXIT_FAILURE;
    if (nanosleep(&wait, NULL) != 0) {
        perror("nanosleep");
        goto done;
    }
    if (read(fd, &one, 0) != 0 ||
        read(fd, &one, sizeof(one)) != (ssize_t)sizeof(one) ||
        read(fd, &next, sizeof(next)) != (ssize_t)sizeof(next) ||
        next.seq != one.seq + 1 || next.cycles < one.cycles) {
        fprintf(stderr, "E05 short-read regression failed\n");
        goto done;
    }
    printf("E05 short-read regression passed: seq %llu, %llu\n",
           (unsigned long long)one.seq, (unsigned long long)next.seq);
    result = EXIT_SUCCESS;

done:
    close(fd);
    return result;
}
