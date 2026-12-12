#pragma once

// SPDX-License-Identifier: GPL-3.0-or-later

#include <array>
#include <atomic>
#include <cstddef>
#include <cstdint>

namespace gh3::audio_probe {

constexpr uint32_t kMagic = 0x31414847;  // "GHA1" on little-endian Switch.
constexpr uint32_t kStride = 6;           // 48 kHz -> 8 kHz, left channel.
constexpr uint32_t kMaxFrames = 1024;
constexpr uint32_t kMaxSamples = (kMaxFrames + kStride - 1) / kStride;
static_assert(std::atomic<uint32_t>::is_always_lock_free);

struct Packet {
  uint32_t magic = kMagic;
  uint32_t sequence = 0;
  uint64_t first_frame = 0;
  uint64_t tick_ns = 0;
  uint16_t count = 0;
  uint16_t version = 1;
  int16_t sample[kMaxSamples] = {};
};
static_assert(offsetof(Packet, sample) == 28);

// Single producer (audout thread), single consumer (network worker). When
// full the producer drops a packet instead of delaying audio playback.
template <size_t Capacity>
class Queue {
 public:
  static_assert(Capacity > 0);
  bool Push(const int16_t* stereo, uint32_t frames, uint64_t tick_ns) {
    if (!stereo || !frames || frames > kMaxFrames) return false;
    const uint64_t base = frames_seen_;
    frames_seen_ += frames;
    const uint32_t sequence = sequence_++;
    const uint32_t write = write_.load(std::memory_order_relaxed);
    if (write - read_.load(std::memory_order_acquire) >= Capacity) {
      dropped_.fetch_add(1, std::memory_order_relaxed);
      return false;
    }
    Packet& packet = slots_[write % Capacity];
    packet = {};
    packet.sequence = sequence;
    packet.tick_ns = tick_ns;
    const uint32_t first = uint32_t((kStride - base % kStride) % kStride);
    packet.first_frame = base + first;
    for (uint32_t i = first; i < frames; i += kStride) {
      packet.sample[packet.count++] = stereo[i * 2];
    }
    write_.store(write + 1, std::memory_order_release);
    return true;
  }

  bool Pop(Packet& result) {
    const uint32_t read = read_.load(std::memory_order_relaxed);
    if (read == write_.load(std::memory_order_acquire)) return false;
    result = slots_[read % Capacity];
    read_.store(read + 1, std::memory_order_release);
    return true;
  }

  uint32_t dropped() const { return dropped_.load(std::memory_order_relaxed); }

 private:
  std::array<Packet, Capacity> slots_{};
  std::atomic<uint32_t> write_{0};
  std::atomic<uint32_t> read_{0};
  std::atomic<uint32_t> dropped_{0};
  uint64_t frames_seen_ = 0;  // Only the producer touches these fields.
  uint32_t sequence_ = 0;
};

}  // namespace gh3::audio_probe
