"""Phase 8.2.1: Guitar Tap mode (Class-7 native tap/chord/sustain + Joy-Con motion)."""

import os
from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT / "patches/rexglue-local"
LIBNX = Path(os.environ.get("DEVKITPRO", "/opt/devkitpro")) / "libnx/include"
FALLBACK_LIBNX = ROOT.parent / "gh3-ns-custom-songs/out/native-deps/root15/opt/devkitpro/libnx/include"


def _find_libnx() -> Path | None:
    for p in (LIBNX, FALLBACK_LIBNX):
        if (p / "switch/services/hid.h").is_file():
            return p
    return None


def _find_sdk_include() -> Path | None:
    for path in (
        ROOT / "out/p821/sdk/include",
        ROOT / "out/p82/sdk/include",
        ROOT / "out/sdk/include",
        ROOT / "sdk/include",
        ROOT.parent / "gh3-ns/sdk/include",
    ):
        if (path / "rex/input/input.h").is_file():
            return path
    return None


def test_guitar_tap_mode_resolution_state_and_motion(tmp_path):
    sdk = _find_sdk_include()
    libnx = _find_libnx()
    if sdk is None or libnx is None:
        pytest.skip("Requires local ReXGlue and libnx headers")

    for patch in (
        "0005-xinput-guitar-alt.patch",
        "0006-xinput-guitar-motion.patch",
        "0007-xinput-guitar-physical-motion.patch",
        "0008-xinput-guitar-quick-motion.patch",
        "0009-xinput-guitar-motion-recovery.patch",
        "0016-xinput-guitar-dual-motion.patch",
        "0019-xinput-guitar-independent-motion.patch",
        "0020-xinput-guitar-motion-sensitivity.patch",
        "0021-xinput-guitar-tap-mode.patch",
    ):
        subprocess.run(
            [
                "git",
                "apply",
                "--include=include/rex/input/guitar_alt.h",
                "--include=include/rex/input/guitar_motion.h",
                "--include=include/rex/input/switch/guitar_motion_sensor.h",
                str(PATCHES / patch),
            ],
            cwd=tmp_path,
            check=True,
        )

    lock_file = tmp_path / "sys/lock.h"
    lock_file.parent.mkdir()
    lock_file.write_text(
        "#pragma once\n"
        "#include <cstdint>\n"
        "using _LOCK_T = uint32_t;\n"
        "struct _LOCK_RECURSIVE_T { uint32_t lock; uint32_t counter; };\n"
    )

    source = tmp_path / "guitar_tap_mode.cpp"
    source.write_text(
        r"""
#include <rex/input/guitar_alt.h>
#include <rex/input/switch/guitar_motion_sensor.h>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>

using namespace rex::input;
using namespace rex::input::nx;

namespace {

int16_t DegToCarrier(double deg) {
  const double clamped = std::clamp(deg, -90.0, 90.0);
  return static_cast<int16_t>(std::lround(clamped * 32767.0 / 90.0));
}

// GH3 Class-7 analog stick length normalization (decompressed from qb.pab.xen control_whammy_pitchshift).
double GuestRightStickLength(int16_t rx) {
  const int byte_val = (static_cast<int>(rx) + 32767) / 256;
  const int centered = std::abs(byte_val - 128);
  if (centered <= 50) {
    return 0.0;
  }
  return static_cast<double>(centered - 50) / 77.0;
}

void CheckModeResolutionPrecedence() {
  // Legacy fallback when input_control_mode is empty/absent: never silently change old installs.
  assert(ResolveGuitarControlMode("", false, 0) == GuitarControlMode::kController);
  assert(ResolveGuitarControlMode("", true, 0) == GuitarControlMode::kGuitarStrumming);

  // Explicit input_control_mode strictly overrides legacy input_guitar_alt.
  assert(ResolveGuitarControlMode("controller", false, 0) == GuitarControlMode::kController);
  assert(ResolveGuitarControlMode("controller", true, 0) == GuitarControlMode::kController);
  assert(ResolveGuitarControlMode("guitar_strumming", false, 0) == GuitarControlMode::kGuitarStrumming);
  assert(ResolveGuitarControlMode("guitar_strumming", true, 0) == GuitarControlMode::kGuitarStrumming);
  assert(ResolveGuitarControlMode("guitar_tap", false, 0) == GuitarControlMode::kGuitarTap);
  assert(ResolveGuitarControlMode("guitar_tap", true, 0) == GuitarControlMode::kGuitarTap);

  // Unknown strings safely fall back to legacy input_guitar_alt.
  assert(ResolveGuitarControlMode("invalid", false, 0) == GuitarControlMode::kController);
  assert(ResolveGuitarControlMode("invalid", true, 0) == GuitarControlMode::kGuitarStrumming);

  // Non-primary players always stay Controller.
  assert(ResolveGuitarControlMode("guitar_tap", true, 1) == GuitarControlMode::kController);
  assert(ResolveGuitarControlMode("guitar_strumming", true, 1) == GuitarControlMode::kController);

  // Motion is supported in Guitar Strumming and Guitar Tap, never in Controller.
  assert(!ControlModeSupportsMotion(GuitarControlMode::kController));
  assert(ControlModeSupportsMotion(GuitarControlMode::kGuitarStrumming));
  assert(ControlModeSupportsMotion(GuitarControlMode::kGuitarTap));
}

void CheckGuitarTapWhammyAxis() {
  // Idle motion leaves thumb_rx untouched at 0 (rightlength == 0).
  assert(GuitarTapWhammyAxis(0) == 0);
  assert(GuitarTapWhammyAxis(-100) == 0);
  assert(GuestRightStickLength(GuitarTapWhammyAxis(0)) == 0.0);

  // Minimum active motion carrier produces strictly positive guest rightlength.
  const int16_t min_rx = GuitarTapWhammyAxis(1);
  assert(min_rx > 0);
  assert(GuestRightStickLength(min_rx) > 0.0);

  // Monotonically increasing across [1 .. 32767] and reaches full 1.0 at 32767.
  const int16_t mid_rx = GuitarTapWhammyAxis(16384);
  const int16_t max_rx = GuitarTapWhammyAxis(32767);
  assert(min_rx < mid_rx && mid_rx < max_rx);
  assert(std::abs(GuestRightStickLength(mid_rx) - 0.5) < 0.03);
  assert(std::abs(GuestRightStickLength(max_rx) - 1.0) < 1e-6);
}

void CheckGuitarTapStateChordsSustainsAndFallbacks() {
  // 1. 3-note chord (Green=LT, Red=LB, Yellow=RB) + Orange (A) + Blue (RT): preserved bit-for-bit,
  //    zero ghost strum bits or synthetic buttons injected at rest.
  X_INPUT_STATE raw{};
  raw.packet_number = 42;
  raw.gamepad.left_trigger = 255;   // Green (ZL)
  raw.gamepad.right_trigger = 255;  // Blue (ZR)
  raw.gamepad.buttons = X_INPUT_GAMEPAD_LEFT_SHOULDER | X_INPUT_GAMEPAD_RIGHT_SHOULDER | X_INPUT_GAMEPAD_A;
  raw.gamepad.thumb_lx = 0;
  raw.gamepad.thumb_ly = 0;
  raw.gamepad.thumb_rx = 0;
  raw.gamepad.thumb_ry = 0;

  const auto idle = GuitarTapState(raw, GuitarMotionOutput{});
  assert(idle.packet_number == 42);
  assert(idle.gamepad.left_trigger == 255);
  assert(idle.gamepad.right_trigger == 255);
  assert(idle.gamepad.buttons == raw.gamepad.buttons);
  assert(idle.gamepad.thumb_rx == 0);
  assert(idle.gamepad.thumb_ry == 0);

  // 2. Motion Star Power (ry == 32767) ORs X_INPUT_GAMEPAD_BACK without dropping any chord fret.
  GuitarMotionOutput sp_motion{};
  sp_motion.ry = 32767;
  const auto sp = GuitarTapState(raw, sp_motion);
  assert((sp.gamepad.buttons & raw.gamepad.buttons) == raw.gamepad.buttons);
  assert((sp.gamepad.buttons & X_INPUT_GAMEPAD_BACK) != 0);
  assert(sp.gamepad.left_trigger == 255 && sp.gamepad.right_trigger == 255);

  // 3. Motion Whammy injects right-stick X for Class-7 control_whammy_pitchshift while holding notes.
  GuitarMotionOutput wh_motion{};
  wh_motion.whammy = 32767;
  const auto wh = GuitarTapState(raw, wh_motion);
  assert(wh.gamepad.buttons == raw.gamepad.buttons);
  assert(std::abs(GuestRightStickLength(wh.gamepad.thumb_rx) - 1.0) < 1e-6);

  // 4. Physical fallback controls remain 100% preserved:
  //    - Physical right stick deflecting stronger than motion wins (both positive and negative).
  //    - Physical left stick Whammy (thumb_lx) passes straight through.
  //    - Physical Back/Select and D-Pad Star Power pass straight through.
  X_INPUT_STATE fallback = raw;
  fallback.gamepad.buttons = static_cast<uint16_t>(fallback.gamepad.buttons) |
                             X_INPUT_GAMEPAD_BACK | X_INPUT_GAMEPAD_DPAD_UP;
  fallback.gamepad.thumb_lx = -28000;
  fallback.gamepad.thumb_rx = -30000;
  GuitarMotionOutput mild_wh{};
  mild_wh.whammy = 8000;
  const auto fb = GuitarTapState(fallback, mild_wh);
  assert((fb.gamepad.buttons & X_INPUT_GAMEPAD_BACK) != 0);
  assert((fb.gamepad.buttons & X_INPUT_GAMEPAD_DPAD_UP) != 0);
  assert(fb.gamepad.thumb_lx == -28000);
  assert(fb.gamepad.thumb_rx == -30000);
}

void CheckGuitarTapMotionSensitivityAndReconnect() {
  // End-to-end check with SyntheticDualGuitarMotion at High (1.5) sensitivity under GuitarTapState.
  SyntheticDualGuitarMotion motion(
      ApplyStarPowerSensitivity(25.0, 1.5),
      ApplyWhammySensitivity({10.0, 30.0}, 1.5),
      true, true);
  X_INPUT_STATE raw{};
  raw.gamepad.left_trigger = 255;  // sustained Green note
  uint64_t now = 0;
  auto step = [&](double left_deg, double right_deg, int ticks) {
    raw.gamepad.thumb_ly = DegToCarrier(left_deg);
    raw.gamepad.thumb_lx = DegToCarrier(right_deg);
    GuitarMotionOutput out{};
    for (int i = 0; i < ticks; ++i) {
      now += 16'000'000;
      out = motion.Update(raw.gamepad, now);
    }
    return GuitarTapState(raw, out);
  };

  // Calibrate at rest: zero false triggers.
  const auto rest = step(0.0, 0.0, 25);
  assert((rest.gamepad.buttons & X_INPUT_GAMEPAD_BACK) == 0);
  assert(GuestRightStickLength(rest.gamepad.thumb_rx) == 0.0);

  // Small wrist jitter (6 deg): zero false triggers.
  const auto jitter = step(6.0, 6.0, 15);
  assert((jitter.gamepad.buttons & X_INPUT_GAMEPAD_BACK) == 0);
  assert(GuestRightStickLength(jitter.gamepad.thumb_rx) == 0.0);

  // Simultaneous Star Power tilt (23 deg > 21 deg threshold) + Whammy bend (25 deg) during sustain.
  const auto active = step(23.0, 25.0, 20);
  assert(active.gamepad.left_trigger == 255);
  assert((active.gamepad.buttons & X_INPUT_GAMEPAD_BACK) != 0);
  assert(GuestRightStickLength(active.gamepad.thumb_rx) > 0.9);

  // Disconnect/reset while raised: must NOT re-trigger until returned to neutral.
  motion.Reset();
  const auto after_reset = step(30.0, 25.0, 25);
  assert((after_reset.gamepad.buttons & X_INPUT_GAMEPAD_BACK) == 0);
  step(0.0, 0.0, 25);
  const auto rearmed = step(23.0, 20.0, 20);
  assert((rearmed.gamepad.buttons & X_INPUT_GAMEPAD_BACK) != 0);
  assert(GuestRightStickLength(rearmed.gamepad.thumb_rx) > 0.5);
}

void CheckAcceleratedWhammyAndGripReanchor() {
  PhysicalGuitarTilt wh({10.0, 30.0}, GuitarMotionAxis::kY, true, GuitarMotionGesture::kWhammy);
  uint64_t seq = 0;
  uint64_t now = 0;
  auto push = [&](double fused_deg, HidVector raw_accel, float gyro_y, int ticks) {
    for (int i = 0; i < ticks; ++i) {
      now += 16'000'000;
      auto s = GuitarSyntheticSixAxisImu(DegToCarrier(fused_deg), ++seq, 16'000'000, true,
                                         static_cast<float>(fused_deg));
      s.acceleration = raw_accel;
      s.angular_velocity.y = gyro_y;
      wh.Update(s, now);
    }
    return wh.Whammy(now);
  };

  // Calibrate at 0 deg (menu grip).
  assert(push(0.0, {0.0f, 0.0f, 1.0f}, 0.0f, 25) == 0);
  assert(wh.calibrated());

  // 1. Rapid wrist shake with high linear acceleration (2.0g raw accel) over > 300 ms:
  //    fused orientation MUST keep Whammy continuous with ZERO dropout and awaiting_neutral == false!
  for (int i = 0; i < 25; ++i) {
    const int16_t w = push(-28.0, {1.6f, 0.4f, 1.2f}, 0.8f, 1);
    assert(!wh.awaiting_neutral());
    if (i >= 5) {
      assert(w > 25000);
    }
  }

  // 2. Holding a steady Whammy bend for 1.5 s must NOT prematurely re-anchor.
  assert(push(-28.0, {0.0f, 0.0f, 1.0f}, 0.0f, 90) > 25000);

  // 3. Shifting to a new resting grip (-50 deg) and resting quietly for >= 3.2 s
  //    re-anchors rest_deg_ to -50 deg so Whammy returns to 0 and triggers cleanly from the new grip.
  assert(push(-50.0, {0.0f, 0.0f, 1.0f}, 0.0f, 210) == 0);
  assert(std::abs(wh.rest_deg() - (-50.0)) < 1.0);
  assert(push(-75.0, {1.5f, 0.0f, 1.0f}, 0.6f, 10) > 20000);

  // 4. After a real > 250 ms orientation dropout -> awaiting_neutral_, holding quietly for 0.6 s
  //    at a shifted neutral pose (-20 deg) recovers without permanent lockout!
  HidSixAxisSensorState bad{};
  bad.attributes = HidSixAxisSensorAttribute_IsConnected;
  for (int i = 0; i < 20; ++i) {
    now += 16'000'000;
    bad.sampling_number = ++seq;
    wh.Update(bad, now);
  }
  assert(wh.awaiting_neutral());
  assert(push(-20.0, {0.0f, 0.0f, 1.0f}, 0.0f, 40) == 0);
  assert(!wh.awaiting_neutral());
  assert(push(-45.0, {1.4f, 0.0f, 1.1f}, 0.5f, 10) > 20000);
}

void CheckExistingModesUnchanged() {
  // Guitar Strumming subtype 0x07 and GuitarAltState remain untouched.
  const auto caps = GuitarAltCapabilities();
  assert(caps.sub_type == 0x07);
  X_INPUT_STATE raw{};
  raw.gamepad.buttons = X_INPUT_GAMEPAD_A | X_INPUT_GAMEPAD_B | X_INPUT_GAMEPAD_DPAD_DOWN;
  raw.gamepad.thumb_rx = 12000;
  const auto strum = GuitarAltState(raw);
  assert(strum.gamepad.buttons == raw.gamepad.buttons);
  assert(strum.gamepad.thumb_rx == GuitarAltWhammy(12000));
  assert(strum.gamepad.thumb_ry == kGuitarAltRestRy);
}

}  // namespace

int main() {
  CheckModeResolutionPrecedence();
  CheckGuitarTapWhammyAxis();
  CheckGuitarTapStateChordsSustainsAndFallbacks();
  CheckGuitarTapMotionSensitivityAndReconnect();
  CheckAcceleratedWhammyAndGripReanchor();
  CheckExistingModesUnchanged();
  return 0;
}
"""
    )

    binary = tmp_path / "guitar_tap_mode"
    subprocess.run(
        [
            "c++",
            "-std=c++23",
            "-Wall",
            "-Wextra",
            f"-I{tmp_path}",
            f"-I{tmp_path / 'include'}",
            f"-I{sdk}",
            "-isystem",
            str(libnx),
            str(source),
            "-o",
            str(binary),
        ],
        check=True,
    )
    subprocess.run([str(binary)], check=True)


def test_guitar_tap_patch_and_cvar_definitions_present():
    patch_text = (PATCHES / "0021-xinput-guitar-tap-mode.patch").read_text()
    assert "input_control_mode" in patch_text
    assert '"guitar_tap"' in patch_text
    assert "ResolveGuitarControlMode" in patch_text
    assert "GuitarTapState" in patch_text
    assert "GuitarTapWhammyAxis" in patch_text
    series = (PATCHES / "series").read_text().splitlines()
    assert "0021-xinput-guitar-tap-mode.patch" in series
