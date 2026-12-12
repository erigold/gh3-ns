#include "switch_pcm_credits.h"
#include <algorithm>
#include <cstdlib>
#include <utility>
#include <rex/cvar.h>
#include <rex/logging.h>

REXCVAR_DEFINE_BOOL(gh3_mixer_pcm_credits, false, "GH3",
    "Posse versionada do anel PCM do mixer Xenon")
    .lifecycle(rex::cvar::Lifecycle::kInitOnly);

bool Gh3PcmCreditsEnabled() { return REXCVAR_GET(gh3_mixer_pcm_credits); }

namespace {
using gh3::pcm::Identity;
using gh3::pcm::Ring;
constexpr uint32_t kSlotBytes = 6144;
constexpr uint32_t kSlotSamples = 256;

std::recursive_mutex lifecycle_mutex;
std::mutex binding_mutex;
uint64_t last_epoch = 0;
uint32_t starting_producer = 0;

[[noreturn]] void ContractFailure(const char* edge, uint32_t x = 0, uint32_t y = 0) {
  REXLOG_ERROR("PCM ownership failure at {} ({:#x}, {:#x})", edge, x, y);
  std::abort();
}

}

struct Gh3PcmProducer::Binding {
  Binding(Identity id, uint32_t sound_arg, uint32_t pcm_arg)
      : identity(id), sound(sound_arg), pcm(pcm_arg), ring(id, Ring::kSlots) {}

  const Identity identity;
  const uint32_t sound;
  const uint32_t pcm;
  Ring ring;
  bool submitted = false;
};

namespace {
std::shared_ptr<Gh3PcmProducer::Binding> binding;
thread_local std::shared_ptr<Gh3PcmProducer::Binding> staged;

std::shared_ptr<Gh3PcmProducer::Binding> GetBinding() {
  std::lock_guard lock(binding_mutex);
  return binding;
}

struct CallbackRead {
  CallbackRead(std::shared_ptr<Gh3PcmProducer::Binding> owner, Ring::ReadTicket read)
      : binding(std::move(owner)), ticket(read) {}

  std::shared_ptr<Gh3PcmProducer::Binding> binding;
  Ring::ReadTicket ticket;
  gh3::pcm::RenderHandoff handoff;
  bool nominal_read = false;
  bool consumed = false;
};
std::shared_ptr<CallbackRead> assigned_helper_read;
thread_local std::shared_ptr<CallbackRead> callback_read;
}

std::recursive_mutex& Gh3PcmLifecycleMutex() { return lifecycle_mutex; }

Gh3PcmProducer::Gh3PcmProducer(bool enabled) : enabled_(enabled) {}
Gh3PcmProducer::~Gh3PcmProducer() {
  if (ticket_) ContractFailure("producer exited before publishing");
}
bool Gh3PcmProducer::Attach(uint32_t producer) {
  if (!enabled_) return false;
  std::lock_guard lock(binding_mutex);
  initializing_ = starting_producer == producer;
  if (binding && binding->identity.producer == producer) {
    binding_ = binding;
    remaining_in_poll_ = binding_->ring.WriteBudget();
  }
  return managed();
}
bool Gh3PcmProducer::Claim(uint32_t slot) {
  if (initializing_ || !remaining_in_poll_) return false;
  if (!binding_ || ticket_) ContractFailure("duplicate or detached writer");
  const auto expected = binding_->ring.ExpectedWriteSlot();
  if (slot != expected) ContractFailure("writer slot diverged", slot, expected);
  ticket_ = binding_->ring.TryWrite(binding_->identity, slot);
  if (ticket_) {
    --remaining_in_poll_;
  }
  return ticket_.has_value();
}
void Gh3PcmProducer::CheckWrite(uint32_t destination, uint32_t samples) {
  if (!binding_) return;
  if (!ticket_ || destination != binding_->pcm + kSlotBytes * ticket_->generation.slot()
      || samples != kSlotSamples) {
    ContractFailure("unexpected writer destination", destination, samples);
  }
}
void Gh3PcmProducer::Publish() {
  if (!binding_) return;
  if (!ticket_) ContractFailure("publish without credit");
  const auto published = *ticket_;
  if (!binding_->ring.Publish(published)) ContractFailure("duplicate publication");
  ticket_.reset();
  rex::audio::Gh3PcmWakeRenderWorker();
}
Gh3PcmStartup::Gh3PcmStartup(uint32_t producer)
    : producer_(Gh3PcmCreditsEnabled() ? producer : 0) {
  if (!producer_) return;
  std::lock_guard lock(binding_mutex);
  if (starting_producer || binding) ContractFailure("overlapping voice setup", producer);
  starting_producer = producer;
}
Gh3PcmStartup::~Gh3PcmStartup() {
  if (!producer_) return;
  staged.reset();
  std::lock_guard lock(binding_mutex);
  if (starting_producer == producer_) {
    starting_producer = 0;
  }
}

