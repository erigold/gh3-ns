#include "achievements_names.h"

#include <cerrno>
#include <chrono>
#include <cstdio>
#include <cstring>
#include <fcntl.h>
#include <fstream>
#include <sstream>
#include <unistd.h>

#ifndef GH3_ACHIEVEMENTS_HOST_UNIT_TEST
#include <rex/runtime.h>
#include <rex/system/kernel_state.h>
#include <rex/system/util/xdbf_utils.h>
#endif

namespace gh3::achievements_names {
namespace {

std::string TrimTrailingNewlines(std::string_view raw) {
  size_t end = raw.size();
  while (end > 0 && (raw[end - 1] == '\r' || raw[end - 1] == '\n')) {
    --end;
  }
  return std::string(raw.substr(0, end));
}

std::string EscapeTomlBasicString(std::string_view raw) {
  std::string cleaned = TrimTrailingNewlines(raw);
  std::string out;
  out.reserve(cleaned.size() + 8);
  for (unsigned char c : cleaned) {
    switch (c) {
      case '"':
        out += "\\\"";
        break;
      case '\\':
        out += "\\\\";
        break;
      case '\b':
        out += "\\b";
        break;
      case '\t':
        out += "\\t";
        break;
      case '\n':
        out += "\\n";
        break;
      case '\f':
        out += "\\f";
        break;
      case '\r':
        out += "\\r";
        break;
      default:
        if (c < 0x20u || c == 0x7Fu) {
          char ubuf[8];
          std::snprintf(ubuf, sizeof ubuf, "\\u%04X", static_cast<unsigned>(c));
          out += ubuf;
        } else {
          out.push_back(static_cast<char>(c));
        }
        break;
    }
  }
  return out;
}

bool WriteAllAndSync(const std::filesystem::path& path, const std::string& data,
                     std::string& out_error) {
  const std::string p = path.string();
  int fd = ::open(p.c_str(), O_WRONLY | O_CREAT | O_TRUNC, 0644);
  if (fd < 0) {
    out_error = std::string("open failed: ") + std::strerror(errno);
    return false;
  }
  size_t off = 0;
  bool ok = true;
  while (off < data.size()) {
    ssize_t n = ::write(fd, data.data() + off, data.size() - off);
    if (n < 0) {
      if (errno == EINTR) continue;
      out_error = std::string("write failed: ") + std::strerror(errno);
      ok = false;
      break;
    }
    if (n == 0) {
      out_error = "short write";
      ok = false;
      break;
    }
    off += static_cast<size_t>(n);
  }
  if (ok && ::fsync(fd) != 0) {
    out_error = std::string("fsync failed: ") + std::strerror(errno);
    ok = false;
  }
  if (::close(fd) != 0 && ok) {
    out_error = std::string("close failed: ") + std::strerror(errno);
    ok = false;
  }
  if (!ok) {
    ::unlink(p.c_str());
  }
  return ok;
}

}  // namespace

std::string FormatNamesToml(uint32_t title_id,
                            const std::vector<AchievementExportEntry>& entries) {
  char tid[16];
  std::snprintf(tid, sizeof tid, "%08X", static_cast<unsigned>(title_id));

  std::string out;
  out.reserve(entries.size() * 512u + 256u);
  out += "# Achievement metadata exported by GH3-NS from the user's default.xex XDBF.\n";
  out += "# Compatible with PortZone (guillermedev75/gh3-nx#1) and external viewers.\n\n";
  out += "title_id = \"";
  out += tid;
  out += "\"\n";

  for (const auto& e : entries) {
    out += "\n[[achievements]]\n";
    out += "id = " + std::to_string(e.id) + "\n";
    out += "gamerscore = " + std::to_string(e.gamerscore) + "\n";
    out += "flags = " + std::to_string(e.flags) + "\n";
    for (const auto& t : e.texts) {
      if (t.language_key.empty()) continue;
      out += "label_" + t.language_key + " = \"" + EscapeTomlBasicString(t.label) + "\"\n";
      out += "description_" + t.language_key + " = \"" + EscapeTomlBasicString(t.description) +
             "\"\n";
      out += "locked_" + t.language_key + " = \"" + EscapeTomlBasicString(t.locked) + "\"\n";
    }
  }
  return out;
}

SyncResult WriteNamesFileIfChanged(const std::filesystem::path& user_data_root,
                                   const std::string& content,
                                   size_t achievement_count,
                                   size_t language_count) {
  const auto t0 = std::chrono::steady_clock::now();
  SyncResult res{};
  res.achievement_count = achievement_count;
  res.language_count = language_count;

  auto finish = [&]() -> SyncResult {
    const auto t1 = std::chrono::steady_clock::now();
    res.elapsed_ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
    return res;
  };

  if (user_data_root.empty() || content.empty()) {
    res.error = "empty user_data_root or content";
    return finish();
  }

  const std::filesystem::path dir = user_data_root / "achievements";
  const std::filesystem::path target = dir / "names.toml";

  // Idempotency fast path: avoid redundant SD writes when names.toml is already identical.
  {
    std::ifstream in(target, std::ios::binary);
    if (in) {
      std::ostringstream existing;
      existing << in.rdbuf();
      if (in.good() || in.eof()) {
        if (existing.str() == content) {
          res.skipped_unchanged = true;
          return finish();
        }
      }
    }
  }

  std::error_code ec;
  std::filesystem::create_directories(dir, ec);
  if (ec) {
    res.error = "create_directories failed: " + ec.message();
    return finish();
  }

  const std::filesystem::path tmp = dir / "names.toml.tmp";
  std::string write_err;
  if (!WriteAllAndSync(tmp, content, write_err)) {
    res.error = write_err;
    return finish();
  }

  // On Switch FAT32/exFAT, rename over an existing file can return EEXIST.
  std::filesystem::remove(target, ec);
  ec.clear();
  std::filesystem::rename(tmp, target, ec);
  if (ec) {
    std::error_code rm_ec;
    std::filesystem::remove(tmp, rm_ec);
    res.error = "rename failed: " + ec.message();
    return finish();
  }

  res.written = true;
  return finish();
}

#ifndef GH3_ACHIEVEMENTS_HOST_UNIT_TEST
SyncResult SyncNames(rex::Runtime* runtime) {
  const auto t0 = std::chrono::steady_clock::now();
  SyncResult res{};
  auto finish = [&]() -> SyncResult {
    const auto t1 = std::chrono::steady_clock::now();
    res.elapsed_ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
    return res;
  };

  if (!runtime) {
    res.error = "null runtime";
    return finish();
  }
  auto* ks = runtime->kernel_state();
  if (!ks) {
    res.error = "null kernel_state";
    return finish();
  }
  const rex::system::util::XdbfGameData db = ks->title_xdbf();
  if (!db.is_valid()) {
    res.error = "title XDBF unavailable";
    return finish();
  }
  const auto raw_entries = db.GetAchievements();
  if (raw_entries.empty()) {
    res.error = "no achievements in XDBF";
    return finish();
  }

  struct LangSpec {
    rex::system::XLanguage lang;
    const char* key;
  };
  static constexpr LangSpec kLangs[] = {
      {rex::system::XLanguage::kEnglish, "english"},
      {rex::system::XLanguage::kGerman, "german"},
      {rex::system::XLanguage::kFrench, "french"},
      {rex::system::XLanguage::kSpanish, "spanish"},
      {rex::system::XLanguage::kItalian, "italian"},
  };

  std::vector<LangSpec> active_langs;
  for (const auto& l : kLangs) {
    if (!db.title(l.lang).empty()) {
      active_langs.push_back(l);
    }
  }
  if (active_langs.empty()) {
    active_langs.push_back({db.default_language(), "english"});
  }

  std::vector<AchievementExportEntry> exported;
  exported.reserve(raw_entries.size());
  for (const auto& e : raw_entries) {
    AchievementExportEntry item{};
    item.id = static_cast<uint32_t>(static_cast<uint16_t>(e.id));
    item.gamerscore = static_cast<uint32_t>(static_cast<uint16_t>(e.gamerscore));
    item.flags = static_cast<uint32_t>(e.flags);
    item.texts.reserve(active_langs.size());
    for (const auto& l : active_langs) {
      LocalizedText lt{};
      lt.language_key = l.key;
      lt.label = db.GetStringTableEntry(l.lang, static_cast<uint16_t>(e.label_id));
      lt.description = db.GetStringTableEntry(l.lang, static_cast<uint16_t>(e.description_id));
      lt.locked = db.GetStringTableEntry(l.lang, static_cast<uint16_t>(e.unachieved_id));
      item.texts.push_back(std::move(lt));
    }
    exported.push_back(std::move(item));
  }

  const std::string content = FormatNamesToml(ks->title_id(), exported);
  SyncResult wres =
      WriteNamesFileIfChanged(runtime->user_data_root(), content, exported.size(),
                              active_langs.size());
  const auto t1 = std::chrono::steady_clock::now();
  wres.elapsed_ms = std::chrono::duration<double, std::milli>(t1 - t0).count();
  return wres;
}
#endif

}  // namespace gh3::achievements_names
