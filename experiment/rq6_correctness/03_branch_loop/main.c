#include <stdio.h>

int main(void)
{
    int sum = 0;
    int even = 0;
    int odd = 0;
    int multiples_of_three = 0;
    for (int i = 1; i <= 20; ++i) {
        sum += i;
        if (i % 2 == 0) {
            ++even;
        } else {
            ++odd;
        }
        if (i % 3 == 0) {
            multiples_of_three += i;
        }
    }
    printf("sum=%d even=%d odd=%d multiples3=%d\n",
           sum, even, odd, multiples_of_three);
    return (sum == 210 && even == 10 && odd == 10 && multiples_of_three == 63) ? 0 : 1;
}
