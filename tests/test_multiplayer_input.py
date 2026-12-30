"""Phase 10.1: Host verification for 2-player local multiplayer input, independent
motion sensors, SlotAssignment disconnect/reconnect stability, global TOML config
compatibility, and Change Grip/Order AppletGate logic.
"""
from __future__ import annotations

import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SDK_INCLUDE = ROOT / "sdk" / "include"
SDK_SRC_INPUT = ROOT / "sdk" / "src" / "input"
PATCH_0022 = ROOT / "patches" / "rexglue-local" / "0022-xinput-multiplayer-input.patch"

STUB_HID_H = r"""
#pragma once
#include <cstdint>
using u32 = uint32_t;
using u64 = uint64_t;
struct HidVector { float x, y, z; };
struct HidDirectionState { float direction[3][3]; };
enum { HidSixAxisSensorAttribute_IsConnected = 1u << 0 };
struct HidSixAxisSensorState {
  u64 delta_time;
  u64 sampling_number;
  HidVector acceleration;
  HidVector angular_velocity;
  HidVector angle;
  HidDirectionState direction;
  u32 attributes;
  u32 reserved;
};
"""

STUB_INPUT_H = r"""
#pragma once
#include <cstdint>
namespace rex::input {
constexpr uint8_t XINPUT_DEVTYPE_GAMEPAD = 0x01;
constexpr uint16_t X_INPUT_GAMEPAD_DPAD_UP = 0x0001;
constexpr uint16_t X_INPUT_GAMEPAD_DPAD_DOWN = 0x0002;
constexpr uint16_t X_INPUT_GAMEPAD_DPAD_LEFT = 0x0004;
constexpr uint16_t X_INPUT_GAMEPAD_DPAD_RIGHT = 0x0008;
constexpr uint16_t X_INPUT_GAMEPAD_START = 0x0010;
constexpr uint16_t X_INPUT_GAMEPAD_BACK = 0x0020;
constexpr uint16_t X_INPUT_GAMEPAD_LEFT_SHOULDER = 0x0100;
constexpr uint16_t X_INPUT_GAMEPAD_RIGHT_SHOULDER = 0x0200;
constexpr uint16_t X_INPUT_GAMEPAD_A = 0x1000;
constexpr uint16_t X_INPUT_GAMEPAD_B = 0x2000;
constexpr uint16_t X_INPUT_GAMEPAD_X = 0x4000;
constexpr uint16_t X_INPUT_GAMEPAD_Y = 0x8000;
struct X_INPUT_GAMEPAD {
  uint16_t buttons = 0;
  uint8_t left_trigger = 0;
  uint8_t right_trigger = 0;
  int16_t thumb_lx = 0;
  int16_t thumb_ly = 0;
  int16_t thumb_rx = 0;
  int16_t thumb_ry = 0;
};
struct X_INPUT_STATE {
  uint32_t packet_number = 0;
  X_INPUT_GAMEPAD gamepad{};
};
struct X_INPUT_VIBRATION {
  uint16_t left_motor_speed = 0;
  uint16_t right_motor_speed = 0;
};
struct X_INPUT_CAPABILITIES {
  uint8_t type = 0;
  uint8_t sub_type = 0;
  uint16_t flags = 0;
  X_INPUT_GAMEPAD gamepad{};
  X_INPUT_VIBRATION vibration{};
};
}  // namespace rex::input
"""

