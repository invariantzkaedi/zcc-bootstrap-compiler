#include <stdio.h>
#include <string.h>
#include "reg_04_inc.h" /* trailing comment after quoted include (regression for zlib crc32.c) */

/* Regression reg_04: quoted comment-like tokens inside #define / #if / #include directives */
#define URL_A "https://example.com/*ok*/"
#define URL_B "ftp://host//path///*still-string*/"
#define ESC_STR "quote:\"/*inside*/and//slash\""
#define JOIN_CONT "alpha//" \
                  "/*beta*/"
#define CHAR_SLASH '/'
#define CHAR_STAR '*'

#if 1 /* comment outside string */ && (CHAR_SLASH == '/')
#define FLAG_OK 42
#else
#define FLAG_OK 0
#endif

int main(void) {
    if (strcmp(URL_A, "https://example.com/*ok*/") != 0) return 1;
    if (strcmp(URL_B, "ftp://host//path///*still-string*/") != 0) return 2;
    if (strcmp(ESC_STR, "quote:\"/*inside*/and//slash\"") != 0) return 3;
    if (strcmp(JOIN_CONT, "alpha///*beta*/") != 0) return 4;
    if (REG_04_INC_VAL != 7 || CHAR_SLASH != '/' || CHAR_STAR != '*' || FLAG_OK != 42) return 5;
    printf("REG04:%s|%d\n", URL_A, FLAG_OK);
    return 0;
}
