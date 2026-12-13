// custom_songs.cpp - Automatic multi-package DLC catalog merger for GH3 Xbox 360 customs.
// Format reference: Onyx Music Game Toolkit (GPL-3.0, https://github.com/mtolly/onyx).

#include "custom_songs.h"

#include <algorithm>
#include <array>
#include <cctype>
#include <chrono>
#include <cstring>
#include <fstream>
#include <map>
#include <memory>
#include <optional>
#include <sstream>
#include <utility>

namespace gh3::custom_songs {
namespace {

constexpr uint8_t kTypeInteger = 0x01;
constexpr uint8_t kTypeFloat = 0x02;
constexpr uint8_t kTypeString = 0x03;
constexpr uint8_t kTypeStringW = 0x04;
constexpr uint8_t kTypeFloatsX2 = 0x05;
constexpr uint8_t kTypeFloatsX3 = 0x06;
constexpr uint8_t kTypeScript = 0x07;
constexpr uint8_t kTypeStruct = 0x0A;
constexpr uint8_t kTypeArray = 0x0C;
constexpr uint8_t kTypeQbKey = 0x0D;
constexpr uint8_t kTypeQbKeyString = 0x1A;
constexpr uint8_t kTypeStringPointer = 0x1B;
constexpr uint8_t kTypeQbKeyStringQs = 0x1C;

constexpr std::array<uint8_t, 20> kQbHeaderGH3 = {
    0x1C, 0x08, 0x02, 0x04, 0x10, 0x04, 0x08, 0x0C, 0x0C, 0x08,
    0x02, 0x04, 0x14, 0x02, 0x04, 0x0C, 0x10, 0x10, 0x0C, 0x00,
};

constexpr std::array<uint8_t, 28> kEmptyQb = {
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x1C, 0x1C, 0x08, 0x02, 0x04, 0x10, 0x04,
    0x08, 0x0C, 0x0C, 0x08, 0x02, 0x04, 0x14, 0x02, 0x04, 0x0C, 0x10, 0x10, 0x0C, 0x00,
};

std::string ToLowerAscii(std::string s) {
  for (char& c : s) {
    c = static_cast<char>(std::tolower(static_cast<unsigned char>(c)));
  }
  return s;
}

uint32_t RdBe32(const uint8_t* p) {
  return (static_cast<uint32_t>(p[0]) << 24) | (static_cast<uint32_t>(p[1]) << 16) |
         (static_cast<uint32_t>(p[2]) << 8) | static_cast<uint32_t>(p[3]);
}

void WrBe32(std::vector<uint8_t>& out, uint32_t v) {
  out.push_back(static_cast<uint8_t>((v >> 24) & 0xFF));
  out.push_back(static_cast<uint8_t>((v >> 16) & 0xFF));
  out.push_back(static_cast<uint8_t>((v >> 8) & 0xFF));
  out.push_back(static_cast<uint8_t>(v & 0xFF));
}

void PatchBe32(std::vector<uint8_t>& out, size_t pos, uint32_t v) {
  out[pos + 0] = static_cast<uint8_t>((v >> 24) & 0xFF);
  out[pos + 1] = static_cast<uint8_t>((v >> 16) & 0xFF);
  out[pos + 2] = static_cast<uint8_t>((v >> 8) & 0xFF);
  out[pos + 3] = static_cast<uint8_t>(v & 0xFF);
}

bool ReadWholeFile(const std::filesystem::path& path, std::vector<uint8_t>& out) {
  std::ifstream f(path, std::ios::binary | std::ios::ate);
  if (!f) return false;
  const std::streamsize sz = f.tellg();
  if (sz < 0) return false;
  out.resize(static_cast<size_t>(sz));
  f.seekg(0, std::ios::beg);
  return sz == 0 || static_cast<bool>(f.read(reinterpret_cast<char*>(out.data()), sz));
}

bool WriteWholeFileAtomic(const std::filesystem::path& path, const std::vector<uint8_t>& data) {
  std::filesystem::path tmp = path;
  tmp += ".tmp";
  {
    std::ofstream f(tmp, std::ios::binary | std::ios::trunc);
    if (!f) return false;
    if (!data.empty()) {
      f.write(reinterpret_cast<const char*>(data.data()),
              static_cast<std::streamsize>(data.size()));
    }
    f.flush();
    if (!f) {
      std::error_code rm_ec;
      std::filesystem::remove(tmp, rm_ec);
      return false;
    }
  }
  std::error_code ec;
  std::filesystem::rename(tmp, path, ec);
  if (ec) {
    // Some filesystems (e.g. FAT32/Horizon rename over existing) require removing destination first.
    std::error_code rm_ec;
    std::filesystem::remove(path, rm_ec);
    ec.clear();
    std::filesystem::rename(tmp, path, ec);
    if (ec) {
      std::filesystem::remove(tmp, rm_ec);
      return false;
    }
  }
  return true;
}

bool WriteWholeTextAtomic(const std::filesystem::path& path, const std::string& text) {
  std::vector<uint8_t> bytes(text.begin(), text.end());
  return WriteWholeFileAtomic(path, bytes);
}

std::optional<std::string> ReadWholeText(const std::filesystem::path& path) {
  std::ifstream f(path, std::ios::binary);
  if (!f) return std::nullopt;
  std::ostringstream ss;
  ss << f.rdbuf();
  return ss.str();
}

// ---- Minimal PAK reader / writer (uncompressed Neversoft Xbox 360 PAK) ----

struct PakQbNode {
  uint32_t fn_key = 0;
  uint32_t fn_crc = 0;
  std::vector<uint8_t> data;
};

std::optional<PakQbNode> ExtractFirstQbFromPak(const std::vector<uint8_t>& pak) {
  const uint32_t kExtQb = QbKeyCrc(".qb");
  const uint32_t kExtLast = QbKeyCrc(".last");
  constexpr uint32_t kExtLastAlt = 0xB524565Fu;

  size_t off = 0;
  while (off + 32 <= pak.size()) {
    const uint32_t ext = RdBe32(pak.data() + off + 0);
    const uint32_t rel_off = RdBe32(pak.data() + off + 4);
    const uint32_t size = RdBe32(pak.data() + off + 8);
    const uint32_t fn_key = RdBe32(pak.data() + off + 16);
    const uint32_t fn_crc = RdBe32(pak.data() + off + 20);
    const uint32_t flags = RdBe32(pak.data() + off + 28);

    if (ext == kExtLast || ext == kExtLastAlt) {
      break;
    }

    const size_t entry_stride = (flags & 0x20u) ? 192u : 32u;
    if (ext == kExtQb) {
      const uint64_t abs_off = static_cast<uint64_t>(off) + static_cast<uint64_t>(rel_off);
      if (abs_off <= pak.size() && size <= pak.size() - abs_off) {
        PakQbNode node;
        node.fn_key = fn_key;
        node.fn_crc = fn_crc;
        node.data.assign(pak.begin() + static_cast<std::ptrdiff_t>(abs_off),
                         pak.begin() + static_cast<std::ptrdiff_t>(abs_off + size));
        return node;
      }
      return std::nullopt;
    }
    off += entry_stride;
  }
  return std::nullopt;
}

size_t PakPadLen(size_t n) {
  const size_t rem = n % 0x10;
  const size_t aligned = (rem == 0) ? n : ((n / 0x10) + 1) * 0x10;
  return aligned + 0x10;
}

struct PakWriteNode {
  uint32_t file_type = 0;
  uint32_t fn_key = 0;
  uint32_t fn_crc = 0;
  std::vector<uint8_t> data;
};

std::vector<uint8_t> BuildPak(const std::vector<PakWriteNode>& nodes) {
  constexpr size_t kDataStart = 0x1000;
  std::vector<uint8_t> headers;
  std::vector<uint8_t> bodies;
  headers.reserve(kDataStart);

  size_t pos = kDataStart;
  for (size_t i = 0; i < nodes.size(); ++i) {
    const auto& n = nodes[i];
    const uint32_t sz = static_cast<uint32_t>(n.data.size());
    const uint32_t rel_off = static_cast<uint32_t>(pos - 32 * i);
    WrBe32(headers, n.file_type);
    WrBe32(headers, rel_off);
    WrBe32(headers, sz);
    WrBe32(headers, 0);
    WrBe32(headers, n.fn_key);
    WrBe32(headers, n.fn_crc);
    WrBe32(headers, 0);
    WrBe32(headers, 0);

    const size_t padded = PakPadLen(n.data.size());
    bodies.insert(bodies.end(), n.data.begin(), n.data.end());
    bodies.insert(bodies.end(), padded - n.data.size(), 0x00);
    pos += padded;
  }

  if (headers.size() < kDataStart) {
    headers.insert(headers.end(), kDataStart - headers.size(), 0x00);
  }
  std::vector<uint8_t> out;
  out.reserve(headers.size() + bodies.size() + 0xCF0);
  out.insert(out.end(), headers.begin(), headers.end());
  out.insert(out.end(), bodies.begin(), bodies.end());
  out.insert(out.end(), 0xCF0, 0xAB);
  return out;
}

// ---- Minimal GH3 Big-Endian QB AST (read & write, preserves all struct item types) ----

struct QbItem;

struct QbArray {
  uint8_t elem_type = 0;  // 0 = empty
  std::vector<uint32_t> u32s;
  std::vector<std::string> strings;
  std::vector<std::vector<uint8_t>> wstrings_be;  // UTF-16BE bytes without null terminator
  std::vector<std::pair<uint32_t, uint32_t>> f2s;
  std::vector<std::array<uint32_t, 3>> f3s;
  std::vector<std::vector<QbItem>> structs;
  std::vector<QbArray> arrays;
};

struct QbItem {
  uint8_t type = 0;
  uint32_t key = 0;
  uint32_t u32_val = 0;
  std::string str_val;
  std::vector<uint8_t> wstr_be_val;  // UTF-16BE bytes without null terminator
  std::array<uint32_t, 3> floats_raw = {0, 0, 0};
  std::vector<QbItem> struct_val;
  QbArray array_val;
};

class QbReader {
 public:
  QbReader(const uint8_t* data, size_t size) : data_(data), size_(size) {}

