import shutil
import subprocess

import pytest

# Cache em disco do SPIR-V otimizado (2026-10-23): no Switch o spirv-opt é obrigatório, mas refazê-lo a cada
# abertura prendia um núcleo por ~40 s (intro lenta, áudio cortando). src/native/native_spirv_cache.h.

MAIN = r"""
#include "native_spirv_cache.h"
#include <cstdio>
#include <cstring>
using namespace gh3::native::spirv_cache;
int main(int argc, char** argv) {
  std::vector<uint32_t> a = {kSpirvMagic, 0x10000, 0, 8, 0, 0x00020011, 1};
  std::vector<uint32_t> b = a; b.back() = 2;
  if (!std::strcmp(argv[1], "key")) {
    std::printf("%d %d %d %d\n", int(Key(a, true, true) == Key(a, true, true)),
                int(Key(a, true, true) != Key(b, true, true)), int(Key(a, true, true) != Key(a, true, false)),
                int(Key(a, false, true) != Key(a, true, true)));
    return 0;
  }
  std::filesystem::path dir = argv[2];
  if (!std::strcmp(argv[1], "roundtrip")) {
    std::vector<uint32_t> out;
    const uint64_t k = Key(a, true, true);
    int before = Load(dir, k, &out);
    int stored = Store(dir, k, a);
    int loaded = Load(dir, k, &out);
    int same = out == a;
    int again = Store(dir, k, b) && Load(dir, k, &out) && out == b;  // sobrescreve
    std::printf("%d %d %d %d %d\n", before, stored, loaded, same, again);
    return 0;
  }
  if (!std::strcmp(argv[1], "invalid")) {
    std::vector<uint32_t> out;
    std::vector<uint32_t> junk = {1, 2, 3, 4, 5};
    int refuse = !Store(dir, 7, junk);
    // arquivo truncado (tamanho não múltiplo de 4) e magia errada no disco: ignorados
    { std::ofstream f(dir / FileName(9), std::ios::binary); f << "abc"; }
    { std::ofstream f(dir / FileName(10), std::ios::binary); f.write((const char*)junk.data(), 20); }
    bool c9 = false, c10 = false, c11 = true;
    int r9 = !Load(dir, 9, &out, &c9) && c9;
    int r10 = !Load(dir, 10, &out, &c10) && c10;
    int r11 = !Load(dir, 11, &out, &c11) && !c11;  // missing file is not corrupt
    std::printf("%d %d %d %d\n", refuse, r9, r10, r11);
    return 0;
  }
  if (!std::strcmp(argv[1], "framing")) {
    std::vector<uint32_t> out;
    // 1. Header-only (no instructions) rejected.
    std::vector<uint32_t> hdr_only = {kSpirvMagic, 0x10000, 0, 8, 0};
    // 2. Bad version word (reserved byte non-zero) rejected.
    std::vector<uint32_t> bad_ver = {kSpirvMagic, 0x01010000, 0, 8, 0, 0x00020011, 1};
    // 3. Zero bound rejected.
    std::vector<uint32_t> bad_bound = {kSpirvMagic, 0x10000, 0, 0, 0, 0x00020011, 1};
    // 4. Non-zero schema word rejected.
    std::vector<uint32_t> bad_schema = {kSpirvMagic, 0x10000, 0, 8, 1, 0x00020011, 1};
    // 5. Instruction word_count == 0 rejected.
    std::vector<uint32_t> wc_zero = {kSpirvMagic, 0x10000, 0, 8, 0, 0x00000011, 1};
    // 6. Instruction word_count past EOF (truncated body) rejected.
    std::vector<uint32_t> wc_over = {kSpirvMagic, 0x10000, 0, 8, 0, 0x00030011, 1};
    // 7. Exact corrupt_all regression: valid multi-instruction module with words 5..7 bit-flipped
    //    (preserving 5-word header magic 0x07230203 intact).
    std::vector<uint32_t> flipped = {
        kSpirvMagic, 0x10300, 0, 16, 0,
        0x00020011, 1,           // OpCapability Shader
        0x0003000E, 0, 1,        // OpMemoryModel Logical GLSL450
        0x0005000F, 0, 1, 0x6E69616D, 0  // OpEntryPoint Vertex %1 "main"
    };
    int valid_before = Valid(flipped);
    for (size_t i = 5; i < flipped.size(); ++i) flipped[i] ^= 0xFFFFFFFFu;
    {
      std::ofstream f(dir / FileName(20), std::ios::binary);
      f.write((const char*)flipped.data(), flipped.size() * 4);
    }
    bool corrupt_flag = false;
    int rejected_on_load = !Load(dir, 20, &out, &corrupt_flag) && corrupt_flag;
    Remove(dir, 20);
    bool corrupt_after_remove = true;
    int removed = !Load(dir, 20, &out, &corrupt_after_remove) && !corrupt_after_remove;
    std::printf("%d %d %d %d %d %d %d %d %d\n",
                !Valid(hdr_only), !Valid(bad_ver), !Valid(bad_bound), !Valid(bad_schema),
                !Valid(wc_zero), !Valid(wc_over), valid_before, rejected_on_load, removed);
    return 0;
  }
  return 2;
}
"""


@pytest.fixture(scope="module")
def exe(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("spvcache")
    inc = tmp / "inc"; inc.mkdir()
    shutil.copy("src/native/native_spirv_cache.h", inc)
    (tmp / "m.cpp").write_text(MAIN)
    out = tmp / "m"
    subprocess.run(["c++", "-std=c++20", f"-I{inc}", str(tmp / "m.cpp"), "-o", str(out)], check=True)
    return out


def run(exe, *a):
    return subprocess.run([str(exe), *map(str, a)], capture_output=True, text=True, check=True).stdout.split()


def test_key_depends_on_the_module_and_the_passes(exe):
    assert run(exe, "key") == ["1", "1", "1", "1"]


def test_store_then_load_returns_the_same_module_and_overwrites(exe, tmp_path):
    assert run(exe, "roundtrip", tmp_path / "c") == ["0", "1", "1", "1", "1"]
    assert not list((tmp_path / "c").glob("*.tmp"))


def test_invalid_or_truncated_files_are_ignored(exe, tmp_path):
    assert run(exe, "invalid", tmp_path) == ["1", "1", "1", "1"]


def test_corrupt_spirv_body_with_intact_magic_is_rejected_and_removable(exe, tmp_path):
    assert run(exe, "framing", tmp_path) == ["1"] * 9


def test_renderer_reads_the_cache_before_optimizing_and_stores_after():
    src = open("src/native/native_renderer.cpp").read()
    body = src[src.find("VkShaderModule Renderer::Impl::ShaderModuleFor("):]
    body = body[:body.find("\nVkShaderModule Renderer::Impl::", 10) if "\nVkShaderModule Renderer::Impl::" in body[10:] else 6000]
    assert body.find("spirv_cache::Load(") < body.find("shader_simplify::Simplify(")
    assert "spirv_cache::Store(" in body
    assert "corrupt_on_disk" in body
    assert 'spirv_cache_dir = cache_root / "shaders" / "spirv"' in src.replace("im.", "")
    assert "spirv cache:" in src
    assert "RecoverCachedShaderModule(" in src
    assert "rebuilt_shader_modules" in src
    assert "retired_shader_modules" in src
