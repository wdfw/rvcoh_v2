#include <stdio.h>

#define N 8

int values[N] = {7, -4, 0, 7, -12, 3, 1, 9};

static void sort(int *data, int length)
{
    for (int end = length - 1; end > 0; --end) {
        for (int i = 0; i < end; ++i) {
            if (data[i] > data[i + 1]) {
                int temporary = data[i];
                data[i] = data[i + 1];
                data[i + 1] = temporary;
            }
        }
    }
}

int main(int hartid, int num_cores)
{
    (void)hartid;
    (void)num_cores;
    sort(values, N);
    printf("sorted=");
    for (int i = 0; i < N; ++i) {
        printf("%s%d", i == 0 ? "" : " ", values[i]);
    }
    printf("\n");
    for (int i = 1; i < N; ++i) {
        if (values[i - 1] > values[i]) {
            return 1;
        }
    }
    return 0;
}
