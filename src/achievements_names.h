// achievements_names.h - Export Xbox 360 XDBF achievement metadata to names.toml.
//
// Writes <user_data_root>/achievements/names.toml in the community-standard PortZone /
// fnxf_xiii schema (guillermedev75/gh3-nx#1) from the already-loaded title XDBF inside the
// user's default.xex. Strictly standalone: never requires GH3-NS Launcher or PortZone, never
// modifies rexglue's <TitleID>.toml unlock file, and never fails game startup on I/O errors.
#pragma once

#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <string>
#include <utility>
#include <vector>

namespace rex {
class Runtime;
}

namespace gh3::achievements_names {

struct LocalizedText {
  std::string language_key;  // e.g. "english", "german", "french", "spanish", "italian"
  std::string label;
  std::string description;
  std::string locked;
};

struct AchievementExportEntry {
  uint32_t id = 0;
  uint32_t gamerscore = 0;
  uint32_t flags = 0;
  std::vector<LocalizedText> texts;
};

struct SyncResult {
  size_t achievement_count = 0;
  size_t language_count = 0;
  bool written = false;
  bool skipped_unchanged = false;
  double elapsed_ms = 0.0;
  std::string error;
};

// Formats a PortZone / fnxf_xiii compatible names.toml document.
// Pure function: trims trailing CR/LF noise and escapes TOML basic strings safely.
std::string FormatNamesToml(uint32_t title_id,
                            const std::vector<AchievementExportEntry>& entries);

// Writes <user_data_root>/achievements/names.toml only when missing or byte-different.
// Uses atomic temp write + flush + rename; never throws and never touches <TitleID>.toml.
SyncResult WriteNamesFileIfChanged(const std::filesystem::path& user_data_root,
                                   const std::string& content,
                                   size_t achievement_count,
                                   size_t language_count);

// Extracts achievement metadata from runtime->kernel_state()->title_xdbf() once at startup
// and syncs <user_data_root>/achievements/names.toml.
SyncResult SyncNames(rex::Runtime* runtime);

}  // namespace gh3::achievements_names
