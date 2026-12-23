#include <stdio.h>

int main(void)
{
    int number;
    char name[32];
    printf("Enter a number: ");
    if (scanf("%d", &number) != 1) {
        printf("No number received.\n");
        return 0;
    }
    int character;
    while ((character = getchar()) != '\n' && character != EOF) {}
    printf("Enter your name: ");
    if (fgets(name, sizeof name, stdin) == NULL) {
        printf("Input closed.\n");
        return 0;
    }
    printf("number=%d, name=%s", number, name);
    return 0;
}
