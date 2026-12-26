"""GH3 cross-language saved-game container normalization and conflict safety tests."""

from pathlib import Path
import subprocess

import pytest


ROOT = Path(__file__).resolve().parents[1]
PATCHES = ROOT / "patches/rexglue-local"


def _find_sdk_include() -> Path | None:
    for candidate in (
        ROOT / "out/sdk/include",
        ROOT / "sdk/include",
        ROOT.parent / "gh3-ns-joycon-motion/sdk/include",
        ROOT.parent / "gh3-ns/sdk/include",
    ):
        if (candidate / "rex/system/xcontent.h").is_file():
            return candidate
    return None


def test_gh3_save_language_container_compat(tmp_path):
    sdk = _find_sdk_include()
    if sdk is None:
        pytest.skip("Requires local ReXGlue SDK headers")

    patch_path = PATCHES / "0018-gh3-save-language-container-compat.patch"
    assert patch_path.is_file(), f"Missing patch: {patch_path}"

    subprocess.run(
        [
            "git",
            "apply",
            "--include=include/rex/system/xam/gh3_save_compat.h",
            str(patch_path),
        ],
        cwd=tmp_path,
        check=True,
    )

    source = tmp_path / "test_save_compat.cpp"
    source.write_text(
        r"""
#include <rex/system/xam/gh3_save_compat.h>

#include <cassert>
#include <filesystem>
#include <fstream>
#include <string>

namespace fs = std::filesystem;
using namespace rex::system;
using namespace rex::system::xam;

namespace {

void WriteFile(const fs::path& p, const std::string& data) {
  fs::create_directories(p.parent_path());
  std::ofstream out(p, std::ios::binary);
  out << data;
}

void CheckAllFiveLanguagesSingleEnglishContainer(const fs::path& base) {
  const fs::path root = base / "single_en";
  WriteFile(root / "Progress/s000.d", "EN_SAVE_DATA");
  WriteFile(root / "Progress/toc.dat", "TOC");

  for (const auto& [lang_id, req] : std::array<std::pair<uint32_t, std::string_view>, 5>{{
           {1, "Progress"},
           {3, "Fortschritt"},
           {4, "Progression"},
           {5, "Progreso"},
           {6, "Progresso"},
       }}) {
    auto res = ResolveGh3SaveContainer(kGh3TitleId, XContentType::kSavedGame, root, req);
    assert(res.status == Gh3SaveResolutionStatus::kResolvedSingle);
    assert(res.resolved_name == "Progress");

    std::vector<std::string> conflict;
    auto alias = ResolveGh3EnumeratedSaveAlias(kGh3TitleId, XContentType::kSavedGame, root,
                                               lang_id, "Progress", &conflict);
    assert(alias.has_value());
    assert(*alias == req);
    assert(conflict.empty());
  }
}

void CheckSingleSpanishContainerFromAllFiveLanguages(const fs::path& base) {
  const fs::path root = base / "single_es";
  WriteFile(root / "Progreso/s000.d", "ES_SAVE_DATA");

  for (const auto& [lang_id, req] : std::array<std::pair<uint32_t, std::string_view>, 5>{{
           {1, "Progress"},
           {3, "Fortschritt"},
           {4, "Progression"},
           {5, "Progreso"},
           {6, "Progresso"},
       }}) {
    auto res = ResolveGh3SaveContainer(kGh3TitleId, XContentType::kSavedGame, root, req);
    assert(res.status == Gh3SaveResolutionStatus::kResolvedSingle);
    assert(res.resolved_name == "Progreso");

    auto alias = ResolveGh3EnumeratedSaveAlias(kGh3TitleId, XContentType::kSavedGame, root,
                                               lang_id, "Progreso");
    assert(alias.has_value() && *alias == req);
  }
}

void CheckFreshCreationAndStickyRecreate(const fs::path& base) {
  const fs::path root = base / "fresh";
  fs::create_directories(root);

  // Zero containers -> create requested name.
  auto res = ResolveGh3SaveContainer(kGh3TitleId, XContentType::kSavedGame, root, "Progreso");
  assert(res.status == Gh3SaveResolutionStatus::kCreateRequested);
  assert(res.resolved_name == "Progreso");

  // Mid CREATE_ALWAYS delete-then-recreate preserves historical "Progress" container name.
  auto sticky = ResolveGh3SaveContainer(kGh3TitleId, XContentType::kSavedGame, root, "Progreso",
                                        "Progress");
  assert(sticky.status == Gh3SaveResolutionStatus::kResolvedSingle);
  assert(sticky.resolved_name == "Progress");
}

void CheckMultiSaveConflictPreservesBothContainers(const fs::path& base) {
  const fs::path root = base / "conflict";
  WriteFile(root / "Progress/s000.d", "EN_SAVE");
  WriteFile(root / "Progreso/s000.d", "ES_SAVE");

  // Requesting Progreso must NOT alias to Progress and must report conflict.
  auto res_es = ResolveGh3SaveContainer(kGh3TitleId, XContentType::kSavedGame, root, "Progreso");
  assert(res_es.status == Gh3SaveResolutionStatus::kConflictExactFallback);
  assert(res_es.resolved_name == "Progreso");
  assert(res_es.found_containers.size() == 2);

  auto res_en = ResolveGh3SaveContainer(kGh3TitleId, XContentType::kSavedGame, root, "Progress");
  assert(res_en.status == Gh3SaveResolutionStatus::kConflictExactFallback);
  assert(res_en.resolved_name == "Progress");
  assert(res_en.found_containers.size() == 2);

  // Enumeration must NOT alias on conflict.
  std::vector<std::string> conflict;
  auto alias = ResolveGh3EnumeratedSaveAlias(kGh3TitleId, XContentType::kSavedGame, root, 5,
                                             "Progress", &conflict);
  assert(!alias.has_value());
  assert(conflict.size() == 2);
}

void CheckScopeIsolation(const fs::path& base) {
  const fs::path root = base / "scope";
  WriteFile(root / "Progress/s000.d", "EN_SAVE");

  // Different title ID -> untouched.
  auto other_title = ResolveGh3SaveContainer(0x415607F8, XContentType::kSavedGame, root, "Progreso");
  assert(other_title.status == Gh3SaveResolutionStatus::kNotApplicable);
  assert(other_title.resolved_name == "Progreso");

  // Marketplace/DLC content -> untouched.
  auto dlc = ResolveGh3SaveContainer(kGh3TitleId, XContentType::kMarketplaceContent, root, "Progreso");
  assert(dlc.status == Gh3SaveResolutionStatus::kNotApplicable);
  assert(dlc.resolved_name == "Progreso");

  // Non-allowlisted save name -> untouched.
  auto custom = ResolveGh3SaveContainer(kGh3TitleId, XContentType::kSavedGame, root, "BandBackup");
  assert(custom.status == Gh3SaveResolutionStatus::kNotApplicable);
  assert(custom.resolved_name == "BandBackup");
}

}  // namespace

int main(int argc, char** argv) {
  assert(argc == 2);
  const fs::path base(argv[1]);
  CheckAllFiveLanguagesSingleEnglishContainer(base);
  CheckSingleSpanishContainerFromAllFiveLanguages(base);
  CheckFreshCreationAndStickyRecreate(base);
  CheckMultiSaveConflictPreservesBothContainers(base);
  CheckScopeIsolation(base);
  return 0;
}
"""
    )

    binary = tmp_path / "test_save_compat"
    subprocess.run(
        [
            "c++",
            "-std=c++23",
            "-Wall",
            "-Wextra",
            f"-I{tmp_path / 'include'}",
            f"-I{sdk}",
            str(source),
            "-o",
            str(binary),
        ],
        check=True,
    )
    subprocess.run([str(binary), str(tmp_path / "fixtures")], check=True)