  bool ParseDownloadSonglistProps(
      std::vector<std::pair<uint32_t, std::vector<QbItem>>>& out_songs) {
    if (size_ < 28) return false;
    const uint32_t fsize = RdBe32(data_ + 4);
    if (fsize < 28 || fsize > size_) return false;
    end_ = fsize;
    pos_ = 28;

    const uint32_t kTargetProps = QbKeyCrc("download_songlist_props");
    bool found = false;

    while (pos_ < end_) {
      uint8_t tw[4];
      if (!ReadBytes(tw, 4)) return false;
      if (tw[0] != 0 || tw[3] != 0) return false;
      const uint8_t stype = tw[2];
      uint32_t item_key = 0, file_id = 0;
      if (!ReadU32(item_key) || !ReadU32(file_id)) return false;

      if (stype == kTypeInteger || stype == kTypeFloat || stype == kTypeQbKey ||
          stype == kTypeQbKeyString || stype == kTypeQbKeyStringQs ||
          stype == kTypeStringPointer) {
        uint32_t v1 = 0, v2 = 0;
        if (!ReadU32(v1) || !ReadU32(v2)) return false;
      } else if (stype == kTypeArray) {
        QbArray dummy;
        uint32_t next_p = 0;
        if (!ReadArray(dummy, next_p)) return false;
      } else if (stype == kTypeStruct) {
        uint32_t p1 = 0, reserved = 0;
        if (!ReadU32(p1) || !ReadU32(reserved)) return false;
        if (!At(p1)) return false;
        std::vector<QbItem> items;
        if (!ReadStruct(items)) return false;
        if (item_key == kTargetProps) {
          found = true;
          for (auto& it : items) {
            if (it.type == kTypeStruct) {
              out_songs.emplace_back(it.key, std::move(it.struct_val));
            }
          }
        }
      } else if (stype == kTypeScript) {
        uint32_t p1 = 0, reserved = 0;
        if (!ReadU32(p1) || !ReadU32(reserved) || !At(p1)) return false;
        uint32_t csum = 0, dec_sz = 0, comp_sz = 0;
        if (!ReadU32(csum) || !ReadU32(dec_sz) || !ReadU32(comp_sz)) return false;
        if (!Skip(comp_sz)) return false;
        Align4();
      } else if (stype == kTypeString) {
        uint32_t p1 = 0, reserved = 0;
        if (!ReadU32(p1) || !ReadU32(reserved) || !At(p1)) return false;
        std::string s;
        if (!ReadCString(s)) return false;
        Align4();
      } else if (stype == kTypeStringW) {
        uint32_t p1 = 0, reserved = 0;
        if (!ReadU32(p1) || !ReadU32(reserved) || !At(p1)) return false;
        std::vector<uint8_t> ws;
        if (!ReadWStringBE(ws)) return false;
        Align4();
      } else if (stype == kTypeFloatsX2) {
        uint32_t p1 = 0, reserved = 0;
        if (!ReadU32(p1) || !ReadU32(reserved) || !At(p1)) return false;
        uint32_t a, b;
        if (!ReadFloatsX2(a, b)) return false;
      } else if (stype == kTypeFloatsX3) {
        uint32_t p1 = 0, reserved = 0;
        if (!ReadU32(p1) || !ReadU32(reserved) || !At(p1)) return false;
        std::array<uint32_t, 3> f3;
        if (!ReadFloatsX3(f3)) return false;
      } else {
        return false;
      }
    }
    return found;
  }

