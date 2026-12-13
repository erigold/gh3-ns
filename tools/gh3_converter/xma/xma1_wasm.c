/* SPDX-License-Identifier: GPL-3.0-or-later
 *
 * Freestanding WebAssembly runtime shim + streaming XMA1 encoder exports
 * wrapping Onyx's GPL-3.0 C99 xma_encode.c with zero external JS glue.
 */

#include <stddef.h>
#include <stdint.h>
#include "xma_encode.h"

/* ---------- Minimal memory routines ---------- */

void *memcpy(void *dst, const void *src, size_t n) {
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    for (size_t i = 0; i < n; ++i) d[i] = s[i];
    return dst;
}

void *memmove(void *dst, const void *src, size_t n) {
    uint8_t *d = (uint8_t *)dst;
    const uint8_t *s = (const uint8_t *)src;
    if (d < s) {
        for (size_t i = 0; i < n; ++i) d[i] = s[i];
    } else if (d > s) {
        for (size_t i = n; i > 0; --i) d[i - 1] = s[i - 1];
    }
    return dst;
}

void *memset(void *dst, int c, size_t n) {
    uint8_t *d = (uint8_t *)dst;
    uint8_t v = (uint8_t)c;
    for (size_t i = 0; i < n; ++i) d[i] = v;
    return dst;
}

int memcmp(const void *a, const void *b, size_t n) {
    const uint8_t *pa = (const uint8_t *)a;
    const uint8_t *pb = (const uint8_t *)b;
    for (size_t i = 0; i < n; ++i) {
        if (pa[i] != pb[i]) return (int)pa[i] - (int)pb[i];
    }
    return 0;
}

/* ---------- Simple freestanding heapsort-backed qsort ---------- */

static void swap_bytes(uint8_t *a, uint8_t *b, size_t size) {
    for (size_t i = 0; i < size; ++i) {
        uint8_t t = a[i];
        a[i] = b[i];
        b[i] = t;
    }
}

static void sift_down(uint8_t *base, size_t start, size_t end, size_t size,
                      int (*compar)(const void *, const void *)) {
    size_t root = start;
    while (root * 2 + 1 <= end) {
        size_t child = root * 2 + 1;
        size_t sw = root;
        if (compar(base + sw * size, base + child * size) < 0) sw = child;
        if (child + 1 <= end && compar(base + sw * size, base + (child + 1) * size) < 0) {
            sw = child + 1;
        }
        if (sw == root) return;
        swap_bytes(base + root * size, base + sw * size, size);
        root = sw;
    }
}

void qsort(void *base, size_t nmemb, size_t size, int (*compar)(const void *, const void *)) {
    if (nmemb < 2 || size == 0) return;
    uint8_t *b = (uint8_t *)base;
    for (size_t i = nmemb / 2; i > 0; --i) {
        sift_down(b, i - 1, nmemb - 1, size, compar);
    }
    for (size_t end = nmemb - 1; end > 0; --end) {
        swap_bytes(b, b + end * size, size);
        sift_down(b, 0, end - 1, size, compar);
    }
}

/* ---------- Coalescing free-list allocator over wasm linear memory ---------- */

extern unsigned char __heap_base;

typedef struct Block {
    size_t size; /* payload size in bytes, always 16-byte aligned */
    uint32_t free_flag;
    uint32_t _pad;
    struct Block *next;
    struct Block *prev;
} Block;

#define HDR_SIZE ((sizeof(Block) + 15u) & ~(size_t)15u)
#define ALIGN16(x) (((x) + 15u) & ~(size_t)15u)
#define PAGE_SIZE 65536u

static Block *g_head = NULL;
static Block *g_tail = NULL;
static uintptr_t g_brk = 0;
static uintptr_t g_mem_end = 0;

static void heap_init(void) {
    if (g_brk == 0) {
        g_brk = ALIGN16((uintptr_t)&__heap_base);
        g_mem_end = (uintptr_t)__builtin_wasm_memory_size(0) * PAGE_SIZE;
    }
}

static void *sbrk_bytes(size_t need) {
    heap_init();
    size_t aligned = ALIGN16(need);
    if (g_brk + aligned > g_mem_end) {
        size_t missing = (g_brk + aligned) - g_mem_end;
        size_t pages = (missing + PAGE_SIZE - 1) / PAGE_SIZE;
        if (pages < 16) pages = 16; /* grow in >=1 MB chunks to minimize grows */
        int prev = __builtin_wasm_memory_grow(0, pages);
        if (prev < 0) return NULL;
        g_mem_end = (uintptr_t)__builtin_wasm_memory_size(0) * PAGE_SIZE;
    }
    void *p = (void *)g_brk;
    g_brk += aligned;
    return p;
}

void *malloc(size_t size) {
    if (size == 0) size = 16;
    size = ALIGN16(size);

    for (Block *b = g_head; b != NULL; b = b->next) {
        if (b->free_flag && b->size >= size) {
            if (b->size >= size + HDR_SIZE + 32u) {
                Block *rem = (Block *)((uint8_t *)b + HDR_SIZE + size);
                rem->size = b->size - size - HDR_SIZE;
                rem->free_flag = 1;
                rem->_pad = 0;
                rem->next = b->next;
                rem->prev = b;
                if (b->next) b->next->prev = rem;
                else g_tail = rem;
                b->next = rem;
                b->size = size;
            }
            b->free_flag = 0;
            return (uint8_t *)b + HDR_SIZE;
        }
    }

    Block *b = (Block *)sbrk_bytes(HDR_SIZE + size);
    if (!b) return NULL;
    b->size = size;
    b->free_flag = 0;
    b->_pad = 0;
    b->next = NULL;
    b->prev = g_tail;
    if (g_tail) g_tail->next = b;
    else g_head = b;
    g_tail = b;
    return (uint8_t *)b + HDR_SIZE;
}