void Gh3PcmPrepareBind(uint32_t producer, uint32_t sound, uint32_t voice, uint32_t pcm_base,
                uint32_t bytes, uint32_t writer, uint32_t cursor, uint32_t counter,
                uint16_t stride, const uint8_t* pcm) {
  const bool zero = bytes == kSlotBytes * Ring::kSlots && pcm &&
                    std::all_of(pcm, pcm + bytes, [](uint8_t byte) { return byte == 0; });
  REXLOG_INFO("PCM bootstrap producer={:08x} voice={:08x} base={:08x} bytes={} writer={} cursor={} count={} stride={} zero={}",
              producer, voice, pcm_base, bytes, writer, cursor, counter, stride, zero);
  if (!Gh3PcmCreditsEnabled()) return;
  if (!producer || !sound || !voice || !pcm_base || !zero || writer != 0 || cursor != 0
      || stride != 24) {
    ContractFailure("unverified initial PCM", writer, cursor);
  }
  std::lock_guard lock(binding_mutex);
  if (starting_producer != producer || binding || staged || ++last_epoch == 0) {
    ContractFailure("voice startup identity or epoch exhausted");
  }
  staged = std::make_shared<Gh3PcmProducer::Binding>(
      Identity{last_epoch, voice, producer}, sound, pcm_base);
}
void Gh3PcmCheckProducerClock(uint32_t event_driven, uint32_t handle, uint32_t interval) {
  REXLOG_INFO("PCM FMOD clock event={} handle={:08x} interval={}", event_driven, handle, interval);
  if (Gh3PcmCreditsEnabled() && (event_driven || handle || !interval)) {
    ContractFailure("FMOD producer lacks timed polling", event_driven, interval);
  }
}

void Gh3PcmFinishBind(bool success) {
  if (!staged) return;
  if (!success) {
    REXLOG_ERROR("PCM source submission or start failed");
    staged.reset();
    return;
  }
  std::lock_guard lock(binding_mutex);
  if (!staged->submitted || binding || staged->identity.producer != starting_producer) {
    ContractFailure("voice active without successful descriptor");
  }
  binding = std::move(staged);
  starting_producer = 0;
  REXLOG_INFO("PCM armed epoch={} after descriptor and start", binding->identity.epoch);
  rex::audio::Gh3PcmWakeRenderWorker();
}

void Gh3PcmCheckSubmit(uint32_t voice, uint32_t pcm_base, uint32_t bytes) {
  if (!Gh3PcmCreditsEnabled()) return;
  auto current = staged ? staged : GetBinding();
  if (!current || current->identity.voice != voice) return;
  if (current->pcm != pcm_base || bytes != kSlotBytes * Ring::kSlots || current->submitted) {
    ContractFailure("unexpected source descriptor", pcm_base, bytes);
  }
  current->submitted = true;
}
void Gh3PcmClose(uint32_t producer) {
  if (!Gh3PcmCreditsEnabled()) return;
  auto current = GetBinding();
  if (current && current->identity.producer == producer) current->ring.Close();
}
void Gh3PcmBeforeFree(uint32_t sound) {
  if (!Gh3PcmCreditsEnabled()) return;
  auto current = GetBinding();
  if (current && current->sound == sound && !current->ring.Drained()) {
    ContractFailure("sound freed before drain", sound);
  }
}
void Gh3PcmClosed(uint32_t producer) {
  if (!Gh3PcmCreditsEnabled()) return;
  std::lock_guard lock(binding_mutex);
  if (!binding || binding->identity.producer != producer) return;
  if (!binding->ring.Drained()) ContractFailure("voice closed before drain", producer);
  const auto stats = binding->ring.stats();
  REXLOG_INFO("PCM closed epoch={} granted={} claimed={} published={} read={}",
              binding->identity.epoch, stats.granted, stats.claimed, stats.published, stats.read);
  binding.reset();
  rex::audio::Gh3PcmWakeRenderWorker();
}