 private:
  bool At(uint32_t expected) const { return pos_ == expected; }

  bool ReadBytes(uint8_t* dst, size_t n) {
    if (pos_ + n > end_) return false;
    std::memcpy(dst, data_ + pos_, n);
    pos_ += n;
    return true;
  }

  bool Skip(size_t n) {
    if (pos_ + n > end_) return false;
    pos_ += n;
    return true;
  }

  bool ReadU32(uint32_t& out) {
    if (pos_ + 4 > end_) return false;
    out = RdBe32(data_ + pos_);
    pos_ += 4;
    return true;
  }

  void Align4() {
    const size_t r = pos_ % 4;
    if (r != 0 && pos_ + (4 - r) <= end_) {
      pos_ += (4 - r);
    }
  }

  bool ReadCString(std::string& out) {
    out.clear();
    while (pos_ < end_) {
      const uint8_t b = data_[pos_++];
      if (b == 0) return true;
      out.push_back(static_cast<char>(b));
    }
    return false;
  }

  bool ReadWStringBE(std::vector<uint8_t>& out) {
    out.clear();
    while (pos_ + 2 <= end_) {
      const uint8_t hi = data_[pos_++];
      const uint8_t lo = data_[pos_++];
      if (hi == 0 && lo == 0) return true;
      out.push_back(hi);
      out.push_back(lo);
    }
    return false;
  }

  bool ReadFloatsX2(uint32_t& a, uint32_t& b) {
    uint8_t tw[4];
    if (!ReadBytes(tw, 4)) return false;
    if (!(tw[0] == 0 && tw[1] == 1 && tw[2] == 0 && tw[3] == 0)) return false;
    return ReadU32(a) && ReadU32(b);
  }

  bool ReadFloatsX3(std::array<uint32_t, 3>& out) {
    uint8_t tw[4];
    if (!ReadBytes(tw, 4)) return false;
    if (!(tw[0] == 0 && tw[1] == 1 && tw[2] == 0 && tw[3] == 0)) return false;
    return ReadU32(out[0]) && ReadU32(out[1]) && ReadU32(out[2]);
  }

  static std::optional<uint8_t> DecodeStructItemType(const uint8_t tw[4]) {
    if (tw[0] == 0 && tw[1] == 1 && tw[2] != 0 && tw[3] == 0) {
      return tw[2];
    }
    if (tw[0] == 0 && (tw[1] & 0x80) != 0 && tw[2] == 0 && tw[3] == 0) {
      return static_cast<uint8_t>(tw[1] & 0x7F);
    }
    return std::nullopt;
  }

  bool ReadSubArray(QbArray& out, int depth = 0) {
    if (depth > 32) return false;
    uint8_t tw[4];
    if (!ReadBytes(tw, 4)) return false;
    if (!(tw[0] == 0 && tw[1] == 1 && tw[3] == 0)) return false;
    const uint8_t atype = tw[2];
    uint32_t len = 0;
    if (!ReadU32(len)) return false;
    if (len == 0) {
      out.elem_type = 0;
      return Skip(4);
    }
    if (len > (end_ - pos_) / 4) return false;
    if (len > 1) {
      uint32_t p3 = 0;
      if (!ReadU32(p3) || !At(p3)) return false;
    }
    if (len > (end_ - pos_) / 4) return false;
    out.elem_type = atype;
    if (atype == kTypeQbKey || atype == kTypeInteger || atype == kTypeFloat ||
        atype == kTypeQbKeyStringQs || atype == kTypeQbKeyString ||
        atype == kTypeStringPointer) {
      out.u32s.resize(len);
      for (uint32_t i = 0; i < len; ++i) {
        if (!ReadU32(out.u32s[i])) return false;
      }
      return true;
    }
    std::vector<uint32_t> ptrs(len);
    for (uint32_t i = 0; i < len; ++i) {
      if (!ReadU32(ptrs[i])) return false;
    }
    if (atype == kTypeStruct) {
      out.structs.resize(len);
      for (uint32_t i = 0; i < len; ++i) {
        if (!At(ptrs[i]) || !ReadStruct(out.structs[i], depth + 1)) return false;
      }
      return true;
    }
    if (atype == kTypeArray) {
      out.arrays.resize(len);
      for (uint32_t i = 0; i < len; ++i) {
        if (!At(ptrs[i]) || !ReadSubArray(out.arrays[i], depth + 1)) return false;
      }
      return true;
    }
    if (atype == kTypeString) {
      out.strings.resize(len);
      for (uint32_t i = 0; i < len; ++i) {
        if (!At(ptrs[i]) || !ReadCString(out.strings[i])) return false;
      }
      Align4();
      return true;
    }
    if (atype == kTypeStringW) {
      out.wstrings_be.resize(len);
      for (uint32_t i = 0; i < len; ++i) {
        if (!At(ptrs[i]) || !ReadWStringBE(out.wstrings_be[i])) return false;
      }
      Align4();
      return true;
    }
    if (atype == kTypeFloatsX2) {
      out.f2s.resize(len);
      for (uint32_t i = 0; i < len; ++i) {
        if (!At(ptrs[i]) || !ReadFloatsX2(out.f2s[i].first, out.f2s[i].second)) return false;
      }
      return true;
    }
    if (atype == kTypeFloatsX3) {
      out.f3s.resize(len);
      for (uint32_t i = 0; i < len; ++i) {
        if (!At(ptrs[i]) || !ReadFloatsX3(out.f3s[i])) return false;
      }
      return true;
    }
    return false;
  }

