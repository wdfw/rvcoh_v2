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

static int item_value(int index)
{
    return (index + 1) * (index + 3);
}

static void produce(void)
{
    for (int item = 0; item < 24; ++item) {
        int slot = item % 8;
        while (atomic_read(&atomic_values[slot]) != item) {}
        shared.data[slot * 4] = item_value(item);
        __atomic_fetch_add(&atomic_values[11], item_value(item), __ATOMIC_SEQ_CST);
        __atomic_fetch_add(&atomic_values[8], 1, __ATOMIC_SEQ_CST);
        atomic_store(&atomic_values[slot], item + 1);
    }
}

static void consume(void)
{
    for (int item = 0; item < 24; ++item) {
        int slot = item % 8;
        while (atomic_read(&atomic_values[slot]) != item + 1) {}
        int value = shared.data[slot * 4];
        __atomic_fetch_add(&atomic_values[10], value, __ATOMIC_SEQ_CST);
        __atomic_fetch_add(&atomic_values[9], 1, __ATOMIC_SEQ_CST);
        atomic_store(&atomic_values[slot], item + 8);
    }
}

static void run_hart(int id)
{
    /* Prime every payload line before any writer starts. */
    for (int i = 0; i < 256; ++i)
        (void)shared.data[i];
    barrier(0);
    if (id == 0) {
        for (int slot = 0; slot < 8; ++slot)
            atomic_store(&atomic_values[slot], slot);
    }
    barrier(1);
    int private_sum = 0;
    for (int i = 0; i < 64; ++i) {
        private_data[id][i] = (i + id + 1) * (i % 5 + 1);
        private_sum += private_data[id][i];
    }
    if (id == 0)
        produce();
    else if (id == 1)
        consume();
    else {
        while (atomic_read(&atomic_values[9]) != 24) {}
    }
    barrier(2);
    int visible = 0;
    for (int slot = 0; slot < 8; ++slot)
        visible += shared.data[slot * 4];
    int r[8] = {private_sum, atomic_read(&atomic_values[8]),
        atomic_read(&atomic_values[9]), atomic_read(&atomic_values[10]),
        visible, shared.data[0], shared.data[28], atomic_read(&atomic_values[11])};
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