TEST_HARNESS_CPP = r"""
#include <cassert>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <vector>

#include <rex/input/device_assignment.h>
#include <rex/input/guitar_alt.h>
#include <rex/input/guitar_motion.h>
#include <rex/input/switch/guitar_motion_sensor.h>

#define GH3_APPLET_GATE_ONLY 1
#include "switch_controller_applet.h"

using namespace rex::input;
using namespace rex::input::nx;

static int16_t DegToCarrier(double deg) {
  const double clamped = std::clamp(deg, -90.0, 90.0);
  return static_cast<int16_t>(std::lround(clamped * 32767.0 / 90.0));
}

static void CheckGlobalConfigAppliesToP1AndP2() {
  for (uint32_t u : {0u, 1u}) {
    assert(ResolveGuitarControlMode("", false, u) == GuitarControlMode::kController);
    assert(ResolveGuitarControlMode("", true, u) == GuitarControlMode::kGuitarStrumming);
    assert(ResolveGuitarControlMode("controller", true, u) == GuitarControlMode::kController);
    assert(ResolveGuitarControlMode("guitar_strumming", false, u) == GuitarControlMode::kGuitarStrumming);
    assert(ResolveGuitarControlMode("guitar_tap", false, u) == GuitarControlMode::kGuitarTap);
    assert(UseGuitarAlt(true, u));
    assert(!UseGuitarAlt(false, u));
  }
  // Slots 2 and 3 stay Controller (GH3 is 2-player max).
  for (uint32_t u : {2u, 3u}) {
    assert(ResolveGuitarControlMode("guitar_tap", true, u) == GuitarControlMode::kController);
    assert(ResolveGuitarControlMode("guitar_strumming", true, u) == GuitarControlMode::kController);
    assert(!UseGuitarAlt(true, u));
  }
}

static void CheckSlotAssignmentDisconnectReconnect() {
  SlotAssignment assign;
  DeviceInfo p1{};
  p1.id = DeviceId(0x000100004E580000ULL);
  p1.ordinal = 0;
  p1.synthetic = false;
  DeviceInfo p2{};
  p2.id = DeviceId(0x000200004E580001ULL);
  p2.ordinal = 1;
  p2.synthetic = false;

  // Both connected -> independent user 0 and user 1.
  assign.OnDevicesChanged({p1, p2});
  std::vector<DeviceId> u0, u1;
  assign.DevicesForUser(0, u0);
  assign.DevicesForUser(1, u1);
  assert(u0.size() == 1 && u0[0] == p1.id);
  assert(u1.size() == 1 && u1[0] == p2.id);

  // P1 disconnects -> P2 stays on user 1 (never promoted to user 0).
  assign.OnDevicesChanged({p2});
  assign.DevicesForUser(0, u0);
  assign.DevicesForUser(1, u1);
  assert(u0.empty());
  assert(u1.size() == 1 && u1[0] == p2.id);

  // P1 reconnects with new DeviceId, same ordinal 0 -> returns cleanly to user 0.
  DeviceInfo p1_reconn = p1;
  p1_reconn.id = DeviceId(0x000300004E580000ULL);
  assign.OnDevicesChanged({p1_reconn, p2});
  assign.DevicesForUser(0, u0);
  assign.DevicesForUser(1, u1);
  assert(u0.size() == 1 && u0[0] == p1_reconn.id);
  assert(u1.size() == 1 && u1[0] == p2.id);
}

static void CheckThreeModesIndependentPerPlayer() {
  // 1) Controller: independent frets & buttons
  X_INPUT_STATE p1_ctrl{}, p2_ctrl{};
  p1_ctrl.gamepad.left_trigger = 255;  // Green
  p2_ctrl.gamepad.buttons = X_INPUT_GAMEPAD_LEFT_SHOULDER;  // Red
  assert(p1_ctrl.gamepad.left_trigger == 255 && p2_ctrl.gamepad.left_trigger == 0);
  assert(p1_ctrl.gamepad.buttons == 0 && p2_ctrl.gamepad.buttons == X_INPUT_GAMEPAD_LEFT_SHOULDER);

  // 2) Guitar Strumming: independent frets, strum, whammy, star power
  X_INPUT_STATE p1_raw{}, p2_raw{};
  p1_raw.gamepad.buttons = X_INPUT_GAMEPAD_A | X_INPUT_GAMEPAD_DPAD_DOWN;
  p2_raw.gamepad.buttons = X_INPUT_GAMEPAD_B | X_INPUT_GAMEPAD_DPAD_UP;
  const auto p1_strum = GuitarAltState(p1_raw, {32767, 24000});
  const auto p2_strum = GuitarAltState(p2_raw, {kGuitarAltRestRy, 0});
  assert(p1_strum.gamepad.buttons == (X_INPUT_GAMEPAD_A | X_INPUT_GAMEPAD_DPAD_DOWN));
  assert(p2_strum.gamepad.buttons == (X_INPUT_GAMEPAD_B | X_INPUT_GAMEPAD_DPAD_UP));
  assert(p1_strum.gamepad.thumb_ry == 32767);
  assert(p2_strum.gamepad.thumb_ry == kGuitarAltRestRy);
  assert(p1_strum.gamepad.thumb_rx > p2_strum.gamepad.thumb_rx);

  // 3) Guitar Tap: independent frets (no strum) + independent Star Power & Whammy injection
  X_INPUT_STATE p1_tap_raw{}, p2_tap_raw{};
  p1_tap_raw.gamepad.left_trigger = 255;  // Green chord
  p1_tap_raw.gamepad.buttons = X_INPUT_GAMEPAD_LEFT_SHOULDER;  // Red chord
  p2_tap_raw.gamepad.right_trigger = 255;  // Blue
  const auto p1_tap = GuitarTapState(p1_tap_raw, {32767, 0});       // P1 Star Power only
  const auto p2_tap = GuitarTapState(p2_tap_raw, {kGuitarAltRestRy, 25000});  // P2 Whammy only
  assert((p1_tap.gamepad.buttons & X_INPUT_GAMEPAD_BACK) != 0);
  assert((p2_tap.gamepad.buttons & X_INPUT_GAMEPAD_BACK) == 0);
  assert(p1_tap.gamepad.thumb_rx == 0);
  assert(p2_tap.gamepad.thumb_rx > 13000);
}

static void CheckIndependentDualMotionAndCalibration() {
  // Test all three sensitivity levels (0.50, 1.00, 2.00) with two completely
  // independent SyntheticDualGuitarMotion pipelines (same global settings,
  // independent per-player calibration, Whammy, Star Power, and disconnect).
  for (double sens : {0.50, 1.00, 2.00}) {
    const double sp_deg = ApplyStarPowerSensitivity(25.0, sens);
    const auto wh_range = ApplyWhammySensitivity({10.0, 30.0}, sens);
    SyntheticDualGuitarMotion p1(sp_deg, wh_range, true, true);
    SyntheticDualGuitarMotion p2(sp_deg, wh_range, true, true);

    X_INPUT_GAMEPAD neutral{};
    uint64_t t = 1'000'000'000ULL;
    // Calibrate both P1 and P2 independently at rest (~320 ms).
    for (int i = 0; i < 20; ++i) {
      t += 16'000'000ULL;
      const auto o1 = p1.Update(neutral, t);
      const auto o2 = p2.Update(neutral, t);
      assert(o1.ry == kGuitarAltRestRy && o1.whammy == 0);
      assert(o2.ry == kGuitarAltRestRy && o2.whammy == 0);
    }

    // 1) P1 Whammy active while P2 remains at rest.
    X_INPUT_GAMEPAD wh_active{};
    wh_active.thumb_lx = DegToCarrier(wh_range.full_deg + 5.0);
    t += 16'000'000ULL;
    auto o1 = p1.Update(wh_active, t);
    auto o2 = p2.Update(neutral, t);
    assert(o1.whammy > 10000 && o1.ry == kGuitarAltRestRy);
    assert(o2.whammy == 0 && o2.ry == kGuitarAltRestRy);

    // 2) P2 Whammy active while P1 returns to rest.
    t += 16'000'000ULL;
    o1 = p1.Update(neutral, t);
    o2 = p2.Update(wh_active, t);
    assert(o1.whammy == 0);
    assert(o2.whammy > 10000);

    // 3) Simultaneous Whammy on both P1 and P2.
    t += 16'000'000ULL;
    o1 = p1.Update(wh_active, t);
    o2 = p2.Update(wh_active, t);
    assert(o1.whammy > 10000 && o2.whammy > 10000);

    // 4) P1 disconnects (Reset) while P2 continues active Whammy uninterrupted.
    p1.Reset();
    t += 16'000'000ULL;
    o2 = p2.Update(wh_active, t);
    assert(o2.whammy > 10000);

    // 5) P1 reconnects and recalibrates cleanly while P2 returns to neutral.
    for (int i = 0; i < 20; ++i) {
      t += 16'000'000ULL;
      o1 = p1.Update(neutral, t);
      o2 = p2.Update(neutral, t);
      assert(o1.whammy == 0 && o1.ry == kGuitarAltRestRy);
      assert(o2.whammy == 0 && o2.ry == kGuitarAltRestRy);
    }

    // 6) Exclusive Star Power on P1 only, then P2 only, then simultaneous.
    X_INPUT_GAMEPAD sp_active{};
    sp_active.thumb_ly = DegToCarrier(sp_deg + 5.0);
    t += 16'000'000ULL;
    o1 = p1.Update(sp_active, t);
    o2 = p2.Update(neutral, t);
    assert(o1.ry == 32767 && o2.ry == kGuitarAltRestRy);

    // Return P1 to neutral, trigger P2 Star Power only.
    t += 16'000'000ULL;
    o1 = p1.Update(neutral, t);
    o2 = p2.Update(sp_active, t);
    assert(o1.ry == kGuitarAltRestRy && o2.ry == 32767);

    // Return P2 to neutral, then trigger simultaneous Star Power on both.
    t += 16'000'000ULL;
    p1.Update(neutral, t);
    p2.Update(neutral, t);
    t += 16'000'000ULL;
    o1 = p1.Update(sp_active, t);
    o2 = p2.Update(sp_active, t);
    assert(o1.ry == 32767 && o2.ry == 32767);
  }
}

static void CheckAppletGate() {
  gh3::controller_applet::AppletGate gate;
  int64_t t = 10'000'000'000LL;

  // Both connected on fresh visit -> never opens applet.
  assert(!gate.ShouldPrompt(t, true, true));
  assert(!gate.ShouldPrompt(t + 33'000'000LL, true, true));

  // Leave menu (> 1.5 s gap), re-enter with only P1 -> opens applet ONCE.
  t += 2'000'000'000LL;
  assert(gate.ShouldPrompt(t, true, false));

  // Simulate user spending 10 s inside Change Grip/Order and cancelling.
  t += 10'000'000'000LL;
  gate.MarkPostApplet(t);
  // Next frames in menu_select_controller.qb loop must NOT reopen applet.
  assert(!gate.ShouldPrompt(t + 33'000'000LL, true, false));
  assert(!gate.ShouldPrompt(t + 66'000'000LL, true, false));

  // User returns to Main Menu for 2 s, re-enters Multiplayer with still 1 pad -> prompts again.
  t += 2'000'000'000LL;
  assert(gate.ShouldPrompt(t, true, false));
}

int main() {
  CheckGlobalConfigAppliesToP1AndP2();
  CheckSlotAssignmentDisconnectReconnect();
  CheckThreeModesIndependentPerPlayer();
  CheckIndependentDualMotionAndCalibration();
  CheckAppletGate();
  std::puts("MULTIPLAYER_INPUT_HOST_TESTS_PASS");
  return 0;
}
"""


