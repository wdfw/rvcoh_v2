#include <stdio.h>

#define ROUNDS 8

/* Shared accesses follow the simulator's blocking, in-order memory model. */
volatile struct {
    unsigned int turn;
    unsigned int count;
    unsigned int total;
    unsigned int checksum;
} shared;

int main(int hartid, int num_cores)
{
    if (num_cores != 2) {
        return 1;
    }

    for (int round = 0; round < ROUNDS; ++round) {
        while (shared.turn != (unsigned int)hartid) {
        }
        shared.count += 1;
        shared.total += hartid + 1;
        shared.checksum += shared.count;
        shared.turn = 1 - hartid;
    }

    if (hartid == 0) {
        while (shared.turn != 0) {
        }
        printf("count=%u total=%u checksum=%u turn=%u\n",
               shared.count, shared.total, shared.checksum, shared.turn);
    }
    return 0;
}
