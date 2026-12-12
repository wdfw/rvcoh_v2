#include <stdio.h>
#include <string.h>

int main(int hartid, int num_cores)
{
    (void)hartid;
    (void)num_cores;
    char text[32] = "cache";
    char copy[32];
    char reversed[32];
    strcat(text, " simulator");
    strcpy(copy, text);
    int length = (int)strlen(copy);
    int count = 0;
    for (int i = 0; i < length; ++i) {
        reversed[i] = copy[length - 1 - i];
        if (copy[i] == 'a') {
            ++count;
        }
    }
    reversed[length] = '\0';
    int equal = strcmp(text, copy) == 0;
    printf("text=%s\n", text);
    printf("length=%d equal=%d count_a=%d\n", length, equal, count);
    printf("reverse=%s\n", reversed);
    return (length == 15 && equal && count == 2) ? 0 : 1;
}
