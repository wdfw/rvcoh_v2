#include <stdio.h>

int calls = 0;

static int fibonacci(int n)
{
    ++calls;
    if (n < 2) {
        return n;
    }
    return fibonacci(n - 1) + fibonacci(n - 2);
}

int main(int hartid, int num_cores)
{
    (void)hartid;
    (void)num_cores;
    int result = fibonacci(10);
    printf("fib(10)=%d calls=%d\n", result, calls);
    return (result == 55 && calls == 177) ? 0 : 1;
}
