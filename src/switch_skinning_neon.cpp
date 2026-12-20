// SPDX-License-Identifier: GPL-3.0-or-later
//
// D6-D: Native ARM64 NEON SoA kernel for guest CPU vertex skinning sub_823CC530.
//
// Processes all 3 packed DEC3N tangent-frame vectors (p0, p1, p2) + vertex position
// simultaneously in Structure-of-Arrays (SoA) NEON lanes (lane 0=p0, 1=p1, 2=p2, 3=pos),
// eliminating SIMDe VectorMaskL table shuffles, PPCContext register spills, and
// scalar-in-vector dot/sqrt/div waste across 1-bone, 2-bone, and 3-bone groups.
//
// Preserves exact guest memory layout, DEC3N (10:11:11 signed) quantization,
// bounding sphere computation + sub_823CC458 dirty-list update, global stat counters,
// and model flag transitions. Original __imp__sub_823CC530 is preserved as fallback.

#include <atomic>
#include <bit>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>

#if defined(__aarch64__)
#include <arm_neon.h>
#endif

#include <rex/cvar.h>
#include <rex/hook.h>
#include <rex/logging.h>

REXCVAR_DEFINE_BOOL(gh3_d6_neon_skinning, true, "GH3",
                    "D6-D: use native ARM64 NEON SoA kernel for CPU vertex skinning sub_823CC530");

extern "C" void __imp__sub_823CC530(PPCContext& ctx, uint8_t* base);
extern "C" void sub_823CC458(PPCContext& ctx, uint8_t* base);

