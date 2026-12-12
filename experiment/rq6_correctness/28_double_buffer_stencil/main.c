#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>

enum { HARTS = 4, RESULT_COLUMNS = 8 };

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


static void run_hart(int id)
{
    /* Prime every payload line before any writer starts. */
    for (int i = 0; i < 256; ++i)
        (void)shared.data[i];
    barrier(0);
    for (int i = id * 4; i < id * 4 + 4; ++i)
        shared.data[i] = i + 1;
    barrier(1);
    int history = 0, local_sum = 0;
    for (int round = 0; round < 8; ++round) {
        int source = (round % 2) * 32, target = ((round + 1) % 2) * 32;
        if (id == 0)
            atomic_store(&atomic_values[0], 0);
        barrier(2 + round * 2);
        local_sum = 0;
        for (int j = 0; j < 4; ++j) {
            int i = id * 4 + j;
            int value = (shared.data[source + (i + 15) % 16]
                + 2 * shared.data[source + i]
                + shared.data[source + (i + 1) % 16]) % 97;
            private_data[id][round * 4 + j] = value;
            shared.data[target + i] = private_data[id][round * 4 + j];
            local_sum += value;
            history += value;
        }
        __atomic_fetch_add(&atomic_values[0], local_sum, __ATOMIC_SEQ_CST);
        __atomic_fetch_add(&atomic_values[1], 4, __ATOMIC_SEQ_CST);
        barrier(3 + round * 2);
    }
    int visible = 0;
    for (int i = 0; i < 16; ++i)
        visible += shared.data[i];
    int r[8] = {local_sum, atomic_read(&atomic_values[0]), visible, history,
        private_data[id][28], private_data[id][31], 8, atomic_read(&atomic_values[1])};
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

