// SPDX-License-Identifier: GPL-3.0-or-later
// switch_controller_applet.h - minimal native Change Grip/Order integration for
// Guitar Hero III local multiplayer on Nintendo Switch.
//
// In GH3 (default.xex), GetActiveControllers (0x82103A18) is called exclusively
// by scripts\guitar\menu\menu_select_controller.qb (entered from MULTIPLAYER
// and CO-OP CAREER, never during single-player menus or active gameplay).
// When fewer than 2 players are connected on entry, this hook invokes libnx's
// native hidLaShowControllerSupport(2, 2) once per menu visit, then refreshes
// Npad slots and neutralizes held buttons on return.

#pragma once

#include <cstdint>

#ifndef GH3_APPLET_GATE_ONLY
#include <atomic>
#include <chrono>
#include <mutex>

#include <rex/hook.h>
#include <rex/input/input_system.h>
#include <rex/logging.h>
#include <rex/ppc/context.h>
#include <rex/runtime.h>
#include <rex/system/function_dispatcher.h>
#endif

namespace gh3::controller_applet {

inline constexpr uint32_t kGetActiveControllers = 0x82103A18;

// Pure state machine governing once-per-menu-visit applet triggering.
// Host-testable with synthetic monotonic timestamps.
class AppletGate {
 public:
  static constexpr int64_t kVisitResetNs = 1'500'000'000LL;  // 1.5 s

  bool ShouldPrompt(int64_t now_ns, bool p1_connected, bool p2_connected) {
    if (has_last_call_ && (now_ns - last_call_ns_) > kVisitResetNs) {
      prompted_this_visit_ = false;
    }
    has_last_call_ = true;
    last_call_ns_ = now_ns;
    if (prompted_this_visit_) {
      return false;
    }
    prompted_this_visit_ = true;
    return !(p1_connected && p2_connected);
  }

  // Called right after the blocking applet returns so time spent inside the
  // system UI does not expire kVisitResetNs and immediately reopen on cancel.
  void MarkPostApplet(int64_t now_ns) {
    has_last_call_ = true;
    last_call_ns_ = now_ns;
    prompted_this_visit_ = true;
  }

  void Reset() {
    has_last_call_ = false;
    prompted_this_visit_ = false;
    last_call_ns_ = 0;
  }

 private:
  bool has_last_call_ = false;
  bool prompted_this_visit_ = false;
  int64_t last_call_ns_ = 0;
};

}  // namespace gh3::controller_applet

#ifndef GH3_APPLET_GATE_ONLY
namespace gh3::controller_applet {
using rex::X_RESULT;
#ifdef __SWITCH__
inline std::atomic<rex::Runtime*> g_runtime{nullptr};
inline std::mutex g_gate_mutex;
inline AppletGate g_gate;

inline int64_t MonotonicNowNs() {
  return std::chrono::duration_cast<std::chrono::nanoseconds>(
             std::chrono::steady_clock::now().time_since_epoch())
      .count();
}

inline void Install(rex::Runtime* runtime) {
  g_runtime.store(runtime, std::memory_order_release);
  {
    std::lock_guard<std::mutex> lock(g_gate_mutex);
    g_gate.Reset();
  }
  auto* dispatcher = runtime ? runtime->function_dispatcher() : nullptr;
  const bool present = dispatcher && dispatcher->GetFunction(kGetActiveControllers) != nullptr;
  REXLOG_INFO("controller applet: hook on GetActiveControllers ({:08X}) installed={}",
              kGetActiveControllers, present);
}

inline void Shutdown() {
  g_runtime.store(nullptr, std::memory_order_release);
}

inline void MaybeShowNativeApplet() {
  rex::Runtime* runtime = g_runtime.load(std::memory_order_acquire);
  if (!runtime) return;
  auto* input = static_cast<rex::input::InputSystem*>(runtime->input_system());
  if (!input) return;

  bool should_prompt = false;
  {
    std::lock_guard<std::mutex> lock(g_gate_mutex);
    const bool p1 = input->GetState(0, nullptr) == X_ERROR_SUCCESS;
    const bool p2 = input->GetState(1, nullptr) == X_ERROR_SUCCESS;
    should_prompt = g_gate.ShouldPrompt(MonotonicNowNs(), p1, p2);
  }
  if (!should_prompt) return;

  uint8_t players = 0;
  const bool ok = input->ShowControllerSupport(2, 2, &players);
  {
    std::lock_guard<std::mutex> lock(g_gate_mutex);
    g_gate.MarkPostApplet(MonotonicNowNs());
  }
  REXLOG_INFO("controller applet: completed ok={} players={}", ok, int(players));
}
#else
inline void Install(rex::Runtime*) {}
inline void Shutdown() {}
inline void MaybeShowNativeApplet() {}
#endif

}  // namespace gh3::controller_applet

extern "C" void __imp__sub_82103A18(PPCContext& ctx, uint8_t* base);

REX_HOOK_RAW(sub_82103A18) {
  gh3::controller_applet::MaybeShowNativeApplet();
  __imp__sub_82103A18(ctx, base);
}
#endif
