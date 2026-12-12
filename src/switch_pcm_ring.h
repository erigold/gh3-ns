#pragma once

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <mutex>
#include <optional>

namespace gh3::pcm {

struct Identity {
  uint64_t epoch;
  uint32_t voice;
  uint32_t producer;
  bool operator==(const Identity&) const = default;
};

inline constexpr size_t kSlotCount = 4;

struct Sequence {
  uint64_t high = 0;
  uint64_t low = 0;
  bool operator==(const Sequence&) const = default;

  Sequence next() const {
    const uint64_t following = low + 1;
    return {high + (following == 0), following};
  }
  size_t slot() const { return low % kSlotCount; }
};

class RenderHandoff {
 public:
  bool Arm(uint32_t device) {
    std::lock_guard lock(mutex_);
    if (state_ != State::kIdle || !device) return false;
    device_ = device;
    state_ = State::kArmed;
    return true;
  }

  bool Take(uint32_t device) {
    return Transition(device, State::kArmed, State::kRunning);
  }

  bool Finish(uint32_t device) {
    return Transition(device, State::kRunning, State::kDone);
  }

  bool Completed(uint32_t device) const {
    std::lock_guard lock(mutex_);
    return device == device_ && state_ == State::kDone;
  }

 private:
  enum class State { kIdle, kArmed, kRunning, kDone };

  bool Transition(uint32_t device, State from, State to) {
    std::lock_guard lock(mutex_);
    if (device != device_ || state_ != from) return false;
    state_ = to;
    return true;
  }

  mutable std::mutex mutex_;
  uint32_t device_ = 0;
  State state_ = State::kIdle;
};

class Ring {
 public:
  static constexpr size_t kSlots = kSlotCount;

  struct WriteTicket {
    Identity identity;
    Sequence generation;
    bool operator==(const WriteTicket&) const = default;
  };

  struct ReadTicket {
    Identity identity;
    Sequence request;
    Sequence head;
    Sequence lookahead;
    bool operator==(const ReadTicket&) const = default;
  };

  struct Stats {
    uint64_t granted = 0;
    uint64_t claimed = 0;
    uint64_t published = 0;
    uint64_t read = 0;
  };

  Ring(Identity identity, size_t initially_published, Sequence first = {})
      : identity_(identity), next_read_(first), next_write_(first) {
    assert(initially_published <= kSlots);
    for (size_t index = 0; index < initially_published; ++index) {
      slots_[next_write_.slot()] = next_write_;
      next_write_ = next_write_.next();
    }
    stats_.granted = kSlots - initially_published;
  }

  std::optional<WriteTicket> TryWrite(Identity identity, size_t physical_slot) {
    std::lock_guard lock(mutex_);
    if (closing_ || identity != identity_ || writing_ || physical_slot != next_write_.slot()
        || slots_[physical_slot]) {
      return std::nullopt;
    }
    writing_ = WriteTicket{identity_, next_write_};
    ++stats_.claimed;
    return writing_;
  }

  size_t ExpectedWriteSlot() const {
    std::lock_guard lock(mutex_);
    return next_write_.slot();
  }

  size_t WriteBudget() const {
    std::lock_guard lock(mutex_);
    if (closing_ || writing_) return 0;
    size_t free_slots = 0;
    for (const auto& slot : slots_) {
      free_slots += !slot.has_value();
    }
    return free_slots;
  }

  // The mutex publishes the writes performed by the caller before this transition.
  bool Publish(const WriteTicket& ticket) {
    std::lock_guard lock(mutex_);
    if (writing_ != ticket) return false;
    slots_[ticket.generation.slot()] = ticket.generation;
    next_write_ = ticket.generation.next();
    writing_.reset();
    ++stats_.published;
    return true;
  }

  std::optional<ReadTicket> TryRead(Identity identity) {
    std::lock_guard lock(mutex_);
    const Sequence lookahead = next_read_.next();
    if (closing_ || paused_ || identity != identity_ || reading_
        || slots_[next_read_.slot()] != next_read_ || slots_[lookahead.slot()] != lookahead) {
      return std::nullopt;
    }
    reading_ = ReadTicket{identity_, request_, next_read_, lookahead};
    request_ = request_.next();
    return reading_;
  }

  // Call after all loads covered by the lease have returned. A lookahead
  // generation remains published until its own nominal read completes.
  bool FinishRead(const ReadTicket& ticket, bool consumed_head) {
    std::lock_guard lock(mutex_);
    if (reading_ != ticket) return false;
    if (consumed_head) {
      slots_[ticket.head.slot()].reset();
      next_read_ = ticket.lookahead;
      ++stats_.granted;
      ++stats_.read;
    }
    reading_.reset();
    return true;
  }

  void SetPaused(bool paused) {
    std::lock_guard lock(mutex_);
    paused_ = paused;
  }

  void Close() {
    std::lock_guard lock(mutex_);
    closing_ = true;
  }

  bool Drained() const {
    std::lock_guard lock(mutex_);
    return closing_ && !reading_ && !writing_;
  }

  Stats stats() const {
    std::lock_guard lock(mutex_);
    return stats_;
  }

 private:
  const Identity identity_;
  mutable std::mutex mutex_;
  std::array<std::optional<Sequence>, kSlots> slots_{};
  Sequence next_read_;
  Sequence next_write_;
  Sequence request_;
  std::optional<ReadTicket> reading_;
  std::optional<WriteTicket> writing_;
  Stats stats_;
  bool paused_ = false;
  bool closing_ = false;
};

}  // namespace gh3::pcm
