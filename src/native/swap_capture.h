#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <span>

namespace gh3::native::swap_capture {

enum class Status : uint32_t {
  kWithoutFrontbuffer,
  kFailedRefresh,
  kFresh,
  kReused,
  kWithoutResolve,
  kNoUpdate,
};

struct Record {
  uint64_t elapsed_ns;
  uint32_t frame;
  Status status;
};
static_assert(sizeof(Record) == 16);

// PM4 owns the capture, including export after gameplay. Each entry uses the
// same decision and ordering as the text swap oracle.
template <std::size_t Capacity>
class Capture {
 public:
  void Record(uint64_t elapsed_ns, uint32_t frame, bool presented, bool updated, bool refreshed,
              bool reused, uint32_t resolves) {
    if (size_ == Capacity) {
      overflowed_ = true;
      return;
    }
    records_[size_++] = {elapsed_ns, frame, Classify(presented, updated, refreshed, reused, resolves)};
  }

  std::span<const swap_capture::Record> records() const { return {records_.data(), size_}; }
  bool overflowed() const { return overflowed_; }

 private:
  static Status Classify(bool presented, bool updated, bool refreshed, bool reused,
                         uint32_t resolves) {
    if (!presented) return Status::kWithoutFrontbuffer;
    if (updated) return refreshed ? Status::kFresh : Status::kFailedRefresh;
    if (reused) return Status::kReused;
    return resolves ? Status::kNoUpdate : Status::kWithoutResolve;
  }

  std::array<swap_capture::Record, Capacity> records_{};
  std::size_t size_ = 0;
  bool overflowed_ = false;
};

}  // namespace gh3::native::swap_capture
