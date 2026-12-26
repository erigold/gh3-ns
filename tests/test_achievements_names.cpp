#include "achievements_names.h"

#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <sstream>
#include <string>
#include <unistd.h>
#include <vector>

namespace fs = std::filesystem;

static std::string ReadAll(const fs::path& p) {
  std::ifstream in(p, std::ios::binary);
  assert(in.good());
  std::ostringstream ss;
  ss << in.rdbuf();
  return ss.str();
}

int main() {
  using namespace gh3::achievements_names;

  std::vector<AchievementExportEntry> entries;
  {
    AchievementExportEntry a{};
    a.id = 35;
    a.gamerscore = 5;
    a.flags = 9;
    a.texts.push_back({"english", "Bronze Streaker", "Earn a 100 note Streak\r\n",
                       "Earn a 100 note Streak"});
    a.texts.push_back({"spanish", "Quematrastes de bronce",
                       "Consigue una racha de \"100\" notas", "Racha bloqueada"});
    entries.push_back(a);
  }
  {
    AchievementExportEntry s{};
    s.id = 53;
    s.gamerscore = 5;
    s.flags = 1;  // secret (show_unachieved bit 0x8 unset)
    s.texts.push_back({"english", "Blowin' It", "Fail any song 10 times", ""});
    entries.push_back(s);
  }

  const std::string toml = FormatNamesToml(0x415607F7u, entries);
  assert(toml.find("title_id = \"415607F7\"") != std::string::npos);
  assert(toml.find("id = 35") != std::string::npos);
  assert(toml.find("gamerscore = 5") != std::string::npos);
  assert(toml.find("flags = 9") != std::string::npos);
  assert(toml.find("flags = 1") != std::string::npos);
  // Trailing CR/LF stripped and embedded quotes escaped cleanly
  assert(toml.find("description_english = \"Earn a 100 note Streak\"\n") != std::string::npos);
  assert(toml.find("description_spanish = \"Consigue una racha de \\\"100\\\" notas\"") !=
         std::string::npos);

  char tmpl[] = "/tmp/gh3_p7_names_test_XXXXXX";
  char* dir_c = ::mkdtemp(tmpl);
  assert(dir_c != nullptr);
  const fs::path root(dir_c);

  // Place an unrelated rexglue unlock file that MUST remain byte-for-byte untouched.
  fs::create_directories(root / "achievements");
  const fs::path unlock_file = root / "achievements" / "415607F7.toml";
  const std::string unlock_orig = "[unlocked.35]\nfiletime = 134120549381336476\n";
  {
    std::ofstream out(unlock_file, std::ios::binary);
    out << unlock_orig;
  }

  // 1. Initial write creates names.toml cleanly.
  auto r1 = WriteNamesFileIfChanged(root, toml, 2, 2);
  assert(r1.error.empty() && r1.written && !r1.skipped_unchanged);
  assert(ReadAll(root / "achievements" / "names.toml") == toml);
  assert(!fs::exists(root / "achievements" / "names.toml.tmp"));

  // 2. Second identical write skips SD write (idempotent).
  auto r2 = WriteNamesFileIfChanged(root, toml, 2, 2);
  assert(r2.error.empty() && !r2.written && r2.skipped_unchanged);

  // 3. Corrupted names.toml on disk is safely overwritten on next boot.
  {
    std::ofstream out(root / "achievements" / "names.toml", std::ios::binary | std::ios::trunc);
    out << "corrupt{{{";
  }
  auto r3 = WriteNamesFileIfChanged(root, toml, 2, 2);
  assert(r3.error.empty() && r3.written && !r3.skipped_unchanged);
  assert(ReadAll(root / "achievements" / "names.toml") == toml);

  // 4. Non-throwing graceful failure when path cannot be created (file blocking directory).
  const fs::path blocked = root / "blocked_file";
  {
    std::ofstream out(blocked, std::ios::binary);
    out << "x";
  }
  auto r4 = WriteNamesFileIfChanged(blocked, toml, 2, 2);
  assert(!r4.error.empty() && !r4.written);

  // 5. Unlock file untouched byte-for-byte throughout.
  assert(ReadAll(unlock_file) == unlock_orig);

  std::error_code ec;
  fs::remove_all(root, ec);
  std::printf("gh3 achievements_names host tests passed\n");
  return 0;
}