def test_multiplayer_input_cpp_suite(tmp_path: Path):
    inc = tmp_path / "inc"
    (inc / "switch" / "services").mkdir(parents=True)
    (inc / "rex" / "input").mkdir(parents=True)
    (inc / "switch" / "services" / "hid.h").write_text(STUB_HID_H)
    (inc / "rex" / "input" / "input.h").write_text(STUB_INPUT_H)

    src = tmp_path / "test_mp.cpp"
    src.write_text(TEST_HARNESS_CPP)
    exe = tmp_path / "test_mp"
    subprocess.run(
        [
            "c++",
            "-std=c++20",
            f"-I{inc}",
            f"-I{SDK_INCLUDE}",
            f"-I{ROOT / 'src'}",
            str(src),
            str(SDK_SRC_INPUT / "device_assignment.cpp"),
            "-o",
            str(exe),
        ],
        check=True,
    )
    out = subprocess.run([str(exe)], capture_output=True, text=True, check=True)
    assert "MULTIPLAYER_INPUT_HOST_TESTS_PASS" in out.stdout


def test_patch_0022_present_and_tracked():
    assert PATCH_0022.is_file(), "0022-xinput-multiplayer-input.patch missing"
    series = (ROOT / "patches" / "rexglue-local" / "series").read_text().splitlines()
    assert "0022-xinput-multiplayer-input.patch" in series
    patch_txt = PATCH_0022.read_text()
    assert "kMaxGuitarControlUsers" in patch_txt
    assert "ShowControllerSupport" in patch_txt
    assert "hidLaShowControllerSupport" in patch_txt
    assert "ClearSlot" in patch_txt
