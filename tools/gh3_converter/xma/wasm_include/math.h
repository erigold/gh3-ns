#ifndef GH3_WASM_MATH_H
#define GH3_WASM_MATH_H

/* Freestanding math.h for wasm32 build of xma_encode.c.
 * Elementary ops (sqrt, floor, fabsf) use native WebAssembly instructions;
 * transcendentals import JS Math.* from module "env".
 */
__attribute__((import_module("env"), import_name("sin"))) double sin(double x);
__attribute__((import_module("env"), import_name("cos"))) double cos(double x);
__attribute__((import_module("env"), import_name("atan"))) double atan(double x);
__attribute__((import_module("env"), import_name("exp"))) double exp(double x);
__attribute__((import_module("env"), import_name("log10"))) double log10(double x);
__attribute__((import_module("env"), import_name("pow"))) double pow(double x, double y);

static inline float powf(float x, float y) { return (float)pow((double)x, (double)y); }
static inline double sqrt(double x) { return __builtin_sqrt(x); }
static inline double floor(double x) { return __builtin_floor(x); }
static inline float fabsf(float x) { return __builtin_fabsf(x); }

#endif