  bool ReadArray(QbArray& out, uint32_t& next_ptr, int depth = 0) {
    uint32_t p1 = 0;
    if (!ReadU32(p1) || !ReadU32(next_ptr) || !At(p1)) return false;
    return ReadSubArray(out, depth + 1);
  }

  bool ReadStruct(std::vector<QbItem>& out, int depth = 0) {
    if (depth > 32) return false;
    uint8_t tw[4];
    if (!ReadBytes(tw, 4)) return false;
    if (!(tw[0] == 0 && tw[1] == 0 && tw[2] == 1 && tw[3] == 0)) return false;
    uint32_t first_item = 0;
    if (!ReadU32(first_item)) return false;
    if (first_item == 0) return true;
    if (!At(first_item)) return false;

    while (true) {
      uint8_t itw[4];
      if (!ReadBytes(itw, 4)) return false;
      const auto itype_opt = DecodeStructItemType(itw);
      if (!itype_opt) return false;

      QbItem item;
      item.type = *itype_opt;
      if (!ReadU32(item.key)) return false;

      uint32_t next_pos = 0;
      if (item.type == kTypeQbKey || item.type == kTypeQbKeyStringQs ||
          item.type == kTypeQbKeyString || item.type == kTypeStringPointer ||
          item.type == kTypeInteger || item.type == kTypeFloat) {
        if (!ReadU32(item.u32_val) || !ReadU32(next_pos)) return false;
      } else if (item.type == kTypeString) {
        uint32_t start = 0;
        if (!ReadU32(start) || !ReadU32(next_pos) || !At(start)) return false;
        if (!ReadCString(item.str_val)) return false;
        Align4();
      } else if (item.type == kTypeStringW) {
        uint32_t start = 0;
        if (!ReadU32(start) || !ReadU32(next_pos) || !At(start)) return false;
        if (!ReadWStringBE(item.wstr_be_val)) return false;
        Align4();
      } else if (item.type == kTypeArray) {
        if (!ReadArray(item.array_val, next_pos, depth + 1)) return false;
      } else if (item.type == kTypeFloatsX2) {
        uint32_t p1 = 0;
        if (!ReadU32(p1) || !ReadU32(next_pos) || !At(p1)) return false;
        if (!ReadFloatsX2(item.floats_raw[0], item.floats_raw[1])) return false;
      } else if (item.type == kTypeFloatsX3) {
        uint32_t p1 = 0;
        if (!ReadU32(p1) || !ReadU32(next_pos) || !At(p1)) return false;
        if (!ReadFloatsX3(item.floats_raw)) return false;
      } else if (item.type == kTypeStruct) {
        uint32_t p1 = 0;
        if (!ReadU32(p1) || !ReadU32(next_pos) || !At(p1)) return false;
        if (!ReadStruct(item.struct_val, depth + 1)) return false;
      } else {
        return false;
      }

      out.push_back(std::move(item));
      if (next_pos == 0) return true;
      if (!At(next_pos)) return false;
    }
  }

  const uint8_t* data_;
  size_t size_;
  size_t end_ = 0;
  size_t pos_ = 0;
};

class QbWriter {
 public:
  void Begin() {
    buf_.clear();
    WrBe32(buf_, 0);
    size_ptr_ = Reserve();
    buf_.insert(buf_.end(), kQbHeaderGH3.begin(), kQbHeaderGH3.end());
  }

  void WriteSectionStruct(uint32_t key, uint32_t file_id, const std::vector<QbItem>& items) {
    PutSectionTypeWord(kTypeStruct);
    WrBe32(buf_, key);
    WrBe32(buf_, file_id);
    const size_t p = Reserve();
    WrBe32(buf_, 0);
    Fill(p);
    WriteStruct(items);
  }

  void WriteSectionArray(uint32_t key, uint32_t file_id, const QbArray& arr) {
    PutSectionTypeWord(kTypeArray);
    WrBe32(buf_, key);
    WrBe32(buf_, file_id);
    const size_t p2 = WriteArray(arr);
    PatchBe32(buf_, p2, 0);
  }

  std::vector<uint8_t> Finish() {
    PatchBe32(buf_, size_ptr_, static_cast<uint32_t>(buf_.size()));
    return std::move(buf_);
  }

 private:
  size_t Reserve() {
    const size_t p = buf_.size();
    WrBe32(buf_, 0xDEADBEEFu);
    return p;
  }

  void Fill(size_t p) { PatchBe32(buf_, p, static_cast<uint32_t>(buf_.size())); }

  void PadTo4() {
    while (buf_.size() % 4 != 0) buf_.push_back(0);
  }

