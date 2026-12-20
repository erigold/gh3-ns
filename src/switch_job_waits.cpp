#include "switch_job_waits.h"

#include <rex/cvar.h>

extern "C" {
#include <switch/kernel/svc.h>
}

REXCVAR_DEFINE_BOOL(gh3_recovery_worker_wait, false, "GH3",
                    "Espera dos workers quando as listas da fila estão vazias");
REXCVAR_DEFINE_UINT32(gh3_recovery_vblank_step, 0, "GH3",
                      "Sobrescreve game_lock_framerate (1 -> N, 0 = original) em sub_822BF0F8");
REXCVAR_DEFINE_BOOL(gh3_recovery_defer_idle_pump, false, "GH3",
                    "Executa sub_822CA1B8 depois de vblank_gate (antes da espera de generation)");
REXCVAR_DEFINE_BOOL(gh3_recovery_render_gen_wait, true, "GH3",
                    "Substitui o spin em loc_822BF1A8 (sub_822BF0F8) por svcWaitForAddress (D2)");
REXCVAR_DEFINE_BOOL(gh3_d6_vblank_signed_clamp, true, "GH3",
                    "D6: fix unsigned underflow (tgt - cur > 2) in sub_822BF0F8 when late");

namespace gh3::jobs {
namespace {

alignas(std::atomic_ref<uint32_t>::required_alignment) uint32_t completion_epoch = 0;
alignas(std::atomic_ref<uint32_t>::required_alignment) uint32_t queue_epoch = 0;
alignas(std::atomic_ref<uint32_t>::required_alignment) uint32_t render_gen_epoch = 0;
std::atomic<bool> completion_waiting{false};
std::atomic<unsigned> queue_sleepers{0};
std::atomic<unsigned> render_gen_sleepers{0};

}  // namespace

uint32_t CompletionTicket() { return std::atomic_ref(completion_epoch).load(); }

void WaitForCompletion(uint32_t ticket) {
  bool expected = false;
  if (!completion_waiting.compare_exchange_strong(expected, true)) return;
  // A comparação do kernel cobre a publicação entre a consulta e a espera.
  if (CompletionTicket() == ticket) {
    svcWaitForAddress(&completion_epoch, ArbitrationType_WaitIfEqual,
                      static_cast<int32_t>(ticket), 1'000'000);
  }
  completion_waiting.store(false);
}

void NotifyCompletion() {
  std::atomic_ref(completion_epoch).fetch_add(1);
  if (completion_waiting.load()) svcSignalToAddress(&completion_epoch, SignalType_Signal, 0, 1);
}

bool WorkerWaitEnabled() { return REXCVAR_GET(gh3_recovery_worker_wait); }

uint32_t VblankStepOverride() { return REXCVAR_GET(gh3_recovery_vblank_step); }

bool DeferIdlePumpEnabled() { return REXCVAR_GET(gh3_recovery_defer_idle_pump); }

uint32_t QueueTicket() { return std::atomic_ref(queue_epoch).load(); }

void WaitForQueue(uint32_t ticket) {
  queue_sleepers.fetch_add(1);
  if (QueueTicket() == ticket) {
    svcWaitForAddress(&queue_epoch, ArbitrationType_WaitIfEqual,
                      static_cast<int32_t>(ticket), 5'000'000);
  }
  queue_sleepers.fetch_sub(1);
}

void NotifyQueue() {
  std::atomic_ref(queue_epoch).fetch_add(1);
  if (queue_sleepers.load()) svcSignalToAddress(&queue_epoch, SignalType_Signal, 0, -1);
}

uint32_t RenderGenTicket() {
  return std::atomic_ref(render_gen_epoch).load(std::memory_order_seq_cst);
}

void WaitForRenderGen(uint32_t ticket) {
  if (!REXCVAR_GET(gh3_recovery_render_gen_wait)) return;
  render_gen_sleepers.fetch_add(1, std::memory_order_seq_cst);
  if (std::atomic_ref(render_gen_epoch).load(std::memory_order_seq_cst) == ticket) {
    svcWaitForAddress(&render_gen_epoch, ArbitrationType_WaitIfEqual,
                      static_cast<int32_t>(ticket), 5'000'000);
  }
  render_gen_sleepers.fetch_sub(1, std::memory_order_release);
}

void NotifyRenderGen() {
  std::atomic_ref(render_gen_epoch).fetch_add(1, std::memory_order_seq_cst);
  if (render_gen_sleepers.load(std::memory_order_seq_cst) != 0) {
    svcSignalToAddress(&render_gen_epoch, SignalType_Signal, 0, -1);
  }
}

bool VblankSignedClampEnabled() { return REXCVAR_GET(gh3_d6_vblank_signed_clamp); }

}  // namespace gh3::jobs
