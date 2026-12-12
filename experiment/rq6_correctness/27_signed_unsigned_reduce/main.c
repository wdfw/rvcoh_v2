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

static void signed_extreme(int slot, int value, int minimum)
{
    int old = atomic_read(&atomic_values[slot]);
    while ((minimum ? value < old : value > old)
            && !__atomic_compare_exchange_n(&atomic_values[slot], &old, value, 0,
                __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST)) {}
}

static void unsigned_extreme(int slot, unsigned value, int minimum)
{
    volatile unsigned *target = (volatile unsigned *)&atomic_values[slot];
    unsigned old = __atomic_fetch_add(target, 0u, __ATOMIC_SEQ_CST);
    while ((minimum ? value < old : value > old)
            && !__atomic_compare_exchange_n(target, &old, value, 0,
                __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST)) {}
}

static int sample_value(int id, int index)
{
    const int boundaries[4] = {-1, 0, -128, 127};
    return index < 4 ? boundaries[index] : (index * 37 + id * 19) % 257 - 128;
}

static void run_hart(int id)
{
    /* Prime every payload line before any writer starts. */
    for (int i = 0; i < 256; ++i)
        (void)shared.data[i];
    barrier(0);
    if (id == 0) {
        atomic_store(&atomic_values[0], 2147483647);
        atomic_store(&atomic_values[1], -2147483647 - 1);
        atomic_store(&atomic_values[2], -1);
    }
    barrier(1);
    int checksum = 0;
    for (int i = 0; i < 64; ++i) {
        int value = sample_value(id, i);
        private_data[id][i] = value;
        checksum += private_data[id][i];
        signed_extreme(0, value, 1);
        signed_extreme(1, value, 0);
        unsigned_extreme(2, (unsigned)value, 1);
        unsigned_extreme(3, (unsigned)value, 0);
        __atomic_fetch_xor(&atomic_values[4], value, __ATOMIC_SEQ_CST);
        __atomic_fetch_add(&atomic_values[5], value, __ATOMIC_SEQ_CST);
    }
    shared.data[id * 16] = checksum;
    barrier(2);
    int visible = 0;
    for (int hart = 0; hart < HARTS; ++hart)
        visible += shared.data[hart * 16];
    int r[8] = {checksum, atomic_read(&atomic_values[0]), atomic_read(&atomic_values[1]),
        atomic_read(&atomic_values[2]), atomic_read(&atomic_values[3]),
        atomic_read(&atomic_values[4]), visible, atomic_read(&atomic_values[5])};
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