  void PutSectionTypeWord(uint8_t t) {
    buf_.push_back(0x00);
    buf_.push_back(0x20);
    buf_.push_back(t);
    buf_.push_back(0x00);
  }

  void PutItemTypeWord(uint8_t t) {
    buf_.push_back(0x00);
    buf_.push_back(static_cast<uint8_t>(0x80u | t));
    buf_.push_back(0x00);
    buf_.push_back(0x00);
  }

  void WriteSubArray(const QbArray& arr) {
    size_t len = 0;
    if (arr.elem_type == 0) {
      len = 0;
    } else if (arr.elem_type == kTypeQbKey || arr.elem_type == kTypeInteger ||
               arr.elem_type == kTypeFloat || arr.elem_type == kTypeQbKeyStringQs ||
               arr.elem_type == kTypeQbKeyString || arr.elem_type == kTypeStringPointer) {
      len = arr.u32s.size();
    } else if (arr.elem_type == kTypeStruct) {
      len = arr.structs.size();
    } else if (arr.elem_type == kTypeArray) {
      len = arr.arrays.size();
    } else if (arr.elem_type == kTypeString) {
      len = arr.strings.size();
    } else if (arr.elem_type == kTypeStringW) {
      len = arr.wstrings_be.size();
    } else if (arr.elem_type == kTypeFloatsX2) {
      len = arr.f2s.size();
    } else if (arr.elem_type == kTypeFloatsX3) {
      len = arr.f3s.size();
    }

    if (len == 0) {
      buf_.insert(buf_.end(), {0x00, 0x01, 0x00, 0x00});
      WrBe32(buf_, 0);
      WrBe32(buf_, 0);
      return;
    }

    buf_.insert(buf_.end(), {0x00, 0x01, arr.elem_type, 0x00});
    WrBe32(buf_, static_cast<uint32_t>(len));
    if (len > 1) {
      const size_t p = Reserve();
      Fill(p);
    }

    if (arr.elem_type == kTypeQbKey || arr.elem_type == kTypeInteger ||
        arr.elem_type == kTypeFloat || arr.elem_type == kTypeQbKeyStringQs ||
        arr.elem_type == kTypeQbKeyString || arr.elem_type == kTypeStringPointer) {
      for (uint32_t v : arr.u32s) WrBe32(buf_, v);
      return;
    }

    std::vector<size_t> ptrs(len);
    for (size_t i = 0; i < len; ++i) ptrs[i] = Reserve();

    if (arr.elem_type == kTypeStruct) {
      for (size_t i = 0; i < len; ++i) {
        Fill(ptrs[i]);
        WriteStruct(arr.structs[i]);
      }
    } else if (arr.elem_type == kTypeArray) {
      for (size_t i = 0; i < len; ++i) {
        Fill(ptrs[i]);
        WriteSubArray(arr.arrays[i]);
      }
    } else if (arr.elem_type == kTypeString) {
      for (size_t i = 0; i < len; ++i) {
        Fill(ptrs[i]);
        buf_.insert(buf_.end(), arr.strings[i].begin(), arr.strings[i].end());
        buf_.push_back(0);
      }
      PadTo4();
    } else if (arr.elem_type == kTypeStringW) {
      for (size_t i = 0; i < len; ++i) {
        Fill(ptrs[i]);
        buf_.insert(buf_.end(), arr.wstrings_be[i].begin(), arr.wstrings_be[i].end());
        buf_.push_back(0);
        buf_.push_back(0);
      }
      PadTo4();
    } else if (arr.elem_type == kTypeFloatsX2) {
      for (size_t i = 0; i < len; ++i) {
        Fill(ptrs[i]);
        buf_.insert(buf_.end(), {0x00, 0x01, 0x00, 0x00});
        WrBe32(buf_, arr.f2s[i].first);
        WrBe32(buf_, arr.f2s[i].second);
      }
    } else if (arr.elem_type == kTypeFloatsX3) {
      for (size_t i = 0; i < len; ++i) {
        Fill(ptrs[i]);
        buf_.insert(buf_.end(), {0x00, 0x01, 0x00, 0x00});
        WrBe32(buf_, arr.f3s[i][0]);
        WrBe32(buf_, arr.f3s[i][1]);
        WrBe32(buf_, arr.f3s[i][2]);
      }
    }
  }

  size_t WriteArray(const QbArray& arr) {
    const size_t p1 = Reserve();
    const size_t p2 = Reserve();
    Fill(p1);
    WriteSubArray(arr);
    return p2;
  }

  void WriteStruct(const std::vector<QbItem>& items) {
    buf_.insert(buf_.end(), {0x00, 0x00, 0x01, 0x00});
    size_t prev = Reserve();
    for (const auto& it : items) {
      Fill(prev);
      PutItemTypeWord(it.type);
      WrBe32(buf_, it.key);
      if (it.type == kTypeQbKey || it.type == kTypeQbKeyStringQs ||
          it.type == kTypeQbKeyString || it.type == kTypeStringPointer ||
          it.type == kTypeInteger || it.type == kTypeFloat) {
        WrBe32(buf_, it.u32_val);
        prev = Reserve();
      } else if (it.type == kTypeString) {
        const size_t start = Reserve();
        prev = Reserve();
        Fill(start);
        buf_.insert(buf_.end(), it.str_val.begin(), it.str_val.end());
        buf_.push_back(0);
        PadTo4();
      } else if (it.type == kTypeStringW) {
        const size_t start = Reserve();
        prev = Reserve();
        Fill(start);
        buf_.insert(buf_.end(), it.wstr_be_val.begin(), it.wstr_be_val.end());
        buf_.push_back(0);
        buf_.push_back(0);
        PadTo4();
      } else if (it.type == kTypeFloatsX2) {
        const size_t start = Reserve();
        prev = Reserve();
        Fill(start);
        buf_.insert(buf_.end(), {0x00, 0x01, 0x00, 0x00});
        WrBe32(buf_, it.floats_raw[0]);
        WrBe32(buf_, it.floats_raw[1]);
      } else if (it.type == kTypeFloatsX3) {
        const size_t start = Reserve();
        prev = Reserve();
        Fill(start);
        buf_.insert(buf_.end(), {0x00, 0x01, 0x00, 0x00});
        WrBe32(buf_, it.floats_raw[0]);
        WrBe32(buf_, it.floats_raw[1]);
        WrBe32(buf_, it.floats_raw[2]);
      } else if (it.type == kTypeArray) {
        prev = WriteArray(it.array_val);
      } else if (it.type == kTypeStruct) {
        const size_t p1 = Reserve();
        prev = Reserve();
        Fill(p1);
        WriteStruct(it.struct_val);
      }
    }
    PatchBe32(buf_, prev, 0);
  }