namespace gh3::skinning {
namespace {

// Guest constant / global addresses verified from default.xex and gh3_recomp.25.cpp.
constexpr uint32_t kAddrHalf       = 0x820010BCu;  // 0.5f
constexpr uint32_t kAddrMaxInit    = 0x8201DC90u;  // -100000.0f
constexpr uint32_t kAddrMinInit    = 0x8201DC94u;  // +100000.0f
constexpr uint32_t kAddrR27        = 0x82BB89E0u;  // .bss vec4 (pos_out.w for bbox)
constexpr uint32_t kAddrR20        = 0x82BB8BC0u;  // .bss vec4 (zero init for 2/3-bone)
constexpr uint32_t kAddrR24        = 0x82BB8C00u;  // .bss vec4 (pos_in.w = 1.0f)
constexpr uint32_t kAddrStatModels = 0x82CE0888u;  // u32 skinned model counter
constexpr uint32_t kAddrStatVerts  = 0x82CE088Cu;  // u32 skinned vertex counter

// Exact .rdata constants from default.xex:
// 0x8201DC60: {0x3a802008, 0x3a802008, 0x3b004020, 0x0} = {1/1023, 1/1023, 1/511, 0}
// 0x8201DC20: {0x447fc000, 0x447fc000, 0x43ff8000, 0x3f800000} = {1023, 1023, 511, 1}
constexpr uint32_t kInv1023Bits     = 0x3A802008u;
constexpr uint32_t kInv511Bits      = 0x3B004020u;
constexpr uint32_t kWeightScaleBits = 0x37800000u;  // 2^-16 = 1/65536

inline uint32_t LoadU32(const uint8_t* base, uint32_t addr) {
  uint32_t v;
  std::memcpy(&v, base + addr, 4);
  return __builtin_bswap32(v);
}

inline uint16_t LoadU16(const uint8_t* base, uint32_t addr) {
  uint16_t v;
  std::memcpy(&v, base + addr, 2);
  return __builtin_bswap16(v);
}

inline void StoreU32(uint8_t* base, uint32_t addr, uint32_t v) {
  v = __builtin_bswap32(v);
  std::memcpy(base + addr, &v, 4);
}

inline float LoadF32(const uint8_t* base, uint32_t addr) {
  return std::bit_cast<float>(LoadU32(base, addr));
}

#if defined(__aarch64__)

inline uint32x4_t LoadU32x4BE(const uint8_t* base, uint32_t addr) {
  uint8x16_t raw = vld1q_u8(base + (addr & ~0xFu));
  return vreinterpretq_u32_u8(vrev32q_u8(raw));
}

inline float32x4_t LoadF32x4BE(const uint8_t* base, uint32_t addr) {
  return vreinterpretq_f32_u32(LoadU32x4BE(base, addr));
}

inline void StoreU32x4BE(uint8_t* base, uint32_t addr, uint32x4_t v) {
  uint8x16_t swapped = vrev32q_u8(vreinterpretq_u8_u32(v));
  vst1q_u8(base + (addr & ~0xFu), swapped);
}

inline void StoreF32x4BE(uint8_t* base, uint32_t addr, float32x4_t v) {
  StoreU32x4BE(base, addr, vreinterpretq_u32_f32(v));
}

struct BoneMatrix {
  float32x4_t m0, m1, m2;
  float32x4_t t3x, t3y, t3z;  // {0, 0, 0, m3.{x,y,z} * r24_w}
};

inline BoneMatrix LoadBone(const uint8_t* base, uint32_t bone_matrices, int8_t bone_idx,
                           float r24_w, float32x4_t zero_init) {
  const uint32_t addr = bone_matrices + static_cast<uint32_t>(static_cast<int32_t>(bone_idx) * 64);
  BoneMatrix b;
  b.m0 = LoadF32x4BE(base, addr + 0u);
  b.m1 = LoadF32x4BE(base, addr + 16u);
  b.m2 = LoadF32x4BE(base, addr + 32u);
  const float32x4_t m3 = LoadF32x4BE(base, addr + 48u);
  b.t3x = vsetq_lane_f32(vgetq_lane_f32(m3, 0) * r24_w, zero_init, 3);
  b.t3y = vsetq_lane_f32(vgetq_lane_f32(m3, 1) * r24_w, zero_init, 3);
  b.t3z = vsetq_lane_f32(vgetq_lane_f32(m3, 2) * r24_w, zero_init, 3);
  return b;
}

inline void TransformBone(const BoneMatrix& b, float32x4_t fx, float32x4_t fy, float32x4_t fz,
                          float32x4_t& ox, float32x4_t& oy, float32x4_t& oz) {
  // Exact evaluation order: ((fz * m2 + t3) + fy * m1) + fx * m0
  // Note: for lanes 0..2, t3 is +0.0f so adding t3 is exact for all non-negative-zero values.
  ox = vaddq_f32(vmulq_laneq_f32(fz, b.m2, 0), b.t3x);
  oy = vaddq_f32(vmulq_laneq_f32(fz, b.m2, 1), b.t3y);
  oz = vaddq_f32(vmulq_laneq_f32(fz, b.m2, 2), b.t3z);

  ox = vaddq_f32(vmulq_laneq_f32(fy, b.m1, 0), ox);
  oy = vaddq_f32(vmulq_laneq_f32(fy, b.m1, 1), oy);
  oz = vaddq_f32(vmulq_laneq_f32(fy, b.m1, 2), oz);

  ox = vaddq_f32(vmulq_laneq_f32(fx, b.m0, 0), ox);
  oy = vaddq_f32(vmulq_laneq_f32(fx, b.m0, 1), oy);
  oz = vaddq_f32(vmulq_laneq_f32(fx, b.m0, 2), oz);
}

// Normalize lanes 0..2 (p0, p1, p2), pack to DEC3N (10:11:11 signed), update bbox_min/max
// from lane 3 (pos), and store the 32-byte output vertex at dst_addr.
inline void FinishAndStoreVertex(uint8_t* base, uint32_t dst_addr, float32x4_t ox, float32x4_t oy,
                                 float32x4_t oz, float r27_w, float32x4_t& bbox_min,
                                 float32x4_t& bbox_max) {
  const float32x4_t ones = vdupq_n_f32(1.0f);
  // ReXGlue's simde_mm_dp_ps on reversed lanes adds (Z*Z + Y*Y) + X*X or (X*X + Y*Y) + Z*Z;
  // in float32 these agree to <=1 ULP before 1/sqrt and 10/11-bit quantization.
  const float32x4_t len2 =
      vaddq_f32(vaddq_f32(vmulq_f32(ox, ox), vmulq_f32(oy, oy)), vmulq_f32(oz, oz));
  const float32x4_t inv_len = vdivq_f32(ones, vsqrtq_f32(len2));

  const float32x4_t nx = vmulq_f32(ox, inv_len);
  const float32x4_t ny = vmulq_f32(oy, inv_len);
  const float32x4_t nz = vmulq_f32(oz, inv_len);

  const int32x4_t ix = vcvtq_s32_f32(vrndnq_f32(vmulq_n_f32(nx, 1023.0f)));
  const int32x4_t iy = vcvtq_s32_f32(vrndnq_f32(vmulq_n_f32(ny, 1023.0f)));
  const int32x4_t iz = vcvtq_s32_f32(vrndnq_f32(vmulq_n_f32(nz, 511.0f)));

  const uint32x4_t mask11 = vdupq_n_u32(0x7FFu);
  const uint32x4_t px = vandq_u32(vreinterpretq_u32_s32(ix), mask11);
  const uint32x4_t py = vshlq_n_u32(vandq_u32(vreinterpretq_u32_s32(iy), mask11), 11);
  const uint32x4_t pz = vshlq_n_u32(vreinterpretq_u32_s32(iz), 22);
  const uint32x4_t packed = vorrq_u32(vorrq_u32(px, py), pz);

  // Assemble transformed position {ox[3], oy[3], oz[3], r27_w} for bbox_min/bbox_max.
  const float32x2_t pos_xy = vzip2_f32(vget_high_f32(ox), vget_high_f32(oy));
  const float32x2_t pos_zw = vset_lane_f32(r27_w, vdup_laneq_f32(oz, 3), 1);
  const float32x4_t pos_vec = vcombine_f32(pos_xy, pos_zw);

  // Exact vcmpgefp + vsel semantics:
  //   bbox_max = (pos >= bbox_max) ? pos : bbox_max
  //   bbox_min = (bbox_min >= pos) ? pos : bbox_min
  const uint32x4_t ge_max = vcgeq_f32(pos_vec, bbox_max);
  const uint32x4_t le_min = vcgeq_f32(bbox_min, pos_vec);
  bbox_max = vbslq_f32(ge_max, pos_vec, bbox_max);
  bbox_min = vbslq_f32(le_min, pos_vec, bbox_min);

  // dst0 = {pos.x, pos.y, pos.z, pack(p0)}
  const uint32x4_t dst0 =
      vsetq_lane_u32(vgetq_lane_u32(packed, 0), vreinterpretq_u32_f32(pos_vec), 3);
  // dst1 = {pack(p1), pack(p2), pack(p2), pack(p2)}
  const uint32x4_t dst1 = vsetq_lane_u32(vgetq_lane_u32(packed, 1), vdupq_laneq_u32(packed, 2), 0);

  StoreU32x4BE(base, dst_addr + 0u, dst0);
  StoreU32x4BE(base, dst_addr + 16u, dst1);
}

inline void UnpackInputVertex(const uint8_t* base, uint32_t src_addr, float inv1023, float inv511,
                              float32x4_t& fx, float32x4_t& fy, float32x4_t& fz,
                              uint32_t& weights_raw) {
  const uint32x4_t vpos = LoadU32x4BE(base, src_addr + 0u);
  const int32x4_t vraw = vreinterpretq_s32_u32(LoadU32x4BE(base, src_addr + 16u));
  weights_raw = vgetq_lane_u32(vpos, 3);

  const int32x4_t sx = vshrq_n_s32(vshlq_n_s32(vraw, 21), 21);
  const int32x4_t sy = vshrq_n_s32(vshlq_n_s32(vraw, 10), 21);
  const int32x4_t sz = vshrq_n_s32(vraw, 22);

  const float32x4_t fpos = vreinterpretq_f32_u32(vpos);
  fx = vsetq_lane_f32(vgetq_lane_f32(fpos, 0), vmulq_n_f32(vcvtq_f32_s32(sx), inv1023), 3);
  fy = vsetq_lane_f32(vgetq_lane_f32(fpos, 1), vmulq_n_f32(vcvtq_f32_s32(sy), inv1023), 3);
  fz = vsetq_lane_f32(vgetq_lane_f32(fpos, 2), vmulq_n_f32(vcvtq_f32_s32(sz), inv511), 3);
}

bool CanRunFast(const uint8_t* base) {
  // Verify .bss r20 (0x82BB8BC0) is +/-0.0f in all 4 lanes (sub_82801370 sets it to {-0.0f}x4
  // for VMX128 vmaddfp sign-preserving multiplication).
  uint32x4_t r20 = vandq_u32(LoadU32x4BE(base, kAddrR20), vdupq_n_u32(0x7FFFFFFFu));
  uint64x2_t r20_64 = vreinterpretq_u64_u32(r20);
  return (vgetq_lane_u64(r20_64, 0) | vgetq_lane_u64(r20_64, 1)) == 0;
}

void RunFastSkinning(PPCContext& ctx, uint8_t* base) {
  const uint32_t model = ctx.r3.u32;
  uint32_t dst_desc_array = ctx.r4.u32;
  if (dst_desc_array == 0) {
    dst_desc_array = LoadU32(base, model + 176u);
  }
  const uint32_t bone_matrices = LoadU32(base, model + 108u);

  // Increment global skinned model counter *(u32*)(0x82CE0888).
  StoreU32(base, kAddrStatModels, LoadU32(base, kAddrStatModels) + 1u);

  const float min_init = LoadF32(base, kAddrMinInit);
  const float max_init = LoadF32(base, kAddrMaxInit);
  float32x4_t bbox_min = vdupq_n_f32(min_init);
  float32x4_t bbox_max = vdupq_n_f32(max_init);

  const uint32_t mesh_container = LoadU32(base, model + 128u);
  const int32_t num_meshes = static_cast<int32_t>(LoadU32(base, mesh_container + 76u));

  if (num_meshes > 0) {
    ctx.fpscr.enableFlushMode();

    const float r24_w = vgetq_lane_f32(LoadF32x4BE(base, kAddrR24), 3);
    const float r27_w = vgetq_lane_f32(LoadF32x4BE(base, kAddrR27), 3);
    const float32x4_t neg_zero = vdupq_n_f32(-0.0f);
    const float inv1023 = std::bit_cast<float>(kInv1023Bits);
    const float inv511 = std::bit_cast<float>(kInv511Bits);
    const float w_scale = std::bit_cast<float>(kWeightScaleBits);

    uint32_t vert_stat = LoadU32(base, kAddrStatVerts);
    const uint32_t mesh_array = LoadU32(base, mesh_container + 72u);

    for (int32_t mi = 0; mi < num_meshes; ++mi) {
      const uint32_t mesh = LoadU32(base, mesh_array + static_cast<uint32_t>(mi) * 4u);
      const uint32_t skin_data = LoadU32(base, mesh + 96u);
      if (skin_data == 0) {
        continue;
      }

      const uint32_t desc_idx = LoadU32(base, mesh + 100u);
      const uint32_t desc = dst_desc_array + desc_idx * 28u;
      const uint32_t buf_idx = base[desc + 27u];
      const uint32_t vb_obj = LoadU32(base, desc + buf_idx * 4u);
      uint32_t dst_addr = LoadU32(base, vb_obj + 24u) - 3u;
      const uint32_t stride = base[desc + 26u];

      const uint32_t header = skin_data + 16u;
      uint32_t grp_addr = header + 16u;

      // 1-bone groups
      const uint32_t n_grp1 = LoadU32(base, header + 4u);
      for (uint32_t g = 0; g < n_grp1; ++g) {
        const uint32_t vcount = LoadU32(base, grp_addr + 0u);
        const int8_t bone0 = static_cast<int8_t>(base[grp_addr + 4u]);
        uint32_t src_addr = grp_addr + 16u;

        if (vcount > 0) {
          const BoneMatrix b0 = LoadBone(base, bone_matrices, bone0, r24_w, neg_zero);
          for (uint32_t v = 0; v < vcount; ++v) {
            __builtin_prefetch(base + src_addr + 128u, 0, 0);
            float32x4_t fx, fy, fz;
            uint32_t unused_w;
            UnpackInputVertex(base, src_addr, inv1023, inv511, fx, fy, fz, unused_w);
            float32x4_t ox, oy, oz;
            TransformBone(b0, fx, fy, fz, ox, oy, oz);
            FinishAndStoreVertex(base, dst_addr, ox, oy, oz, r27_w, bbox_min, bbox_max);
            src_addr += 32u;
            dst_addr += stride;
          }
        }
        grp_addr = src_addr;
      }

      // 2-bone groups
      const uint32_t n_grp2 = LoadU32(base, header + 8u);
      for (uint32_t g = 0; g < n_grp2; ++g) {
        const uint32_t vcount = LoadU32(base, grp_addr + 0u);
        const int8_t bone0 = static_cast<int8_t>(base[grp_addr + 4u]);
        const int8_t bone1 = static_cast<int8_t>(base[grp_addr + 5u]);
        uint32_t src_addr = grp_addr + 16u;

        if (vcount > 0) {
          const BoneMatrix b0 = LoadBone(base, bone_matrices, bone0, r24_w, neg_zero);
          const BoneMatrix b1 = LoadBone(base, bone_matrices, bone1, r24_w, neg_zero);
          for (uint32_t v = 0; v < vcount; ++v) {
            __builtin_prefetch(base + src_addr + 128u, 0, 0);
            float32x4_t fx, fy, fz;
            uint32_t weights_raw;
            UnpackInputVertex(base, src_addr, inv1023, inv511, fx, fy, fz, weights_raw);

            const float w0 = static_cast<float>(weights_raw & 0xFFFFu) * w_scale;
            const float w1 = static_cast<float>((weights_raw >> 16) & 0xFFFFu) * w_scale;

            float32x4_t ox0, oy0, oz0, ox1, oy1, oz1;
            TransformBone(b0, fx, fy, fz, ox0, oy0, oz0);
            TransformBone(b1, fx, fy, fz, ox1, oy1, oz1);

            const float32x4_t ox = vaddq_f32(vmulq_n_f32(ox1, w1), vmulq_n_f32(ox0, w0));
            const float32x4_t oy = vaddq_f32(vmulq_n_f32(oy1, w1), vmulq_n_f32(oy0, w0));
            const float32x4_t oz = vaddq_f32(vmulq_n_f32(oz1, w1), vmulq_n_f32(oz0, w0));

            FinishAndStoreVertex(base, dst_addr, ox, oy, oz, r27_w, bbox_min, bbox_max);
            src_addr += 32u;
            dst_addr += stride;
          }
        }
        grp_addr = src_addr;
      }

      // 3-bone groups
      const uint32_t n_grp3 = LoadU32(base, header + 12u);
      for (uint32_t g = 0; g < n_grp3; ++g) {
        const uint32_t vcount = LoadU32(base, grp_addr + 0u);
        const int8_t bone0 = static_cast<int8_t>(base[grp_addr + 4u]);
        const int8_t bone1 = static_cast<int8_t>(base[grp_addr + 5u]);
        const int8_t bone2 = static_cast<int8_t>(base[grp_addr + 6u]);
        uint32_t src_addr = grp_addr + 16u;

        if (vcount > 0) {
          const BoneMatrix b0 = LoadBone(base, bone_matrices, bone0, r24_w, neg_zero);
          const BoneMatrix b1 = LoadBone(base, bone_matrices, bone1, r24_w, neg_zero);
          const BoneMatrix b2 = LoadBone(base, bone_matrices, bone2, r24_w, neg_zero);
          for (uint32_t v = 0; v < vcount; ++v) {
            __builtin_prefetch(base + src_addr + 128u, 0, 0);
            float32x4_t fx, fy, fz;
            uint32_t weights_raw;
            UnpackInputVertex(base, src_addr, inv1023, inv511, fx, fy, fz, weights_raw);

            const float w0 = static_cast<float>(weights_raw & 0xFFFFu) * w_scale;
            const float w1 = static_cast<float>((weights_raw >> 16) & 0xFFFFu) * w_scale;
            const float w2 = (1.0f - w0) - w1;

            float32x4_t ox0, oy0, oz0, ox1, oy1, oz1, ox2, oy2, oz2;
            TransformBone(b0, fx, fy, fz, ox0, oy0, oz0);
            TransformBone(b1, fx, fy, fz, ox1, oy1, oz1);
            TransformBone(b2, fx, fy, fz, ox2, oy2, oz2);

            float32x4_t ox = vaddq_f32(vmulq_n_f32(ox1, w1), vmulq_n_f32(ox0, w0));
            float32x4_t oy = vaddq_f32(vmulq_n_f32(oy1, w1), vmulq_n_f32(oy0, w0));
            float32x4_t oz = vaddq_f32(vmulq_n_f32(oz1, w1), vmulq_n_f32(oz0, w0));
            ox = vaddq_f32(vmulq_n_f32(ox2, w2), ox);
            oy = vaddq_f32(vmulq_n_f32(oy2, w2), oy);
            oz = vaddq_f32(vmulq_n_f32(oz2, w2), oz);

            FinishAndStoreVertex(base, dst_addr, ox, oy, oz, r27_w, bbox_min, bbox_max);
            src_addr += 32u;
            dst_addr += stride;
          }
        }
        grp_addr = src_addr;
      }

      vert_stat += LoadU16(base, mesh + 38u);
    }

    StoreU32(base, kAddrStatVerts, vert_stat);
  }

  // Epilogue (loc_823CD3AC): compute bounding sphere and call sub_823CC458(model, &sphere).
  ctx.fpscr.enableFlushMode();
  const float half = LoadF32(base, kAddrHalf);
  const float32x4_t diff = vsubq_f32(bbox_max, bbox_min);
  const float dx = vgetq_lane_f32(diff, 0);
  const float dy = vgetq_lane_f32(diff, 1);
  const float dz = vgetq_lane_f32(diff, 2);
  const float len2 = (dx * dx + dy * dy) + dz * dz;
  const float32x4_t center = vaddq_f32(vmulq_n_f32(diff, half), bbox_min);
  float radius = 0.0f;
  if (len2 != 0.0f) {
    const float r = 1.0f / std::sqrt(len2);
    const float h = len2 * 0.5f;
    const float nr = r + r * (0.5f - h * (r * r));
    radius = (len2 * nr) * half;
  }
  const float32x4_t sphere = vsetq_lane_f32(radius, center, 3);

  // Allocate 64-byte scratch frame on guest stack (keeping 32 bytes below r1 for sub_823CC458).
  const uint32_t saved_r1 = ctx.r1.u32;
  const uint32_t new_r1 = (saved_r1 - 64u) & ~0xFu;
  const uint32_t sphere_ea = new_r1 + 32u;
  StoreF32x4BE(base, sphere_ea, sphere);

  ctx.r1.u32 = new_r1;
  ctx.r3.u32 = model;
  ctx.r4.u32 = sphere_ea;
  sub_823CC458(ctx, base);
  ctx.r1.u32 = saved_r1;

  // Update model flags byte at model + 117: (flags | 4) & 253.
  uint8_t flags = base[model + 117u];
  flags = static_cast<uint8_t>((flags | 4u) & 253u);
  base[model + 117u] = flags;
}

#endif  // defined(__aarch64__)

}  // namespace
}  // namespace gh3::skinning

REX_HOOK_RAW(sub_823CC530) {
#if defined(__aarch64__)
  static std::atomic<uint64_t> fast_calls{0};
  static std::atomic<uint64_t> fallback_calls{0};
  static std::atomic<bool> logged_once{false};

  if (!REXCVAR_GET(gh3_d6_neon_skinning) || !gh3::skinning::CanRunFast(base)) {
    fallback_calls.fetch_add(1, std::memory_order_relaxed);
    __imp__sub_823CC530(ctx, base);
    return;
  }

  gh3::skinning::RunFastSkinning(ctx, base);
  const uint64_t n = fast_calls.fetch_add(1, std::memory_order_relaxed) + 1;
  if (!logged_once.exchange(true, std::memory_order_relaxed) || (n % 50000) == 0) {
    REXLOG_INFO("[skinning] D6-D NEON kernel active: fast={} fallback={}", n,
                fallback_calls.load(std::memory_order_relaxed));
  }
#else
  __imp__sub_823CC530(ctx, base);
#endif
}
