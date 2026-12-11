#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main() {
    char name[10];
    char buf[10];
    gets(name);
    strcpy(buf, name);
    printf(name);
    char *data = malloc(100);
    int d = 5 / 0;
    return 0;
}