void Gh3PcmCheckRetired(uint32_t producer, uint32_t result) {
  if (!Gh3PcmCreditsEnabled()) return;
  auto current = GetBinding();
  if (current && current->identity.producer == producer) {
    ContractFailure("guest retirement did not drain", producer, result);
  }
}

Gh3PcmCallback::Gh3PcmCallback(bool managed_client) {
  if (!managed_client) return;
  lifecycle_ = std::unique_lock(lifecycle_mutex, std::try_to_lock);
  if (!lifecycle_.owns_lock()) {
    admitted_ = false;
    return;
  }
  auto current = GetBinding();
  if (!current) return;
  if (!current->submitted) ContractFailure("voice active before descriptor");
  auto read = current->ring.TryRead(current->identity);
  if (!read) {
    lifecycle_.unlock();
    admitted_ = false;
    return;
  }
  if (callback_read) ContractFailure("nested render callback");
  callback_read = std::make_shared<CallbackRead>(std::move(current), *read);
}
Gh3PcmCallback::~Gh3PcmCallback() {
  if (!lifecycle_.owns_lock() || !callback_read) return;
  const auto& read = *callback_read;
  if (!read.binding->ring.FinishRead(read.ticket, read.consumed)) {
    ContractFailure("read lease completion");
  }
  callback_read.reset();
}
void Gh3PcmCheckRead(uint32_t pcm_base, uint32_t offset, uint32_t target) {
  if (!Gh3PcmCreditsEnabled()) return;
  if (!callback_read) {
    auto current = GetBinding();
    if (current && pcm_base == current->pcm) ContractFailure("read outside admitted callback");
    return;
  }
  auto& read = *callback_read;
  if (pcm_base != read.binding->pcm) return;
  const bool nominal = offset == read.ticket.head.slot() * kSlotSamples && !read.consumed;
  const bool boundary = offset == 0 && read.ticket.head.slot() == Ring::kSlots - 1 && read.consumed;
  if (target != 0x827C2100 || (!nominal && !boundary)) {
    ContractFailure("unexpected PCM footprint", offset, target);
  }
  if (nominal) read.nominal_read = true;
}
void Gh3PcmAdvance(uint32_t voice, uint32_t samples, uint32_t counter) {
  if (!callback_read || callback_read->ticket.identity.voice != voice) return;
  auto& read = *callback_read;
  if (samples == 0) return;
  if (!read.nominal_read || read.consumed || samples != kSlotSamples) {
    ContractFailure("unexpected PCM voice advance", samples, counter);
  }
  read.consumed = true;
}

void Gh3PcmBeginHandoff(uint32_t device, uint32_t helper_mode) {
  if (!callback_read) return;
  std::lock_guard lock(binding_mutex);
  if (helper_mode != 1 || assigned_helper_read || !callback_read->handoff.Arm(device)) {
    ContractFailure("unexpected XAudio helper setup", device, helper_mode);
  }
  assigned_helper_read = callback_read;
}

Gh3PcmHelper::Gh3PcmHelper(uint32_t device) {
  if (!Gh3PcmCreditsEnabled()) return;
  std::shared_ptr<CallbackRead> assignment;
  {
    std::lock_guard lock(binding_mutex);
    assignment = assigned_helper_read;
  }
  if (!assignment) return;  // Early XAudio work before the FMOD ring exists.
  if (callback_read || !assignment->handoff.Take(device)) {
    ContractFailure("helper claimed wrong or duplicate lease", device);
  }
  device_ = device;
  callback_read = std::move(assignment);
}

Gh3PcmHelper::~Gh3PcmHelper() {
  if (!device_) return;
  auto completed = std::exchange(callback_read, nullptr);
  if (!completed || !completed->handoff.Finish(device_)) {
    ContractFailure("helper finished without a lease", device_);
  }
}

void Gh3PcmEndHandoff(uint32_t device, uint32_t status) {
  if (!callback_read) return;
  std::lock_guard lock(binding_mutex);
  if (status != 0 || assigned_helper_read != callback_read ||
      !callback_read->handoff.Completed(device)) {
    ContractFailure("callback wait did not certify helper completion", device, status);
  }
  assigned_helper_read.reset();
}
