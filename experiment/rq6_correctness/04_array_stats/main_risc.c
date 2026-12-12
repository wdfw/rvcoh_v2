#include <stdio.h>

#define N 8

int values[N] = {7, -3, 12, 0, 5, -8, 4, 9};
int prefix[N];

int main(int hartid, int num_cores)
{
    (void)hartid;
    (void)num_cores;
    int sum = 0;
    int minimum = values[0];
    int maximum = values[0];
    for (int i = 0; i < N; ++i) {
        sum += values[i];
        prefix[i] = sum;
        if (values[i] < minimum) {
            minimum = values[i];
        }
        if (values[i] > maximum) {
            maximum = values[i];
        }
    }
    printf("sum=%d min=%d max=%d\n", sum, minimum, maximum);
    printf("prefix=");
    for (int i = 0; i < N; ++i) {
        printf("%s%d", i == 0 ? "" : " ", prefix[i]);
    }
    printf("\n");
    return (sum == 26 && minimum == -8 && maximum == 12) ? 0 : 1;
}
