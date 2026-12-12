#include <stdio.h>

int main(int hartid, int num_cores)
{
    (void)hartid;
    (void)num_cores;
    int a = -29;
    int b = 6;
    unsigned int x = 53;
    unsigned int y = 15;
    printf("add=%d sub=%d mul=%d div=%d rem=%d\n",
           a + b, a - b, a * b, a / b, a % b);
    printf("and=%u or=%u xor=%u left=%u right=%u\n",
           x & y, x | y, x ^ y, x << 2, x >> 1);
    return (a / b == -4 && a % b == -5) ? 0 : 1;
}
