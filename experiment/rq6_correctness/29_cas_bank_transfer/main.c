#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>

enum { HARTS = 3, RESULT_COLUMNS = 8 };

/* Ordinary shared payload, per-Hart scratch space, and atomic control/results.
 * No payload cache line is used for atomic synchronization. */
volatile struct { int data[256]; } shared = { .data = { [0] = 100, [16] = 110, [32] = 120 } };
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

static void lock_account(int account, int id)
{
    int expected = 0;
    while (!__atomic_compare_exchange_n(&atomic_values[account], &expected, id + 1,
            0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST))
        expected = 0;
}

static void transfer(int id)
{
    int recipient = (id + 1) % HARTS;
    int first = id < recipient ? id : recipient;
    int second = id > recipient ? id : recipient;
    lock_account(first, id);
    lock_account(second, id);
    /* A failed CAS must return the current value without changing the lock. */
    int expected = -1;
    int changed = __atomic_compare_exchange_n(&atomic_values[first], &expected, 0,
        0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST);
    if (!changed && expected == id + 1)
        __atomic_fetch_add(&atomic_values[5], 1, __ATOMIC_SEQ_CST);
    shared.data[id * 16] -= id + 1;
    shared.data[recipient * 16] += id + 1;
    __atomic_fetch_add(&atomic_values[3], 1, __ATOMIC_SEQ_CST);
    __atomic_fetch_add(&atomic_values[4], id + 1, __ATOMIC_SEQ_CST);
    atomic_store(&atomic_values[second], 0);
    atomic_store(&atomic_values[first], 0);
}

static void run_hart(int id)
{
    /* Prime every payload line before any writer starts. */
    for (int i = 0; i < 256; ++i)
        (void)shared.data[i];
    barrier(0);
    private_data[id][0] = 1000 + id * 100;
    for (int round = 0; round < 8; ++round) {
        transfer(id);
        private_data[id][0] -= id + 1;
        private_data[id][round + 1] = private_data[id][0];
    }
    barrier(1);
    int a = shared.data[0], b = shared.data[16], c = shared.data[32];
    int r[8] = {private_data[id][0], a, b, c, a + 2 * b + 3 * c,
        atomic_read(&atomic_values[3]), atomic_read(&atomic_values[4]),
        atomic_read(&atomic_values[5])};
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

