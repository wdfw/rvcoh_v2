#include <stdio.h>

#define N 3

volatile int matrix_a[N][N] = {
    {1, 2, 3},
    {4, 5, 6},
    {7, 8, 9},
};
volatile int matrix_b[N][N] = {
    {9, 8, 7},
    {6, 5, 4},
    {3, 2, 1},
};
volatile int result[N][N];

int main(void)
{
    for (int row = 0; row < N; ++row) {
        for (int col = 0; col < N; ++col) {
            int sum = 0;
            for (int k = 0; k < N; ++k) {
                sum += matrix_a[row][k] * matrix_b[k][col];
            }
            result[row][col] = sum;
        }
    }

    for (int row = 0; row < N; ++row) {
        for (int col = 0; col < N; ++col) {
            printf("%d%s", result[row][col], col == N - 1 ? "\n" : " ");
        }
    }
    return 0;
}
