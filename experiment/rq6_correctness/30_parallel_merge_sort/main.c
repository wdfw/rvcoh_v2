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

static int input_value(int index)
{
    return (index * 37 + 11) % 101 + 1;
}

static void sort_partition(int id)
{
    for (int i = 0; i < 16; ++i) {
        int value = input_value(id * 16 + i), j = i;
        while (j > 0 && private_data[id][j - 1] > value) {
            private_data[id][j] = private_data[id][j - 1];
            --j;
        }
        private_data[id][j] = value;
    }
    for (int i = 0; i < 16; ++i)
        shared.data[id * 16 + i] = private_data[id][i];
    __atomic_fetch_or(&atomic_values[0], 1 << id, __ATOMIC_SEQ_CST);
    __atomic_fetch_add(&atomic_values[1], 1, __ATOMIC_SEQ_CST);
}

static void merge_ranges(int source, int start, int length, int target)
{
    int left = start, middle = start + length, right = middle;
    for (int out = start; out < start + length * 2; ++out) {
        if (left < middle && (right >= start + length * 2
                || shared.data[source + left] <= shared.data[source + right]))
            shared.data[target + out] = shared.data[source + left++];
        else
            shared.data[target + out] = shared.data[source + right++];
    }
    __atomic_fetch_add(&atomic_values[2], 1, __ATOMIC_SEQ_CST);
}

static void run_hart(int id)
{
    /* Prime every payload line before any writer starts. */
    for (int i = 0; i < 256; ++i)
        (void)shared.data[i];
    barrier(0);
    sort_partition(id);
    barrier(1);
    if (id == 0 || id == 2) {
        merge_ranges(0, id * 16, 16, 128);
        __atomic_fetch_and(&atomic_values[0], ~(3 << id), __ATOMIC_SEQ_CST);
    }
    barrier(2);
    if (id == 0 && atomic_read(&atomic_values[0]) == 0)
        merge_ranges(128, 0, 32, 0);
    barrier(3);
    int private_sum = 0, visible = 0, minimum = 2147483647, maximum = 0;
    int weighted = 0, inversions = 0;
    for (int i = 0; i < 16; ++i)
        private_sum += private_data[id][i];
    for (int i = 0; i < 64; ++i) {
        int value = shared.data[i];
        visible += value;
        if (value < minimum) minimum = value;
        if (value > maximum) maximum = value;
        weighted += (i + 1) * value;
        if (i > 0 && shared.data[i - 1] > value) ++inversions;
    }
    int r[8] = {private_sum, visible, minimum, maximum, weighted, inversions,
        atomic_read(&atomic_values[1]), atomic_read(&atomic_values[2])};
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

