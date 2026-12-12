"""A repeated shader fetch slot must not cancel out of the draw setup key."""
from pathlib import Path
import subprocess


def test_sign_changes_in_a_shared_fetch_slot_invalidate_setup(tmp_path):
    native = Path(__file__).resolve().parents[1] / "src/native"
    contents = (native / "native_renderer.cpp").read_text()
    setup_lookup = contents.index("auto found = setup_cache.find(key);")
    sign_key_start = contents.rindex("    if (specialize_signs) {", 0, setup_lookup)
    sign_key_block = contents[sign_key_start:setup_lookup]
    program = tmp_path / "sign_setup.cpp"
    program.write_text(r'''
#include <array>
#include <cassert>
#include <cstdint>
#include <initializer_list>
#include <vector>
#if __has_include("native_texture_sign_key.h")
#include "native_texture_sign_key.h"
using namespace gh3::native;
#endif

struct Binding { uint32_t fetch_constant; };
struct VulkanShader {
  bool is_ucode_analyzed() const { return true; }
  const std::vector<Binding>& texture_bindings() const { return bindings; }
  std::vector<Binding> bindings;
};
struct Registers {
  uint8_t GetTextureFetch(uint32_t slot) const { return signs.at(slot); }
  std::array<uint8_t, 32> signs{};
};
struct Renderer {
  static uint64_t Mix(uint32_t index, uint32_t value) {
    return (static_cast<uint64_t>(index) << 32) | value;
  }
};
namespace rex::graphics::texture_util {
uint8_t SwizzleSigns(uint8_t signs) { return signs; }
}
uint64_t DrawSetupKey(VulkanShader* active_vs, VulkanShader* active_ps,
                      const Registers& r) {
  const bool specialize_signs = true;
  uint64_t key = 0;
''' + sign_key_block + r'''
  return key;
}
int main() {
  Registers registers;
  VulkanShader vertex{{{2}, {5}}};
  VulkanShader pixel{{{2}}};
  const auto previous = DrawSetupKey(&vertex, &pixel, registers);
  registers.signs[2] = 0x3C;
  assert(DrawSetupKey(&vertex, &pixel, registers) != previous);
}
''')
    binary = tmp_path / "sign_setup"
    subprocess.run(
        ["c++", "-std=c++20", "-I", str(native), str(program), "-o", str(binary)],
        check=True,
    )
    subprocess.run([str(binary)], check=True)
