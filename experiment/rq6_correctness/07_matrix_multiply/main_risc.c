#include <stdio.h>

#define N 3

int matrix_a[N][N] = {{1, 2, 3}, {4, 5, 6}, {7, 8, 9}};
int matrix_b[N][N] = {{9, 8, 7}, {6, 5, 4}, {3, 2, 1}};
int matrix_c[N][N];

int main(int hartid, int num_cores)
{
    (void)hartid;
    (void)num_cores;
    int checksum = 0;
    for (int row = 0; row < N; ++row) {
        for (int col = 0; col < N; ++col) {
            int sum = 0;
            for (int k = 0; k < N; ++k) {
                sum += matrix_a[row][k] * matrix_b[k][col];
            }
            matrix_c[row][col] = sum;
            checksum += sum;
        }
    }
    for (int row = 0; row < N; ++row) {
        printf("%d %d %d\n", matrix_c[row][0], matrix_c[row][1], matrix_c[row][2]);
    }
    printf("checksum=%d\n", checksum);
    return checksum == 621 ? 0 : 1;
}