  std::vector<uint8_t> buf_;
  size_t size_ptr_ = 0;
};

std::vector<uint8_t> Utf8ToUtf16Be(const std::string& s) {
  std::vector<uint8_t> out;
  out.reserve(s.size() * 2);
  for (size_t i = 0; i < s.size();) {
    uint32_t cp = 0;
    const unsigned char c = static_cast<unsigned char>(s[i]);
    if (c < 0x80) {
      cp = c;
      ++i;
    } else if ((c & 0xE0) == 0xC0 && i + 1 < s.size()) {
      cp = ((c & 0x1Fu) << 6) | (static_cast<unsigned char>(s[i + 1]) & 0x3Fu);
      i += 2;
    } else if ((c & 0xF0) == 0xE0 && i + 2 < s.size()) {
      cp = ((c & 0x0Fu) << 12) |
           ((static_cast<unsigned char>(s[i + 1]) & 0x3Fu) << 6) |
           (static_cast<unsigned char>(s[i + 2]) & 0x3Fu);
      i += 3;
    } else {
      cp = '?';
      ++i;
    }
    out.push_back(static_cast<uint8_t>((cp >> 8) & 0xFF));
    out.push_back(static_cast<uint8_t>(cp & 0xFF));
  }
  return out;
}

std::string ExtractSortTitle(const std::vector<QbItem>& props) {
  const uint32_t kTitle = QbKeyCrc("title");
  const uint32_t kName = QbKeyCrc("name");
  std::string fallback;
  for (const auto& it : props) {
    if (it.key == kTitle && it.type == kTypeStringW) {
      std::string ascii;
      for (size_t i = 0; i + 1 < it.wstr_be_val.size(); i += 2) {
        const uint16_t ch = static_cast<uint16_t>((it.wstr_be_val[i] << 8) | it.wstr_be_val[i + 1]);
        ascii.push_back(ch < 128 ? static_cast<char>(std::tolower(ch)) : static_cast<char>(ch & 0xFF));
      }
      return ascii;
    }
    if (it.key == kTitle && it.type == kTypeString) {
      return ToLowerAscii(it.str_val);
    }
    if (it.key == kName && it.type == kTypeString) {
      fallback = ToLowerAscii(it.str_val);
    }
  }
  return fallback;
}

bool IsDlBasePakName(const std::string& lower_name) {
  // Matches dl<digits>.pak.xen
  if (lower_name.size() < 11) return false;
  if (lower_name.rfind("dl", 0) != 0) return false;
  const std::string suffix = ".pak.xen";
  if (lower_name.size() <= 2 + suffix.size()) return false;
  if (lower_name.compare(lower_name.size() - suffix.size(), suffix.size(), suffix) != 0) {
    return false;
  }
  for (size_t i = 2; i < lower_name.size() - suffix.size(); ++i) {
    if (!std::isdigit(static_cast<unsigned char>(lower_name[i]))) return false;
  }
  return true;
}

bool IsDlTextPakName(const std::string& lower_name) {
  // Matches dl<digits>_text.pak.xen
  const std::string suffix = "_text.pak.xen";
  if (lower_name.size() <= 2 + suffix.size()) return false;
  if (lower_name.rfind("dl", 0) != 0) return false;
  if (lower_name.compare(lower_name.size() - suffix.size(), suffix.size(), suffix) != 0) {
    return false;
  }
  for (size_t i = 2; i < lower_name.size() - suffix.size(); ++i) {
    if (!std::isdigit(static_cast<unsigned char>(lower_name[i]))) return false;
  }
  return true;
}

std::vector<uint8_t> BuildMergedTextPak(
    const std::string& dl_name, const std::string& tier_title_utf8,
    const std::vector<std::pair<uint32_t, std::vector<QbItem>>>& songs) {
  const uint32_t unk1 = QbKeyCrc("1o99lm\\" + dl_name + ".qb");
  const uint32_t unk2 = QbKeyCrc("7buqvk" + dl_name);

  QbArray song_ids;
  song_ids.elem_type = kTypeQbKey;
  song_ids.u32s.reserve(songs.size());
  for (const auto& [key, _] : songs) {
    song_ids.u32s.push_back(key);
  }

  std::vector<QbItem> tier1;
  {
    QbItem t;
    t.type = kTypeStringW;
    t.key = QbKeyCrc("title");
    t.wstr_be_val = Utf8ToUtf16Be(tier_title_utf8);
    tier1.push_back(std::move(t));

    QbItem arr;
    arr.type = kTypeArray;
    arr.key = QbKeyCrc("songs");
    arr.array_val = song_ids;
    tier1.push_back(std::move(arr));

    QbItem unlock;
    unlock.type = kTypeQbKey;
    unlock.key = 0;
    unlock.u32_val = QbKeyCrc("unlockall");
    tier1.push_back(std::move(unlock));

    QbItem lvl;
    lvl.type = kTypeQbKey;
    lvl.key = QbKeyCrc("level");
    lvl.u32_val = QbKeyCrc("load_z_artdeco");
    tier1.push_back(std::move(lvl));
  }

  std::vector<QbItem> download_songs;
  {
    QbItem prefix;
    prefix.type = kTypeString;
    prefix.key = QbKeyCrc("prefix");
    prefix.str_val = "download";
    download_songs.push_back(std::move(prefix));

    QbItem num_tiers;
    num_tiers.type = kTypeInteger;
    num_tiers.key = QbKeyCrc("num_tiers");
    num_tiers.u32_val = 1;
    download_songs.push_back(std::move(num_tiers));

    QbItem t1;
    t1.type = kTypeStruct;
    t1.key = QbKeyCrc("tier1");
    t1.struct_val = std::move(tier1);
    download_songs.push_back(std::move(t1));
  }

  std::vector<QbItem> props_items;
  props_items.reserve(songs.size());
  for (const auto& [key, items] : songs) {
    QbItem s;
    s.type = kTypeStruct;
    s.key = key;
    s.struct_val = items;
    props_items.push_back(std::move(s));
  }

  QbWriter w;
  w.Begin();
  w.WriteSectionStruct(QbKeyCrc("GH3_Download_Songs"), unk1, download_songs);
  w.WriteSectionArray(QbKeyCrc("download_songlist"), unk1, song_ids);
  w.WriteSectionStruct(QbKeyCrc("download_songlist_props"), unk1, props_items);
  std::vector<uint8_t> qb_bytes = w.Finish();

  std::vector<PakWriteNode> nodes;
  nodes.push_back(PakWriteNode{QbKeyCrc(".qb"), unk1, unk2, std::move(qb_bytes)});
  nodes.push_back(PakWriteNode{QbKeyCrc(".last"), QbKeyCrc("chunk.last"), QbKeyCrc("chunk"),
                               std::vector<uint8_t>(4, 0xAB)});
  return BuildPak(nodes);
}

std::vector<uint8_t> BuildMergedScriptPak(const std::string& dl_name,
                                          const std::vector<uint8_t>& script_qb) {
  const uint32_t unk1 = QbKeyCrc("1ni76fm\\" + dl_name + ".qb");
  const uint32_t unk2 = QbKeyCrc(dl_name);
  std::vector<PakWriteNode> nodes;
  nodes.push_back(PakWriteNode{QbKeyCrc(".qb"), unk1, unk2, script_qb});
  nodes.push_back(PakWriteNode{QbKeyCrc(".last"), QbKeyCrc("chunk.last"), QbKeyCrc("chunk"),
                               std::vector<uint8_t>(4, 0xAB)});
  return BuildPak(nodes);
}

}  // namespace

uint32_t QbKeyCrc(const std::string& s) {
  static const auto table = []() {
    std::array<uint32_t, 256> t{};
    for (uint32_t i = 0; i < 256; ++i) {
      uint32_t c = i;
      for (int k = 0; k < 8; ++k) {
        c = (c & 1u) ? (0xEDB88320u ^ (c >> 1)) : (c >> 1);
      }
      t[i] = c;
    }
    return t;
  }();

  uint32_t crc = 0xFFFFFFFFu;
  for (unsigned char ch : s) {
    const unsigned char lo = static_cast<unsigned char>(std::tolower(ch));
    crc = table[(crc ^ lo) & 0xFFu] ^ (crc >> 8);
  }
  return crc;
}

SyncResult SyncCatalog(const std::filesystem::path& user_data_root) {
  SyncResult res;
  if (user_data_root.empty()) return res;

  std::error_code ec;
  const std::filesystem::path dlc_root =
      user_data_root / "0000000000000000" / "415607F7" / "00000002";
  if (!std::filesystem::exists(dlc_root, ec) || !std::filesystem::is_directory(dlc_root, ec)) {
    return res;
  }

  const std::filesystem::path cache_dir = dlc_root / kCatalogCacheDirName;

  struct DiscoveredPkg {
    std::string dir_name;
    std::filesystem::path text_pak;
    std::filesystem::path base_pak;
  };
  std::vector<DiscoveredPkg> pkgs;

  std::vector<std::filesystem::path> subdirs;
  for (const auto& entry : std::filesystem::directory_iterator(dlc_root, ec)) {
    if (ec) break;
    std::error_code entry_ec;
    if (!entry.is_directory(entry_ec) || entry_ec) continue;
    const std::string name = entry.path().filename().string();
    if (name == kCatalogCacheDirName) continue;
    subdirs.push_back(entry.path());
  }
  std::sort(subdirs.begin(), subdirs.end());

  for (const auto& dir : subdirs) {
    DiscoveredPkg pkg;
    pkg.dir_name = dir.filename().string();
    std::vector<std::filesystem::path> files;
    std::error_code dir_ec;
    for (const auto& f : std::filesystem::directory_iterator(dir, dir_ec)) {
      if (dir_ec) break;
      std::error_code f_ec;
      if (!f.is_regular_file(f_ec) || f_ec) continue;
      files.push_back(f.path());
    }
    std::sort(files.begin(), files.end());
    for (const auto& fp : files) {
      const std::string lo = ToLowerAscii(fp.filename().string());
      if (IsDlTextPakName(lo)) {
        pkg.text_pak = fp;
      } else if (IsDlBasePakName(lo)) {
        pkg.base_pak = fp;
      }
    }
    if (!pkg.text_pak.empty()) {
      pkgs.push_back(std::move(pkg));
    }
  }

  res.packages_scanned = pkgs.size();

  // With 0 or 1 package, GH3 natively loads the package directly — remove any stale merged cache.
  if (pkgs.size() < 2) {
    if (std::filesystem::exists(cache_dir, ec)) {
      std::filesystem::remove_all(cache_dir, ec);
      res.cache_removed = !ec;
    }
    return res;
  }

  // Build deterministic manifest signature so unchanged libraries skip rebuild in < 1 ms.
  std::ostringstream sig;
  sig << "gh3ns_dlc_cache_v1\n";
  for (const auto& pkg : pkgs) {
    auto add_file_sig = [&](const std::filesystem::path& p) {
      if (p.empty()) return;
      std::error_code sz_ec, mt_ec;
      const auto fsz = std::filesystem::file_size(p, sz_ec);
      const auto lwt = std::filesystem::last_write_time(p, mt_ec);
      const int64_t mtime =
          mt_ec ? 0
                : static_cast<int64_t>(
                      std::chrono::duration_cast<std::chrono::nanoseconds>(lwt.time_since_epoch())
                          .count());
      sig << pkg.dir_name << "/" << p.filename().string() << "|"
          << (sz_ec ? uintmax_t{0} : fsz) << "|" << mtime << "\n";
    };
    add_file_sig(pkg.text_pak);
    add_file_sig(pkg.base_pak);
  }
  const std::string sig_str = sig.str();

  const std::string dl_name = kMergedDlName;
  const std::array<std::pair<const char*, const char*>, 5> lang_variants = {{
      {"_text.pak.xen", "Downloaded songs"},
      {"_text_f.pak.xen", "Chansons t\xC3\xA9l\xC3\xA9""charg\xC3\xA9""es"},
      {"_text_g.pak.xen", "Heruntergel. Songs"},
      {"_text_i.pak.xen", "Canzoni scaricate"},
      {"_text_s.pak.xen", "Temas descargados"},
  }};

  const std::filesystem::path sig_path = cache_dir / ".manifest_sig";
  if (const auto prev = ReadWholeText(sig_path); prev && *prev == sig_str) {
    auto non_empty_file = [](const std::filesystem::path& p) {
      std::error_code f_ec;
      return std::filesystem::is_regular_file(p, f_ec) && !f_ec &&
             std::filesystem::file_size(p, f_ec) >= 0x1000 && !f_ec;
    };
    bool all_present = non_empty_file(cache_dir / (dl_name + ".pak.xen"));
    for (const auto& [sfx, _] : lang_variants) {
      all_present = all_present && non_empty_file(cache_dir / (dl_name + sfx));
    }
    if (all_present) {
      // Count songs from cached English text pak for reporting.
      std::vector<uint8_t> cached_pak;
      if (ReadWholeFile(cache_dir / (dl_name + "_text.pak.xen"), cached_pak)) {
        if (auto qb = ExtractFirstQbFromPak(cached_pak)) {
          std::vector<std::pair<uint32_t, std::vector<QbItem>>> cached_songs;
          QbReader reader(qb->data.data(), qb->data.size());
          if (reader.ParseDownloadSonglistProps(cached_songs) && !cached_songs.empty()) {
            res.songs_merged = cached_songs.size();
            return res;
          }
        }
      }
    }
  }

  // Merge all song entries across all packages (deduplicated by song checksum).
  std::map<uint32_t, std::vector<QbItem>> merged_by_key;
  std::vector<uint8_t> best_script_qb(kEmptyQb.begin(), kEmptyQb.end());

  for (const auto& pkg : pkgs) {
    std::vector<uint8_t> text_bytes;
    if (ReadWholeFile(pkg.text_pak, text_bytes)) {
      if (auto qb = ExtractFirstQbFromPak(text_bytes)) {
        std::vector<std::pair<uint32_t, std::vector<QbItem>>> pkg_songs;
        QbReader reader(qb->data.data(), qb->data.size());
        if (reader.ParseDownloadSonglistProps(pkg_songs)) {
          for (auto& [k, items] : pkg_songs) {
            merged_by_key[k] = std::move(items);
          }
        }
      }
    }
    if (!pkg.base_pak.empty()) {
      std::vector<uint8_t> base_bytes;
      if (ReadWholeFile(pkg.base_pak, base_bytes)) {
        if (auto qb = ExtractFirstQbFromPak(base_bytes)) {
          const bool valid_qb =
              qb->data.size() >= 28 && RdBe32(qb->data.data() + 4) == qb->data.size();
          if (valid_qb && qb->data.size() > best_script_qb.size()) {
            best_script_qb = std::move(qb->data);
          }
        }
      }
    }
  }

  if (merged_by_key.empty()) {
    if (std::filesystem::exists(cache_dir, ec)) {
      std::filesystem::remove_all(cache_dir, ec);
      res.cache_removed = !ec;
    }
    return res;
  }

  std::vector<std::pair<uint32_t, std::vector<QbItem>>> ordered_songs;
  ordered_songs.reserve(merged_by_key.size());
  for (auto& kv : merged_by_key) {
    ordered_songs.emplace_back(kv.first, std::move(kv.second));
  }
  std::sort(ordered_songs.begin(), ordered_songs.end(),
            [](const auto& a, const auto& b) {
              const std::string ta = ExtractSortTitle(a.second);
              const std::string tb = ExtractSortTitle(b.second);
              if (ta != tb) return ta < tb;
              return a.first < b.first;
            });

  std::filesystem::create_directories(cache_dir, ec);
  if (ec) {
    res.error = "failed to create catalog cache dir: " + ec.message();
    return res;
  }

  // Invalidate previous signature first so an interrupted write always triggers a clean rebuild.
  {
    std::error_code rm_ec;
    std::filesystem::remove(sig_path, rm_ec);
  }

  const auto script_pak = BuildMergedScriptPak(dl_name, best_script_qb);
  if (!WriteWholeFileAtomic(cache_dir / (dl_name + ".pak.xen"), script_pak)) {
    res.error = "failed to write merged script pak";
    return res;
  }

  for (const auto& [sfx, tier_title] : lang_variants) {
    const auto text_pak = BuildMergedTextPak(dl_name, tier_title, ordered_songs);
    if (!WriteWholeFileAtomic(cache_dir / (dl_name + sfx), text_pak)) {
      res.error = std::string("failed to write merged text pak ") + sfx;
      return res;
    }
  }

  if (!WriteWholeTextAtomic(sig_path, sig_str)) {
    res.error = "failed to write catalog manifest signature";
    return res;
  }
  res.songs_merged = ordered_songs.size();
  res.cache_rebuilt = true;
  return res;
}

}  // namespace gh3::custom_songs
