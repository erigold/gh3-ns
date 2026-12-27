// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <cstdint>

namespace gh3::native::async_gate {

// Hybrid sync/async gate for runtime shader translation, pipeline creation, and
// deferred SD-card cache persistence during active gameplay.
//
// During boot, menus, loading screens, and the initial frame burst of a new 3D
// venue, compilation stays synchronous so the stage, highway, frets, and notes
// are 100% visible from the first gameplay frame. Once steady high-draw 3D
// gameplay has rendered continuously without a synchronous compile burst, the
// gate arms async compilation on the Core-2-isolated worker threads and defers
// SD card cache writes until gameplay ends (results, pause, loading, or exit),
// so late-triggered effects (note-hit flames, sustains, Star Power, camera cuts)
// neither stall the GPU ring thread nor starve guest audio streaming.
struct Gate {
  static constexpr uint32_t kArmDrawThreshold = 250;
  static constexpr uint32_t kDisarmDrawThreshold = 150;
  static constexpr uint32_t kSteadyFramesToArm = 60;      // ~2.0 s at 30 FPS
  static constexpr uint32_t kLowDrawFramesToDisarm = 10;  // ~0.33 s loading/transition

  bool armed = false;
  uint32_t steady_frames = 0;
  uint32_t low_draw_frames = 0;

  bool AsyncActive() const { return armed; }

  void Reset() {
    armed = false;
    steady_frames = 0;
    low_draw_frames = 0;
  }

  void OnSwap(uint32_t frame_draws, uint32_t sync_compiles_this_frame) {
    if (!armed) {
      if (frame_draws >= kArmDrawThreshold && sync_compiles_this_frame == 0) {
        if (++steady_frames >= kSteadyFramesToArm) {
          armed = true;
          low_draw_frames = 0;
        }
      } else {
        steady_frames = 0;
      }
      return;
    }

    if (frame_draws < kDisarmDrawThreshold) {
      if (++low_draw_frames >= kLowDrawFramesToDisarm) {
        armed = false;
        steady_frames = 0;
        low_draw_frames = 0;
      }
    } else {
      low_draw_frames = 0;
    }
  }
};

}  // namespace gh3::native::async_gate
