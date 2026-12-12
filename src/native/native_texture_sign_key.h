// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <bit>
#include <cstdint>

namespace gh3::native::texture_sign_key {

// A shader can contain several fetch instructions for the same slot, and
// both stages can refer to it. Hash its current sign exactly once.
inline uint32_t AddSlot(uint32_t slots, uint32_t slot) {
  return slot < 32 ? slots | (uint32_t(1) << slot) : slots;
}

template <typename Signs, typename Mix>
uint64_t Hash(uint32_t slots, Signs signs, Mix mix) {
  uint64_t result = 0;
  while (slots) {
    const uint32_t slot = uint32_t(std::countr_zero(slots));
    slots &= slots - 1;
    result ^= mix(0x10010u + slot, 0x100u | uint32_t(signs(slot)));
  }
  return result;
}

}  // namespace gh3::native::texture_sign_key
