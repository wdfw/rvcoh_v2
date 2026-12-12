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

static const int edges[8] = {6, 24, 40, 64, 192, 128, 129, 1};

static int count_bits(unsigned value)
{
    int count = 0;
    for (; value; value >>= 1)
        count += value & 1;
    return count;
}

static void run_hart(int id)
{
    /* Prime every payload line before any writer starts. */
    for (int i = 0; i < 256; ++i)
        (void)shared.data[i];
    barrier(0);
    if (id == 0) {
        atomic_store(&atomic_values[0], 1);
        atomic_store(&atomic_values[1], 1);
        atomic_store(&atomic_values[3], 255);
    }
    barrier(1);
    int processed = 0, edge_count = 0, private_sum = 0;
    for (int round = 0; round < 8; ++round) {
        int frontier = atomic_read(&atomic_values[0]);
        int neighbors = 0, own = 0;
        for (int vertex = id; vertex < 8; vertex += HARTS) {
            private_data[id][vertex] = edges[vertex];
            if (frontier & (1 << vertex)) {
                neighbors |= private_data[id][vertex];
                own |= 1 << vertex;
                edge_count += count_bits(edges[vertex]);
                private_sum += edges[vertex];
            }
        }
        processed |= own;
        shared.data[id * 16] = processed;
        __atomic_fetch_or(&atomic_values[2], neighbors, __ATOMIC_SEQ_CST);
        __atomic_fetch_and(&atomic_values[3], ~own, __ATOMIC_SEQ_CST);
        __atomic_fetch_xor(&atomic_values[4], neighbors, __ATOMIC_SEQ_CST);
        barrier(2 + round * 2);
        if (id == 0) {
            int next = __atomic_exchange_n(&atomic_values[2], 0, __ATOMIC_SEQ_CST);
            int visited = __atomic_fetch_or(&atomic_values[1], next, __ATOMIC_SEQ_CST);
            atomic_store(&atomic_values[0], next & ~visited);
        }
        barrier(3 + round * 2);
    }
    int visible = 0;
    for (int hart = 0; hart < HARTS; ++hart)
        visible |= shared.data[hart * 16];
    int r[8] = {private_sum, count_bits(processed), atomic_read(&atomic_values[1]),
        atomic_read(&atomic_values[3]), atomic_read(&atomic_values[4]),
        visible, 8, edge_count};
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

