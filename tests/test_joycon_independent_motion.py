"""Independent Motion Whammy & Motion Star Power controls + legacy config compatibility."""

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
        ROOT / "out/sdk/include",
        ROOT / "sdk/include",
        ROOT.parent / "gh3-ns-joycon-motion/sdk/include",
        ROOT.parent / "gh3-ns/sdk/include",
    ):
        if (path / "rex/input/input.h").is_file():
            return path
    return None


def test_independent_motion_channels_and_legacy_defaults(tmp_path):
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

    source = tmp_path / "independent_motion.cpp"
    source.write_text(
        r"""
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

struct ComboHarness {
  SyntheticDualGuitarMotion motion;
  X_INPUT_STATE raw{};
  uint64_t now = 0;

  ComboHarness(bool sp, bool wh)
      : motion(25.0, {10.0, 30.0}, sp, wh) {}

  GuitarMotionOutput Read(double left_deg, double right_deg, int ticks = 1) {
    raw.gamepad.thumb_ly = DegToCarrier(left_deg);
    raw.gamepad.thumb_lx = DegToCarrier(right_deg);
    GuitarMotionOutput out{};
    for (int i = 0; i < ticks; ++i) {
      now += 16'000'000;
      out = motion.Update(raw.gamepad, now);
    }
    return out;
  }

  X_INPUT_STATE State(double left_deg, double right_deg, int ticks = 1) {
    return GuitarAltState(raw, Read(left_deg, right_deg, ticks));
  }
};

void CheckBothDisabled() {
  ComboHarness h(false, false);
  h.Read(0, 0, 25);
  h.raw.gamepad.buttons = X_INPUT_GAMEPAD_BACK | X_INPUT_GAMEPAD_A | X_INPUT_GAMEPAD_DPAD_DOWN;
  h.raw.gamepad.thumb_rx = 18000;
  const auto st = h.State(55.0, 45.0, 20);
  assert(st.gamepad.thumb_ry == kGuitarAltRestRy);
  // Conventional RX whammy and BACK Star Power fallback preserved.
  assert(st.gamepad.thumb_rx == GuitarAltWhammy(18000));
  assert((st.gamepad.buttons & X_INPUT_GAMEPAD_BACK) != 0);
}

void CheckWhammyOnly() {
  ComboHarness h(false, true);
  h.Read(0, 0, 25);
  h.raw.gamepad.buttons = X_INPUT_GAMEPAD_BACK;
  h.raw.gamepad.thumb_rx = 0;
  const auto st = h.State(55.0, 35.0, 20);
  // Star Power tilt ignored; Whammy motion active; BACK fallback preserved.
  assert(st.gamepad.thumb_ry == kGuitarAltRestRy);
  assert(st.gamepad.thumb_rx == GuitarAltWhammy(32767));
  assert((st.gamepad.buttons & X_INPUT_GAMEPAD_BACK) != 0);
}

void CheckStarPowerOnly() {
  ComboHarness h(true, false);
  h.Read(0, 0, 25);
  h.raw.gamepad.buttons = 0;
  h.raw.gamepad.thumb_rx = 14000;
  const auto st = h.State(35.0, 45.0, 20);
  // Star Power tilt active; Whammy motion ignored; stick RX fallback preserved.
  assert(st.gamepad.thumb_ry == 32767);
  assert(st.gamepad.thumb_rx == GuitarAltWhammy(14000));
}

void CheckBothEnabledAndLegacyDefault() {
  // Default constructor args must enable both (legacy gh3.toml parity).
  SyntheticDualGuitarMotion legacy(25.0, {10.0, 30.0});
  X_INPUT_STATE raw{};
  uint64_t now = 0;
  for (int i = 0; i < 25; ++i) {
    now += 16'000'000;
    legacy.Update(raw.gamepad, now);
  }
  raw.gamepad.thumb_ly = DegToCarrier(30.0);
  raw.gamepad.thumb_lx = DegToCarrier(35.0);
  GuitarMotionOutput out{};
  for (int i = 0; i < 15; ++i) {
    now += 16'000'000;
    out = legacy.Update(raw.gamepad, now);
  }
  assert(out.ry == 32767);
  assert(out.whammy == 32767);
}

}  // namespace

int main() {
  CheckBothDisabled();
  CheckWhammyOnly();
  CheckStarPowerOnly();
  CheckBothEnabledAndLegacyDefault();
  return 0;
}
"""
    )

    binary = tmp_path / "independent_motion"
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
