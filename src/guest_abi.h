// Open-source ABI contract between the GH3 runtime (libgh3_runtime_open.a) and
// user-compiled guest objects (gh3_recomp) produced locally from default.xex.
// Contains zero game code or proprietary assets.
#pragma once

#define REX_CONFIG_H_INCLUDED
#define REX_CONFIG_CTR_AS_LOCAL
#define REX_CONFIG_XER_AS_LOCAL
#define REX_CONFIG_CR_AS_LOCAL

#include <cstdint>

#include <rex/image_info.h>
#include <rex/ppc.h>

#if REX_PLATFORM_WIN32 || (REX_PLATFORM_MAC && REX_ARCH_ARM64)
#define REX_PHYS_HOST_OFFSET(addr) (((uint32_t)(addr) >= 0xE0000000u) ? 0x1000u : 0u)
#else
#define REX_PHYS_HOST_OFFSET(addr) 0u
#endif

#define REX_LOAD_U32(x) \
  __builtin_bswap32(*(volatile uint32_t*)(base + (uint32_t)(x) + REX_PHYS_HOST_OFFSET(x)))
#define REX_LOAD_U64(x) \
  __builtin_bswap64(*(volatile uint64_t*)(base + (uint32_t)(x) + REX_PHYS_HOST_OFFSET(x)))

extern const rex::PPCImageInfo PPCImageConfig;
extern PPCFuncMapping PPCFuncMappings[];

namespace gh3::runtime_abi {

inline constexpr uint32_t kAbiVersion = 1;

}  // namespace gh3::runtime_abi
