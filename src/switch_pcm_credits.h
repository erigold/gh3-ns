#pragma once

#include "switch_pcm_ring.h"

#include <memory>
#include <mutex>

bool Gh3PcmCreditsEnabled();
std::recursive_mutex& Gh3PcmLifecycleMutex();

struct Gh3PcmProducer {
  struct Binding;
  explicit Gh3PcmProducer(bool enabled);
  ~Gh3PcmProducer();

  bool Attach(uint32_t producer);
  bool managed() const { return initializing_ || binding_ != nullptr; }
  bool Claim(uint32_t physical_slot);
  void CheckWrite(uint32_t destination, uint32_t samples);
  void Publish();

 private:
  bool enabled_;
  bool initializing_ = false;
  size_t remaining_in_poll_ = 0;
  std::shared_ptr<Binding> binding_;
  std::optional<gh3::pcm::Ring::WriteTicket> ticket_;
};

struct Gh3PcmCallback {
  explicit Gh3PcmCallback(bool managed_client);
  ~Gh3PcmCallback();

  bool admitted() const { return admitted_; }

 private:
  std::unique_lock<std::recursive_mutex> lifecycle_;
  bool admitted_ = true;
};

struct Gh3PcmStartup {
  explicit Gh3PcmStartup(uint32_t producer);
  ~Gh3PcmStartup();

 private:
  uint32_t producer_;
};

void Gh3PcmPrepareBind(uint32_t producer, uint32_t sound, uint32_t voice,
                uint32_t pcm_base, uint32_t bytes, uint32_t writer_slot,
                uint32_t cursor, uint32_t counter, uint16_t stride, const uint8_t* pcm);
void Gh3PcmCheckProducerClock(uint32_t event_driven, uint32_t wait_handle, uint32_t interval);
void Gh3PcmFinishBind(bool success);
void Gh3PcmCheckSubmit(uint32_t voice, uint32_t pcm_base, uint32_t bytes);
void Gh3PcmClose(uint32_t producer);
void Gh3PcmBeforeFree(uint32_t sound);
void Gh3PcmClosed(uint32_t producer);
void Gh3PcmCheckRetired(uint32_t producer, uint32_t result);
void Gh3PcmCheckRead(uint32_t pcm_base, uint32_t offset, uint32_t target);
void Gh3PcmAdvance(uint32_t voice, uint32_t samples, uint32_t counter);

namespace rex::audio {
void Gh3PcmWakeRenderWorker();
}
void Gh3PcmBeginHandoff(uint32_t device, uint32_t helper_mode);
void Gh3PcmEndHandoff(uint32_t device, uint32_t status);

struct Gh3PcmHelper {
  explicit Gh3PcmHelper(uint32_t device);
  ~Gh3PcmHelper();

 private:
  uint32_t device_ = 0;
};
