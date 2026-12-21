"""Shared Joy-Con motion processing and Xbox guitar input projection."""

import os
from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT / "patches/rexglue-local"
LIBNX = Path(os.environ.get("DEVKITPRO", "/opt/devkitpro")) / "libnx/include"


def _find_sdk_include() -> Path | None:
    candidates = [
        ROOT / "sdk/include",
        ROOT.parent / "gh3-ns/sdk/include",
    ]
    for path in candidates:
        if (path / "rex/input/input.h").is_file():
            return path
    return None


def test_dual_synthetic_joycon_feeds_shared_physical_pipeline(tmp_path):
    sdk = _find_sdk_include()
    if sdk is None or not (LIBNX / "switch/services/hid.h").is_file():
        pytest.skip("Requires local ReXGlue and libnx headers")

    for patch in (
        "0005-xinput-guitar-alt.patch",
        "0006-xinput-guitar-motion.patch",
        "0007-xinput-guitar-physical-motion.patch",
        "0008-xinput-guitar-quick-motion.patch",
        "0009-xinput-guitar-motion-recovery.patch",
        "0016-xinput-guitar-dual-motion.patch",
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

    source = tmp_path / "dual_motion.cpp"
    source.write_text(
        r"""
#include <rex/input/switch/guitar_motion_sensor.h>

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

struct SyntheticHarness {
  SyntheticDualGuitarMotion motion{45.0, {10.0, 50.0}};
  X_INPUT_STATE raw{};
  uint64_t now = 0;

  GuitarMotionOutput Read(double left_deg, double right_deg, int ticks = 1) {
    raw.gamepad.thumb_ly = DegToCarrier(left_deg);
    raw.gamepad.thumb_lx = DegToCarrier(right_deg);
    GuitarMotionOutput output;
    for (int tick = 0; tick < ticks; ++tick) {
      now += 16'000'000;
      output = motion.Update(raw.gamepad, now);
    }
    return output;
  }

  X_INPUT_STATE State(double left_deg, double right_deg, int ticks = 1) {
    const auto output = Read(left_deg, right_deg, ticks);
    return GuitarAltState(raw, output);
  }
};

void CheckSyntheticGameplayInput() {
  SyntheticHarness h;
  // Holding a stick at launch must never calibrate it as neutral.
  assert(h.Read(60, 60, 40).ry == kGuitarAltRestRy);
  assert(h.Read(60, 60).whammy == 0);
  assert(h.Read(0, 0, 20).ry == kGuitarAltRestRy);
  for (double jitter : {2.0, -4.0, 5.0, -3.0, 0.0}) {
    const auto output = h.Read(jitter, -jitter);
    assert(output.ry == kGuitarAltRestRy && output.whammy == 0);
  }

  assert(h.Read(-65, 0, 4).ry == kGuitarAltRestRy);
  assert(h.Read(44, 0, 4).ry == kGuitarAltRestRy);
  // Three consecutive game polls see the threshold without a second debounce.
  for (double lift : {45.01, 46.0, 20.0}) {
    assert(h.Read(lift, 0).ry == 32767);
  }
  assert(h.Read(20, 0, 40).ry == 32767);
  assert(h.Read(-60, 0).ry == kGuitarAltRestRy);
  assert(h.Read(60, 0, 40).ry == kGuitarAltRestRy);
  assert(h.Read(0, 0, 30).ry == kGuitarAltRestRy);
  assert(h.Read(60, 0).ry == 32767);
  assert(h.Read(0, 0).ry == kGuitarAltRestRy);

  assert(h.Read(0, -60, 20).whammy == 0);
  assert(h.Read(0, 8, 8).whammy == 0);
  const auto mid = h.Read(0, 30, 20).whammy;
  assert(mid > 16370 && mid < 16400);
  assert(h.Read(0, 58, 20).whammy == 32767);
  const auto returning = h.Read(0, 30, 20).whammy;
  assert(returning > 16370 && returning < 16400);
  assert(h.Read(0, 0).whammy == 0);

  h.raw.packet_number = 42;
  h.raw.gamepad.buttons = X_INPUT_GAMEPAD_A | X_INPUT_GAMEPAD_DPAD_DOWN | X_INPUT_GAMEPAD_BACK;
  h.raw.gamepad.thumb_rx = 20000;
  const auto both = h.State(55, 60, 20);
  assert(both.packet_number == 42);
  assert(both.gamepad.buttons == h.raw.gamepad.buttons);
  assert(both.gamepad.thumb_lx == 0 && both.gamepad.thumb_ly == 0);
  assert(both.gamepad.thumb_ry == 32767);
  assert(both.gamepad.thumb_rx == GuitarAltWhammy(32767));

  const auto stick_wins = h.State(0, 30, 20);
  assert(stick_wins.gamepad.thumb_rx == GuitarAltWhammy(20000));
  assert(stick_wins.gamepad.thumb_ry == kGuitarAltRestRy);
  h.raw.gamepad.thumb_rx = 8000;
  const auto motion_wins = h.State(0, 30, 20);
  assert(motion_wins.gamepad.thumb_rx == GuitarAltWhammy(h.Read(0, 30).whammy));
  assert(motion_wins.gamepad.thumb_rx > GuitarAltWhammy(8000));
  assert(h.State(0, 0).gamepad.thumb_rx == GuitarAltWhammy(8000));

  // Disabling motion retains the initial guitar profile, including Minus.
  const auto disabled = GuitarAltState(h.raw);
  assert(disabled.gamepad.thumb_ry == kGuitarAltRestRy);
  assert(disabled.gamepad.thumb_rx == GuitarAltWhammy(8000));
  assert(disabled.gamepad.buttons & X_INPUT_GAMEPAD_BACK);
}

void CheckSensorRecovery() {
  PhysicalGuitarTilt left{{15.0, 45.0}, GuitarMotionAxis::kX, true, GuitarMotionGesture::kStarPower};
  PhysicalGuitarTilt right{{10.0, 50.0}, GuitarMotionAxis::kY, false, GuitarMotionGesture::kWhammy};
  PhysicalGuitarTilt legacy{{10.0, 55.0}, false, false};
  uint64_t now = 0;
  uint64_t seq = 0;
  for (int i = 0; i < 20; ++i) {
    now += 16'000'000;
    ++seq;
    left.Update(GuitarSyntheticSixAxisImu(0, seq, 16'000'000), now);
    right.Update(GuitarSyntheticSixAxisImu(0, seq, 16'000'000, true), now);
    legacy.Update(GuitarSyntheticSixAxisImu(0, seq, 16'000'000), now);
  }
  const auto left_pose = GuitarSyntheticSixAxisImu(DegToCarrier(-65), ++seq, 16'000'000);
  auto right_pose = GuitarSyntheticSixAxisImu(DegToCarrier(70), seq, 16'000'000, true);
  for (int i = 0; i < 8; ++i) {
    now += 16'000'000;
    left.Update(left_pose, now);  // A frozen left stream must release by 100 ms.
    right_pose.sampling_number = ++seq;
    right.Update(right_pose, now);
    legacy.Update(GuitarSyntheticSixAxisImu(DegToCarrier(-75), seq, 16'000'000), now);
  }
  assert(left.Ry(now) == kGuitarAltRestRy);
  assert(right.Whammy(now) == 32767);
  assert(legacy.Ry(now) == 32767);  // Handheld and FullKey still use legacy bidirectional tilt.

  left.Reset(true);
  for (int i = 0; i < 25; ++i) {
    now += 16'000'000;
    ++seq;
    // Raised pose with no gyro motion must not become neutral on reconnect.
    left.Update(GuitarSyntheticSixAxisImu(DegToCarrier(-65), seq, 16'000'000, false, -65.0), now);
    right.Update(GuitarSyntheticSixAxisImu(DegToCarrier(70), seq, 16'000'000, true, 70.0f), now);
  }
  assert(!left.calibrated());
  for (int i = 0; i < 20; ++i) {
    now += 16'000'000;
    ++seq;
    left.Update(GuitarSyntheticSixAxisImu(0, seq, 16'000'000), now);
    right.Update(GuitarSyntheticSixAxisImu(DegToCarrier(70), seq, 16'000'000, true, 70.0f), now);
  }
  assert(left.calibrated());
  assert(left.Update(GuitarSyntheticSixAxisImu(DegToCarrier(-60), ++seq, 16'000'000), now));
  assert(left.Ry(now) == 32767);
  assert(right.Whammy(now) == 32767);
  right.Update({}, now);
  assert(right.Whammy(now) == 0);
  assert(left.Ry(now) == 32767);

  auto bad = left_pose;
  bad.sampling_number = ++seq;
  bad.direction = {};
  assert(!left.Update(bad, now));
  assert(left.Ry(now) == kGuitarAltRestRy);
  assert(left.awaiting_neutral());
  assert(left.Update(GuitarSyntheticSixAxisImu(DegToCarrier(-60), ++seq, 16'000'000), now));
  assert(left.Ry(now) == kGuitarAltRestRy);
  // The physical grip can return about 12 degrees from its initial rest.
  assert(left.Update(GuitarSyntheticSixAxisImu(DegToCarrier(-12), ++seq, 16'000'000, false, -12.0), now));
  assert(!left.awaiting_neutral());
  assert(left.Update(GuitarSyntheticSixAxisImu(DegToCarrier(-43), ++seq, 16'000'000), now));
  assert(left.Ry(now) == kGuitarAltRestRy);
  assert(left.Update(GuitarSyntheticSixAxisImu(DegToCarrier(-55), ++seq, 16'000'000), now));
  assert(left.Ry(now) == 32767);
  assert(left.Update(GuitarSyntheticSixAxisImu(DegToCarrier(-12), ++seq, 16'000'000), now));
  assert(left.Ry(now) == kGuitarAltRestRy);
}

void CheckQuickPhysicalGestures() {
  PhysicalGuitarTilt left{{15.0, 25.0}, GuitarMotionAxis::kX, true, GuitarMotionGesture::kStarPower};
  PhysicalGuitarTilt right{{10.0, 30.0}, GuitarMotionAxis::kY, true, GuitarMotionGesture::kWhammy};
  uint64_t now = 0;
  uint64_t seq = 0;
  for (int i = 0; i < 20; ++i) {
    now += 16'000'000;
    ++seq;
    left.Update(GuitarSyntheticSixAxisImu(0, seq, 16'000'000), now);
    right.Update(GuitarSyntheticSixAxisImu(0, seq, 16'000'000, true), now);
  }
  assert(left.calibrated() && right.calibrated());

  // Fresh transport with a brief loss of fused orientation during the first lift.
  HidSixAxisSensorState bad{};
  bad.attributes = HidSixAxisSensorAttribute_IsConnected;
  for (int i = 0; i < 9; ++i) {
    now += 16'000'000;
    bad.sampling_number = ++seq;
    assert(!left.Update(bad, now));
    assert(left.Ry(now) == kGuitarAltRestRy);
  }
  now += 16'000'000;
  assert(left.Update(GuitarSyntheticSixAxisImu(DegToCarrier(-24), ++seq, 16'000'000), now));
  assert(left.Ry(now) == kGuitarAltRestRy);
  now += 16'000'000;
  assert(left.Update(GuitarSyntheticSixAxisImu(DegToCarrier(-26), ++seq, 16'000'000), now));
  assert(left.Ry(now) == 32767);
  bad.sampling_number = ++seq;
  assert(!left.Update(bad, now + 16'000'000));
  assert(left.awaiting_neutral());
  assert(left.Ry(now + 16'000'000) == kGuitarAltRestRy);
  left.Update(GuitarSyntheticSixAxisImu(DegToCarrier(-26), ++seq, 16'000'000), now + 32'000'000);
  assert(left.Ry(now + 32'000'000) == kGuitarAltRestRy);

  // At 30 degrees of full travel, the wrist gives full carrier after
  // settling and returns to zero immediately at neutral.
  now = right.last_sample_ns();
  for (int i = 0; i < 10; ++i) {
    now += 16'000'000;
    right.Update(GuitarSyntheticSixAxisImu(DegToCarrier(-31), ++seq, 16'000'000, true), now);
  }
  assert(right.Whammy(now) == 32767);
  right.Update(GuitarSyntheticSixAxisImu(0, ++seq, 16'000'000, true), now + 16'000'000);
  assert(right.Whammy(now + 16'000'000) == 0);
}

void CheckAcceleratedStarPowerLift() {
  PhysicalGuitarTilt left{{15.0, 25.0}, GuitarMotionAxis::kX, true, GuitarMotionGesture::kStarPower};
  uint64_t seq = 0;
  uint64_t now = 0;
  const auto read = [&](double fused_deg, HidVector raw_gravity) {
    now += 16'000'000;
    auto sample = GuitarSyntheticSixAxisImu(DegToCarrier(fused_deg), ++seq, 16'000'000,
                                             false, fused_deg);
    sample.acceleration = raw_gravity;
    left.Update(sample, now);
    return left.Ry(now);
  };
  for (int tick = 0; tick < 20; ++tick) {
    assert(read(0.0, {0.0f, 1.0f, 0.0f}) == kGuitarAltRestRy);
  }
  assert(left.calibrated());

  // In-range magnitude with an apparent +155° lift while the Joy-Con stays neutral.
  assert(read(0.0, {0.0f, -0.906f, -0.423f}) == kGuitarAltRestRy);
  assert(read(35.0, {0.0f, -0.906f, -0.423f}) == kGuitarAltRestRy);
  // The orientation crosses the threshold even when linear acceleration
  // pushes the raw vector outside the usable gravity range.
  assert(read(-24.0, {0.0f, 2.0f, 1.0f}) == kGuitarAltRestRy);
  assert(read(-30.0, {0.0f, 2.0f, 1.0f}) == 32767);
  assert(read(-34.0, {0.0f, 2.0f, 1.0f}) == 32767);
  assert(read(-20.0, {0.0f, 2.0f, 1.0f}) == 32767);
  assert(read(0.0, {0.0f, 1.0f, 0.0f}) == kGuitarAltRestRy);
  assert(read(-35.0, {0.0f, 2.0f, 1.0f}) == 32767);
  assert(left.Ry(now + kGuitarSensorMaxAgeNs + 1) == kGuitarAltRestRy);
}

}  // namespace

int main() {
  CheckSyntheticGameplayInput();
  CheckSensorRecovery();
  CheckQuickPhysicalGestures();
  CheckAcceleratedStarPowerLift();
  const auto legacy = GuitarSyntheticSixAxis(20480);
  assert(GuitarRyFromSyntheticSixAxis(legacy, {10.0, 55.0}) == 32767);
}

"""
    )

    binary = tmp_path / "dual_motion"
    subprocess.run(
        [
            "c++",
            "-std=c++23",
            f"-I{tmp_path}",
            f"-I{tmp_path / 'include'}",
            f"-I{sdk}",
            "-isystem",
            str(LIBNX),
            str(source),
            "-o",
            str(binary),
        ],
        check=True,
    )
    subprocess.run([str(binary)], check=True)
