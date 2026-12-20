"""PoC: independent Left & Right synthetic Joy-Con motion feeding the shared physical IMU pipeline."""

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
        "0016-xinput-guitar-dual-synthetic-poc.patch",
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

    source = tmp_path / "dual_poc.cpp"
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

struct DualHarness {
  SyntheticDualJoyConSource source;
  PhysicalGuitarTilt left{{10.0, 55.0}, false, false};
  PhysicalGuitarTilt right{{10.0, 55.0}, true, false};
  uint64_t now_ns = 0;

  void Step(double left_deg, double right_deg, X_INPUT_STATE& raw_pad, X_INPUT_STATE& out_guitar) {
    now_ns += 16'000'000ULL;
    raw_pad.gamepad.thumb_ly = DegToCarrier(left_deg);
    raw_pad.gamepad.thumb_lx = DegToCarrier(right_deg);
    const auto dual = source.SampleFromGamepad(raw_pad.gamepad, now_ns);
    assert(left.Update(dual.left, now_ns));
    assert(right.Update(dual.right, now_ns));
    out_guitar = GuitarAltState(raw_pad);
  }
};

}  // namespace

int main() {
  DualHarness h;
  X_INPUT_STATE raw{};
  X_INPUT_STATE guitar{};

  // 1. Absence of movement: quiet calibration window (>= 250 ms, >= 8 samples).
  for (int i = 0; i < 20; ++i) {
    h.Step(0.0, 0.0, raw, guitar);
  }
  assert(h.left.calibrated() && h.right.calibrated());
  assert(std::abs(h.left.pitch_deg()) < 1e-6);
  assert(std::abs(h.right.pitch_deg()) < 1e-6);
  assert(h.left.Ry(h.now_ns) == kGuitarAltRestRy);
  assert(h.right.Ry(h.now_ns) == kGuitarAltRestRy);

  // Small jitter inside deadzone stays neutral on both sensors.
  for (double jitter : {2.0, -4.0, 7.5, -8.0, 0.0}) {
    h.Step(jitter, -jitter, raw, guitar);
    assert(std::abs(h.left.pitch_deg()) < 1e-6);
    assert(std::abs(h.right.pitch_deg()) < 1e-6);
  }

  // 2. Progressive Left Joy-Con tilt while Right remains neutral.
  double prev_left = 0.0;
  for (double deg : {18.0, 28.0, 40.0, 58.0}) {
    for (int f = 0; f < 4; ++f) {
      h.Step(deg, 0.0, raw, guitar);
    }
    assert(h.left.pitch_deg() > prev_left);
    prev_left = h.left.pitch_deg();
    assert(std::abs(h.right.pitch_deg()) < 1e-6);
  }
  assert(h.left.Ry(h.now_ns) == 32767);
  assert(h.right.Ry(h.now_ns) == kGuitarAltRestRy);

  // Return Left to neutral.
  h.Step(0.0, 0.0, raw, guitar);
  assert(std::abs(h.left.pitch_deg()) < 1e-6);
  assert(h.left.Ry(h.now_ns) == kGuitarAltRestRy);

  // 3. Progressive Right Joy-Con wrist rotation while Left remains neutral.
  double prev_right = 0.0;
  for (double deg : {16.0, 30.0, 45.0, 62.0}) {
    for (int f = 0; f < 4; ++f) {
      h.Step(0.0, deg, raw, guitar);
    }
    assert(h.right.pitch_deg() > prev_right);
    prev_right = h.right.pitch_deg();
    assert(std::abs(h.left.pitch_deg()) < 1e-6);
  }
  assert(h.right.pitch_deg() > 55.0);
  assert(h.left.Ry(h.now_ns) == kGuitarAltRestRy);

  // Return Right to neutral.
  h.Step(0.0, 0.0, raw, guitar);
  assert(std::abs(h.right.pitch_deg()) < 1e-6);

  // 4. Simultaneous independent Left + Right movements alongside traditional
  // T16C inputs (frets, strum, Minus/Back, and right-stick RX traditional Whammy).
  raw.packet_number = 42;
  raw.gamepad.buttons = X_INPUT_GAMEPAD_A | X_INPUT_GAMEPAD_DPAD_DOWN | X_INPUT_GAMEPAD_BACK;
  raw.gamepad.thumb_rx = 16384;  // Traditional Whammy half travel
  raw.gamepad.thumb_ry = 0;
  for (int f = 0; f < 6; ++f) {
    h.Step(50.0, -42.0, raw, guitar);
  }
  assert(h.left.pitch_deg() > 45.0);
  assert(h.right.pitch_deg() < -38.0);
  // Traditional controls remain completely intact and untouched by synthetic motion.
  assert(guitar.packet_number == 42);
  assert(guitar.gamepad.buttons == (X_INPUT_GAMEPAD_A | X_INPUT_GAMEPAD_DPAD_DOWN | X_INPUT_GAMEPAD_BACK));
  assert(guitar.gamepad.thumb_rx == GuitarAltWhammy(16384));
  assert(guitar.gamepad.thumb_lx == 0 && guitar.gamepad.thumb_ly == 0);
  assert(guitar.gamepad.thumb_ry == kGuitarAltRestRy);

  // Independent return: Left returns to neutral while Right holds rotation.
  for (int f = 0; f < 4; ++f) {
    h.Step(0.0, -42.0, raw, guitar);
  }
  assert(std::abs(h.left.pitch_deg()) < 1e-6);
  assert(h.right.pitch_deg() < -38.0);

  // Then Right returns to neutral as well.
  h.Step(0.0, 0.0, raw, guitar);
  assert(std::abs(h.left.pitch_deg()) < 1e-6);
  assert(std::abs(h.right.pitch_deg()) < 1e-6);

  // 5. Legacy single-axis synthetic API (patch 0006) stays intact.
  const auto legacy = GuitarSyntheticSixAxis(20480);
  assert(GuitarRyFromSyntheticSixAxis(legacy, {10.0, 55.0}) == 32767);
  return 0;
}
"""
    )

    binary = tmp_path / "dual_poc"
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
