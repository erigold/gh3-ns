"""Phase 8.2: Controller mode, Guitar Strumming mode, and independent motion sensitivity."""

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
        ROOT / "out/p82/sdk/include",
        ROOT / "out/sdk/include",
        ROOT / "sdk/include",
        ROOT.parent / "gh3-ns-joycon-motion/sdk/include",
        ROOT.parent / "gh3-ns/sdk/include",
    ):
        if (path / "rex/input/input.h").is_file():
            return path
    return None


def test_motion_sensitivity_ranges_defaults_sanitization_and_stability(tmp_path):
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

    source = tmp_path / "motion_sensitivity.cpp"
    source.write_text(
        r"""
#include <rex/input/switch/guitar_motion_sensor.h>

#include <algorithm>
#include <cassert>
#include <cmath>
#include <cstdint>
#include <limits>

using namespace rex::input;
using namespace rex::input::nx;

namespace {

int16_t DegToCarrier(double deg) {
  const double clamped = std::clamp(deg, -90.0, 90.0);
  return static_cast<int16_t>(std::lround(clamped * 32767.0 / 90.0));
}

bool Near(double a, double b, double eps = 1e-6) {
  return std::abs(a - b) <= eps;
}

void CheckControlModesPreserved() {
  // Default Controller mode does not activate Guitar Alt.
  assert(!UseGuitarAlt(false, 0));
  assert(!UseGuitarAlt(false, 1));
  // Guitar Strumming mode activates subtype 0x07 only on user 0.
  assert(UseGuitarAlt(true, 0));
  assert(!UseGuitarAlt(true, 1));

  const auto caps = GuitarAltCapabilities();
  assert(caps.sub_type == kGuitarAltSubtype);
  // Existing button strumming mapping: D-Pad Down/Up + A/B/Y/X/L + Start/Back.
  constexpr uint16_t kRequired =
      X_INPUT_GAMEPAD_A | X_INPUT_GAMEPAD_B | X_INPUT_GAMEPAD_Y |
      X_INPUT_GAMEPAD_X | X_INPUT_GAMEPAD_LEFT_SHOULDER |
      X_INPUT_GAMEPAD_DPAD_UP | X_INPUT_GAMEPAD_DPAD_DOWN |
      X_INPUT_GAMEPAD_START | X_INPUT_GAMEPAD_BACK;
  assert((caps.gamepad.buttons & kRequired) == kRequired);

  X_INPUT_STATE raw{};
  raw.gamepad.buttons = kRequired;
  raw.gamepad.thumb_rx = 16000;
  const auto st = GuitarAltState(raw);
  assert(st.gamepad.buttons == kRequired);
  assert(st.gamepad.thumb_rx == GuitarAltWhammy(16000));
  assert(st.gamepad.thumb_ry == kGuitarAltRestRy);
}

void CheckSanitization() {
  bool adj = false;
  assert(Near(SanitizeGuitarMotionSensitivity(1.0, &adj), 1.0) && !adj);
  assert(Near(SanitizeGuitarMotionSensitivity(0.5, &adj), 0.5) && !adj);
  assert(Near(SanitizeGuitarMotionSensitivity(2.0, &adj), 2.0) && !adj);
  assert(Near(SanitizeGuitarMotionSensitivity(0.1, &adj), 0.5) && adj);
  assert(Near(SanitizeGuitarMotionSensitivity(9.9, &adj), 2.0) && adj);
  assert(Near(SanitizeGuitarMotionSensitivity(0.0, &adj), 1.0) && adj);
  assert(Near(SanitizeGuitarMotionSensitivity(-3.0, &adj), 1.0) && adj);
  assert(Near(SanitizeGuitarMotionSensitivity(std::numeric_limits<double>::quiet_NaN(), &adj), 1.0) && adj);
  assert(Near(SanitizeGuitarMotionSensitivity(std::numeric_limits<double>::infinity(), &adj), 1.0) && adj);
  assert(Near(SanitizeGuitarMotionSensitivity(-std::numeric_limits<double>::infinity(), &adj), 1.0) && adj);
}

void CheckSensitivityMappingMonotonicAndBaselineExact() {
  // Exact approved baseline at 1.0.
  assert(Near(ApplyStarPowerSensitivity(25.0, 1.0), 25.0));
  const auto wh_def = ApplyWhammySensitivity({10.0, 30.0}, 1.0);
  assert(Near(wh_def.start_deg, 10.0) && Near(wh_def.full_deg, 30.0));

  // Star Power: higher sensitivity => strictly lower trigger angle, always >= 17 deg (safe above rest).
  const double sp_low = ApplyStarPowerSensitivity(25.0, 0.5);
  const double sp_med = ApplyStarPowerSensitivity(25.0, 1.0);
  const double sp_hi = ApplyStarPowerSensitivity(25.0, 1.5);
  const double sp_max = ApplyStarPowerSensitivity(25.0, 2.0);
  assert(Near(sp_low, 40.0));
  assert(Near(sp_med, 25.0));
  assert(Near(sp_hi, 21.0));
  assert(Near(sp_max, 17.0));
  assert(sp_low > sp_med && sp_med > sp_hi && sp_hi > sp_max && sp_max >= 17.0);

  // Whammy: higher sensitivity => lower full angle, preserves safe rest deadzone >= 7.5 deg.
  const auto wh_low = ApplyWhammySensitivity({10.0, 30.0}, 0.5);
  const auto wh_hi = ApplyWhammySensitivity({10.0, 30.0}, 1.5);
  const auto wh_max = ApplyWhammySensitivity({10.0, 30.0}, 2.0);
  assert(Near(wh_low.start_deg, 12.0) && Near(wh_low.full_deg, 48.0));
  assert(Near(wh_hi.start_deg, 8.75) && Near(wh_hi.full_deg, 24.0));
  assert(Near(wh_max.start_deg, 7.5) && Near(wh_max.full_deg, 18.0));
  assert(wh_low.full_deg > wh_def.full_deg && wh_def.full_deg > wh_hi.full_deg &&
         wh_hi.full_deg > wh_max.full_deg);
  assert(wh_max.start_deg >= 7.5);
}

struct MotionHarness {
  SyntheticDualGuitarMotion motion;
  X_INPUT_STATE raw{};
  uint64_t now = 0;

  MotionHarness(double sp_sens, double wh_sens, bool sp_on = true, bool wh_on = true)
      : motion(ApplyStarPowerSensitivity(25.0, sp_sens),
               ApplyWhammySensitivity({10.0, 30.0}, wh_sens),
               sp_on, wh_on) {}

  GuitarMotionOutput Step(double left_deg, double right_deg, int ticks = 1) {
    raw.gamepad.thumb_ly = DegToCarrier(left_deg);
    raw.gamepad.thumb_lx = DegToCarrier(right_deg);
    GuitarMotionOutput out{};
    for (int i = 0; i < ticks; ++i) {
      now += 16'000'000;
      out = motion.Update(raw.gamepad, now);
    }
    return out;
  }
};

void CheckSensorBehaviorAcrossSensitivities() {
  // 1. Rest stability even at MAX sensitivity (2.0): small jitter up to 6 deg must NOT trigger!
  {
    MotionHarness max_h(2.0, 2.0);
    max_h.Step(0, 0, 25);
    const auto jitter = max_h.Step(6.0, 6.0, 15);
    assert(jitter.ry == kGuitarAltRestRy);
    assert(jitter.whammy == 0);
  }

  // 2. At 20 deg tilt: High (2.0) activates Star Power, Default (1.0) and Low (0.5) do NOT.
  {
    MotionHarness low_h(0.5, 0.5), def_h(1.0, 1.0), max_h(2.0, 2.0);
    low_h.Step(0, 0, 25);
    def_h.Step(0, 0, 25);
    max_h.Step(0, 0, 25);
    assert(low_h.Step(20.0, 0.0, 10).ry == kGuitarAltRestRy);
    assert(def_h.Step(20.0, 0.0, 10).ry == kGuitarAltRestRy);
    assert(max_h.Step(20.0, 0.0, 10).ry == 32767);
    // Low requires >= 40 deg.
    assert(low_h.Step(35.0, 0.0, 10).ry == kGuitarAltRestRy);
    assert(low_h.Step(42.0, 0.0, 10).ry == 32767);
  }

  // 3. Whammy modulation at 20 deg wrist angle increases strictly with sensitivity: Low < Default < High < Max.
  {
    MotionHarness low_h(1.0, 0.5), def_h(1.0, 1.0), hi_h(1.0, 1.5), max_h(1.0, 2.0);
    low_h.Step(0, 0, 25);
    def_h.Step(0, 0, 25);
    hi_h.Step(0, 0, 25);
    max_h.Step(0, 0, 25);
    const auto w_low = low_h.Step(0.0, 20.0, 20).whammy;
    const auto w_def = def_h.Step(0.0, 20.0, 20).whammy;
    const auto w_hi = hi_h.Step(0.0, 20.0, 20).whammy;
    const auto w_max = max_h.Step(0.0, 20.0, 20).whammy;
    assert(w_low > 0 && w_low < w_def && w_def < w_hi && w_hi < w_max && w_max == 32767);
  }

  // 4. Simultaneous Whammy + Star Power + button strumming + stick fallback.
  {
    MotionHarness sim_h(1.5, 1.5, true, true);
    sim_h.Step(0, 0, 25);
    sim_h.raw.gamepad.buttons = X_INPUT_GAMEPAD_A | X_INPUT_GAMEPAD_DPAD_DOWN;
    sim_h.raw.gamepad.thumb_rx = 5000;
    const auto out = sim_h.Step(23.0, 25.0, 20);
    const auto st = GuitarAltState(sim_h.raw, out);
    assert(st.gamepad.thumb_ry == 32767);
    assert(st.gamepad.thumb_rx == GuitarAltWhammy(32767));
    assert(st.gamepad.buttons == (X_INPUT_GAMEPAD_A | X_INPUT_GAMEPAD_DPAD_DOWN));
  }

  // 5. Reconnect safety: Reset(true) while raised must NOT false-trigger until neutral.
  {
    MotionHarness rec_h(2.0, 2.0, true, true);
    rec_h.Step(0, 0, 25);
    rec_h.motion.Reset();
    assert(rec_h.Step(30.0, 25.0, 25).ry == kGuitarAltRestRy);
    // Return to neutral, recalibrate, then normal trigger works again.
    rec_h.Step(0.0, 0.0, 25);
    assert(rec_h.Step(20.0, 20.0, 15).ry == 32767);
  }

  // 6. Physical Joy-Con R disconnect & reconnect in a new neutral grip angle (136 deg -> 180 deg):
  //    Reset(false) must allow quiet re-calibration at the new neutral grip without dead Whammy
  //    and without false triggers at rest.
  {
    PhysicalGuitarTilt wh({10.0, 30.0}, GuitarMotionAxis::kY, true, GuitarMotionGesture::kWhammy);
    uint64_t seq = 1;
    uint64_t now = 0;
    auto push_angle = [&](double deg, int ticks) {
      const double rad = deg * 3.14159265358979323846 / 180.0;
      HidSixAxisSensorState s{};
      s.attributes = HidSixAxisSensorAttribute_IsConnected;
      s.acceleration = {static_cast<float>(std::sin(rad)), 0.0f, static_cast<float>(std::cos(rad))};
      for (int i = 0; i < ticks; ++i) {
        now += 20'000'000;
        s.sampling_number = seq++;
        wh.Update(s, now);
      }
    };
    push_angle(136.0, 20);
    assert(wh.calibrated());
    assert(wh.Whammy(now) == 0);
    // Simulate physical Joy-Con disconnect -> Reset(false), then reconnect held quietly at 180 deg.
    wh.Reset(false);
    assert(!wh.calibrated());
    push_angle(180.0, 20);
    assert(wh.calibrated());
    assert(wh.Whammy(now) == 0);
    // Tilting -25 deg from new 180 deg rest (invert=true => +25 deg directed) modulates Whammy.
    push_angle(155.0, 15);
    assert(wh.Whammy(now) > 10000);
  }
}

}  // namespace

int main() {
  CheckControlModesPreserved();
  CheckSanitization();
  CheckSensitivityMappingMonotonicAndBaselineExact();
  CheckSensorBehaviorAcrossSensitivities();
  return 0;
}
"""
    )

    binary = tmp_path / "motion_sensitivity"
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


def test_patch_and_cvar_definitions_present():
    patch_text = (PATCHES / "0020-xinput-guitar-motion-sensitivity.patch").read_text()
    assert "input_guitar_motion_whammy_sensitivity" in patch_text
    assert "input_guitar_motion_star_power_sensitivity" in patch_text
    assert "SanitizeGuitarMotionSensitivity" in patch_text
    assert "ApplyStarPowerSensitivity" in patch_text
    assert "ApplyWhammySensitivity" in patch_text
    series = (PATCHES / "series").read_text().splitlines()
    assert "0020-xinput-guitar-motion-sensitivity.patch" in series
