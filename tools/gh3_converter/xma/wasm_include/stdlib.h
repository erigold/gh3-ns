#ifndef GH3_WASM_STDLIB_H
#define GH3_WASM_STDLIB_H

#include <stddef.h>

void *malloc(size_t size);
void *calloc(size_t nmemb, size_t size);
void *realloc(void *ptr, size_t size);
void free(void *ptr);
void qsort(void *base, size_t nmemb, size_t size, int (*compar)(const void *, const void *));
static inline int abs(int x) { return x < 0 ? -x : x; }

#endif
