#pragma once

#include <atomic>
#include <cstdint>

namespace gh3::jobs {

inline thread_local bool pre_vblank = false;
inline thread_local bool pre_vblank_callback = false;
inline thread_local bool pre_vblank_render = false;

class Scope {
 public:
  Scope(bool& value, bool enabled) : value_(value), previous_(value) { value_ = enabled; }
  ~Scope() { value_ = previous_; }
  Scope(const Scope&) = delete;
  Scope& operator=(const Scope&) = delete;

 private:
  bool& value_;
  bool previous_;
};

class MainSweep {
 public:
  void Start(uint32_t remaining) {
    previous_ = remaining;
    has_dispatched_predecessor_ = false;
  }
  void Observe(uint8_t dispatched) { has_dispatched_predecessor_ |= dispatched != 0; }
  bool Stalled(uint32_t remaining) const {
    return has_dispatched_predecessor_ && remaining != 0 && remaining == previous_;
  }

 private:
  uint32_t previous_ = 0;
  bool has_dispatched_predecessor_ = false;
};

inline uint8_t Acquire(uint8_t* address) {
  return std::atomic_ref(*address).load(std::memory_order_acquire);
}

inline void Release(uint8_t* address, uint8_t value) {
  std::atomic_ref(*address).store(value, std::memory_order_release);
}

inline uint32_t AcquireU32BE(uint32_t* address) {
  return __builtin_bswap32(std::atomic_ref(*address).load(std::memory_order_acquire));
}

inline void ReleaseU32BE(uint32_t* address, uint32_t value) {
  std::atomic_ref(*address).store(__builtin_bswap32(value), std::memory_order_release);
}

uint32_t CompletionTicket();
void WaitForCompletion(uint32_t ticket);
void NotifyCompletion();
bool WorkerWaitEnabled();
uint32_t VblankStepOverride();
bool DeferIdlePumpEnabled();
uint32_t QueueTicket();
void WaitForQueue(uint32_t ticket);
void NotifyQueue();
uint32_t RenderGenTicket();
void WaitForRenderGen(uint32_t ticket);
void NotifyRenderGen();
bool VblankSignedClampEnabled();

}  // namespace gh3::jobs