void *calloc(size_t nmemb, size_t size) {
    if (nmemb != 0 && size > ((size_t)-1) / nmemb) return NULL;
    size_t total = nmemb * size;
    void *p = malloc(total);
    if (p) memset(p, 0, total);
    return p;
}

void free(void *ptr) {
    if (!ptr) return;
    Block *b = (Block *)((uint8_t *)ptr - HDR_SIZE);
    b->free_flag = 1;

    /* Coalesce with next */
    if (b->next && b->next->free_flag) {
        Block *n = b->next;
        b->size += HDR_SIZE + n->size;
        b->next = n->next;
        if (n->next) n->next->prev = b;
        else g_tail = b;
    }
    /* Coalesce with prev */
    if (b->prev && b->prev->free_flag) {
        Block *p = b->prev;
        p->size += HDR_SIZE + b->size;
        p->next = b->next;
        if (b->next) b->next->prev = p;
        else g_tail = p;
    }
}

void *realloc(void *ptr, size_t size) {
    if (!ptr) return malloc(size);
    if (size == 0) {
        free(ptr);
        return NULL;
    }
    Block *b = (Block *)((uint8_t *)ptr - HDR_SIZE);
    size_t aligned = ALIGN16(size);
    if (b->size >= aligned) return ptr;

    /* Try growing in place if next block is free and large enough */
    if (b->next && b->next->free_flag && b->size + HDR_SIZE + b->next->size >= aligned) {
        Block *n = b->next;
        b->size += HDR_SIZE + n->size;
        b->next = n->next;
        if (n->next) n->next->prev = b;
        else g_tail = b;
        return ptr;
    }

    void *np = malloc(aligned);
    if (!np) return NULL;
    memcpy(np, ptr, b->size);
    free(ptr);
    return np;
}

/* ---------- Exported WASM API ---------- */

#define WASM_EXPORT(name) __attribute__((export_name(name)))

WASM_EXPORT("wasm_alloc")
void *wasm_alloc(size_t size) {
    return malloc(size);
}

WASM_EXPORT("wasm_free")
void wasm_free(void *ptr) {
    free(ptr);
}

WASM_EXPORT("wasm_heap_bytes")
uint32_t wasm_heap_bytes(void) {
    heap_init();
    return (uint32_t)g_mem_end;
}

WASM_EXPORT("wasm_xma1_new")
XmaEncoder *wasm_xma1_new(int channels, int sample_rate, int quality) {
    return xma_encoder_new(channels, sample_rate, quality);
}

WASM_EXPORT("wasm_xma1_free")
void wasm_xma1_free(XmaEncoder *enc) {
    xma_encoder_free(enc);
}

WASM_EXPORT("wasm_xma1_push_f32")
int wasm_xma1_push_f32(XmaEncoder *enc, const float *samples, int num_frames) {
    return xma_encoder_push(enc, samples, num_frames);
}

WASM_EXPORT("wasm_xma1_push_i16")
int wasm_xma1_push_i16(XmaEncoder *enc, const int16_t *pcm, int num_frames, int channels) {
    float chunk[4096 * 2];
    int idx = 0;
    while (idx < num_frames) {
        int n = num_frames - idx;
        if (n > 4096) n = 4096;
        for (int i = 0; i < n * channels; ++i) {
            chunk[i] = (float)pcm[idx * channels + i] / 32768.0f;
        }
        int rc = xma_encoder_push(enc, chunk, n);
        if (rc != 0) return rc;
        idx += n;
    }
    return 0;
}

/* Finish encoding and pack XMA1 packets.
 * out_info must point to uint32_t[8]:
 *   [0] out_ptr        (free with wasm_free)
 *   [1] out_len        (bytes)
 *   [2] seek_ptr       (uint32_t array, free with wasm_free)
 *   [3] seek_len       (number of entries)
 *   [4] samples        (per-channel sample count)
 *   [5] frames         (512-sample XMA frame count)
 *   [6] trim_end       (samples trimmed from last frame)
 *   [7] last_frame_bit (bit offset of last frame)
 */
WASM_EXPORT("wasm_xma1_finish_pack")
int wasm_xma1_finish_pack(XmaEncoder *enc, uint32_t *out_info) {
    if (!enc || !out_info) return -1;
    if (xma_encoder_finish(enc) != 0) return -2;

    uint8_t *out = NULL;
    size_t out_len = 0;
    uint32_t *seek = NULL;
    size_t seek_len = 0;
    uint32_t last_frame_bit = 0;
    if (xma1_pack(enc, &out, &out_len, &seek, &seek_len, &last_frame_bit) != 0) {
        return -3;
    }

    out_info[0] = (uint32_t)(uintptr_t)out;
    out_info[1] = (uint32_t)out_len;
    out_info[2] = (uint32_t)(uintptr_t)seek;
    out_info[3] = (uint32_t)seek_len;
    out_info[4] = (uint32_t)xma_encoder_samples(enc);
    out_info[5] = (uint32_t)xma_encoder_frames(enc);
    out_info[6] = (uint32_t)xma_encoder_trim_end(enc);
    out_info[7] = last_frame_bit;
    return 0;
}
