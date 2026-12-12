#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdio.h>

enum { HARTS = 2 };

/* Test data and atomic control/results occupy distinct cache lines.
 * The data array also supplies the eviction case's streaming working set. */
volatile struct {
    int data[256];
    int gate[4];
    int result[HARTS][2];
    int finished;
} shared = { .data = { [0] = 7, [1] = 11, [16] = 31 } };

static int atomic_read(volatile int *value)
{
    return __atomic_fetch_add(value, 0, __ATOMIC_SEQ_CST);
}

static void wait_for(int gate, int value)
{
    while (atomic_read(&shared.gate[gate]) != value) {}
}

static void advance(int gate)
{
    __atomic_fetch_add(&shared.gate[gate], 1, __ATOMIC_SEQ_CST);
}

static void publish(int id, int before, int after)
{
    __atomic_exchange_n(&shared.result[id][0], before, __ATOMIC_SEQ_CST);
    __atomic_exchange_n(&shared.result[id][1], after, __ATOMIC_SEQ_CST);
    __atomic_fetch_add(&shared.finished, 1, __ATOMIC_SEQ_CST);
    if (id != 0)
        return;
    while (atomic_read(&shared.finished) != HARTS) {}
    for (int hart = 0; hart < HARTS; ++hart) {
        int first = atomic_read(&shared.result[hart][0]);
        int last = atomic_read(&shared.result[hart][1]);
        printf("h%d: %d %d\n", hart, first, last);
    }
}

static void run_hart(int id)
{
    int before, after;
    if (id == 0) {
        shared.data[0] = 55;
        before = shared.data[0];
        /* Stream beyond the small cache capacity to evict the dirty first line. */
        for (int i = 4; i < 256; ++i)
            (void)shared.data[i];
        advance(0);
        wait_for(1, 1);
        after = shared.data[0];
    } else {
        wait_for(0, 1);
        before = shared.data[0];
        after = shared.data[0];
        advance(1);
    }
    publish(id, before, after);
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

