"""Tests for Phase 8.1 audio-safe hybrid async gameplay gate and cache preparation."""

import pathlib
import shutil
import subprocess

RAIZ = pathlib.Path(__file__).resolve().parents[1]

MAIN = r"""
#include "native_async_gate.h"
#include "native_spirv_cache.h"
#include <cstdio>
#include <filesystem>

using gh3::native::async_gate::Gate;

static int Fail(const char* msg) {
  std::printf("FAIL %s\n", msg);
  return 1;
}

int main(int argc, char** argv) {
  Gate g;
  if (g.AsyncActive()) return Fail("should start disarmed");

  // Boot / menu frames (<250 draws) must stay synchronous.
  for (int i = 0; i < 200; ++i) g.OnSwap(180, 0);
  if (g.AsyncActive()) return Fail("armed during menu");

  // Initial venue load burst with sync compiles resets the steady counter.
  for (int i = 0; i < 59; ++i) g.OnSwap(420, 0);
  if (g.AsyncActive()) return Fail("armed one frame too early");
  g.OnSwap(420, 1);  // sync compile resets streak
  for (int i = 0; i < 59; ++i) g.OnSwap(420, 0);
  if (g.AsyncActive()) return Fail("streak was not reset by sync compile");

  // 60th consecutive steady high-draw frame arms the gate.
  g.OnSwap(420, 0);
  if (!g.AsyncActive()) return Fail("did not arm on 60th steady frame");

  // Brief low-draw dip (e.g. camera close-up) must not disarm immediately.
  for (int i = 0; i < 9; ++i) g.OnSwap(100, 0);
  if (!g.AsyncActive()) return Fail("disarmed too early");
  g.OnSwap(300, 0);  // recovers
  for (int i = 0; i < 9; ++i) g.OnSwap(100, 0);
  if (!g.AsyncActive()) return Fail("low-draw streak did not reset");

  // 10 consecutive low-draw frames (loading / results / menu) disarm the gate.
  g.OnSwap(80, 0);
  if (g.AsyncActive()) return Fail("did not disarm on loading screen");

  // Re-arms on next venue after 60 steady frames.
  for (int i = 0; i < 60; ++i) g.OnSwap(350, 0);
  if (!g.AsyncActive()) return Fail("did not re-arm in next venue");

  // Verify spirv_cache::Remove cleans up a corrupt file safely.
  if (argc > 1) {
    std::filesystem::path dir = argv[1];
    std::vector<uint32_t> spv = {gh3::native::spirv_cache::kSpirvMagic, 0x10000, 0, 8, 0,
                                 0x00020011, 1};
    if (!gh3::native::spirv_cache::Store(dir, 0x1234, spv)) return Fail("store");
    gh3::native::spirv_cache::Remove(dir, 0x1234);
    std::vector<uint32_t> out;
    if (gh3::native::spirv_cache::Load(dir, 0x1234, &out)) return Fail("remove failed");
  }

  std::printf("ok\n");
  return 0;
}
"""


def test_async_gate_transitions_and_spirv_remove(tmp_path):
    inc = tmp_path / "inc"
    inc.mkdir()
    shutil.copy(RAIZ / "src" / "native" / "native_async_gate.h", inc)
    shutil.copy(RAIZ / "src" / "native" / "native_spirv_cache.h", inc)
    (tmp_path / "main.cpp").write_text(MAIN)
    exe = tmp_path / "gate_test"
    subprocess.run(["c++", "-std=c++20", f"-I{inc}", str(tmp_path / "main.cpp"), "-o", str(exe)],
                   check=True)
    res = subprocess.run([str(exe), str(tmp_path / "spv")], capture_output=True, text=True, check=True)
    assert res.stdout.strip() == "ok"


def test_renderer_wires_audio_safe_async_gameplay_gate():
    src = (RAIZ / "src" / "native" / "native_renderer.cpp").read_text()
    assert '#include "native_async_gate.h"' in src
    assert "REXCVAR_DEFINE_BOOL(gh3_native_async_gameplay_pipelines, true" in src
    assert "UseAsyncCompilation()" in src
    assert "async_gate.OnSwap(" in src
    assert "QueueSpirvStore(" in src
    assert "WritePendingSpirvStoresSync()" in src
    assert "compile_worker_mutex" in src
    assert "last_compile_tick_ns" in src
    assert "translations_in_flight" in src
    assert "spirv_cache::Remove(" in src
    toml_txt = (RAIZ / "switch" / "gh3.toml").read_text()
    assert "gh3_native_async_gameplay_pipelines = true" in toml_txt
