// custom_songs.h - Automatic multi-package DLC catalog merger for GH3 Xbox 360 customs.
//
// Guitar Hero III loads only the single highest-numbered dl<N>_text.pak.xen found across
// mounted marketplace content packages, overwriting download_songlist_props. When 2+
// unpacked custom song packages exist under <user_data_root>/0000000000000000/415607F7/00000002/,
// SyncCatalog() synthesizes a merged dl2000000000 catalog package in _gh3ns_catalog_cache/
// so users can drop independent song folders without recompiling the NRO or running external
// song-cache tools.
#pragma once

#include <cstddef>
#include <cstdint>
#include <filesystem>
#include <string>
#include <vector>

namespace gh3::custom_songs {

constexpr const char* kCatalogCacheDirName = "_gh3ns_catalog_cache";
constexpr const char* kMergedDlName = "dl2000000000";

struct SyncResult {
  size_t packages_scanned = 0;
  size_t songs_merged = 0;
  bool cache_rebuilt = false;
  bool cache_removed = false;
  std::string error;
};

// Neversoft lowercase CRC32 without final XOR (matches GH3 QB keys).
uint32_t QbKeyCrc(const std::string& s);

// Scans <user_data_root>/0000000000000000/415607F7/00000002/ and keeps
// _gh3ns_catalog_cache/ synchronized with all installed DLC song packages.
// Safe to call at startup before Runtime creation; never modifies original game files
// or individual user packages.
SyncResult SyncCatalog(const std::filesystem::path& user_data_root);

}  // namespace gh3::custom_songs
