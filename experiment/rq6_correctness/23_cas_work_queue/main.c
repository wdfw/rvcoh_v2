#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>

enum { HARTS = 3, RESULT_COLUMNS = 8 };

/* Ordinary shared payload, per-Hart scratch space, and atomic control/results.
 * No payload cache line is used for atomic synchronization. */
volatile struct { int data[256]; } shared = { .data = { 0 } };
volatile int private_data[HARTS][64];
volatile int atomic_values[64];
volatile int gates[64];
volatile int result[HARTS][RESULT_COLUMNS];
volatile int results_ready;

static int atomic_read(volatile int *value)
{
    return __atomic_fetch_add(value, 0, __ATOMIC_SEQ_CST);
}

static void atomic_store(volatile int *target, int value)
{
    __atomic_exchange_n(target, value, __ATOMIC_SEQ_CST);
}

/* Each phase has its own counter; no barrier reset can race the next arrival. */
static void barrier(int phase)
{
    __atomic_fetch_add(&gates[phase], 1, __ATOMIC_SEQ_CST);
    while (atomic_read(&gates[phase]) != HARTS) {}
}

static void publish(int id, const int values[RESULT_COLUMNS])
{
    for (int column = 0; column < RESULT_COLUMNS; ++column)
        atomic_store(&result[id][column], values[column]);
    __atomic_fetch_add(&results_ready, 1, __ATOMIC_SEQ_CST);
    if (id != 0)
        return;
    while (atomic_read(&results_ready) != HARTS) {}
    for (int hart = 0; hart < HARTS; ++hart) {
        int r[RESULT_COLUMNS];
        for (int column = 0; column < RESULT_COLUMNS; ++column)
            r[column] = atomic_read(&result[hart][column]);
        printf("h%d: %d %d %d %d %d %d %d %d\n", hart,
            r[0], r[1], r[2], r[3], r[4], r[5], r[6], r[7]);
    }
}

static int take_job(void)
{
    int current = atomic_read(&atomic_values[0]);
    while (current < 16) {
        int next = current + 1;
        if (__atomic_compare_exchange_n(&atomic_values[0], &current, next, 0,
                __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST))
            return current;
    }
    return -1;
}

static int job_value(int job)
{
    return (job + 1) * (job + 1) + 3;
}

static void run_hart(int id)
{
    /* Prime every payload line before any writer starts. */
    for (int i = 0; i < 256; ++i)
        (void)shared.data[i];
    barrier(0);
    int private_sum = 0;
    for (int i = 0; i < 64; ++i) {
        private_data[id][i] = (id + 1) * (i + 1);
        private_sum += private_data[id][i];
    }
    /* All workers attempt the same initial CAS: exactly one must succeed. */
    int expected = 0;
    int won = __atomic_compare_exchange_n(&atomic_values[5], &expected, id + 1, 0,
        __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST);
    __atomic_fetch_add(&atomic_values[6], won, __ATOMIC_SEQ_CST);
    __atomic_fetch_add(&atomic_values[7], !won, __ATOMIC_SEQ_CST);
    barrier(1);
    for (int job = take_job(); job >= 0; job = take_job()) {
        int value = job_value(job);
        shared.data[job * 4] = value;
        int old = __atomic_fetch_or(&atomic_values[3], 1 << job, __ATOMIC_SEQ_CST);
        if (old & (1 << job))
            __atomic_fetch_add(&atomic_values[4], 1, __ATOMIC_SEQ_CST);
        __atomic_fetch_add(&atomic_values[1], value, __ATOMIC_SEQ_CST);
        __atomic_fetch_add(&atomic_values[2], 1, __ATOMIC_SEQ_CST);
    }
    barrier(2);
    int visible_sum = 0, visible_mask = 0;
    for (int job = 0; job < 16; ++job) {
        int value = shared.data[job * 4];
        visible_sum += value;
        if (value == job_value(job))
            visible_mask |= 1 << job;
    }
    int failures = atomic_read(&atomic_values[4])
        + (atomic_read(&atomic_values[6]) != 1)
        + (atomic_read(&atomic_values[7]) != HARTS - 1);
    int r[8] = {private_sum, atomic_read(&atomic_values[1]),
        atomic_read(&atomic_values[2]), atomic_read(&atomic_values[0]),
        visible_sum, visible_mask, atomic_read(&atomic_values[3]), failures};
    publish(id, r);
}

static void *worker(void *argument)
{
    run_hart((int)(intptr_t)argument);
    return NULL;
}

int main(void)
{
    pthread_t threads[HARTS];
    for (int id = 0; id < HARTS; ++id) {
        if (pthread_create(&threads[id], NULL, worker, (void *)(intptr_t)id) != 0)
            exit(1);
    }
    for (int id = 0; id < HARTS; ++id) {
        if (pthread_join(threads[id], NULL) != 0)
            exit(1);
    }
    return 0;
}

