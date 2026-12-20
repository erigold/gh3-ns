// SPDX-License-Identifier: GPL-3.0-or-later
//
// D4: Native ARM64/NEON bit-exact kernel for guest audio DSP reverb sub_8272C7C0
// (8-channel FDN reverb + fused dither & mono downmix sub_8272BB90).
//
// Preserves exact Xbox 360 PowerPC double-precision FMA -> single-precision rounding
// (fmadds / fnmsubs / fadds / fsubs / fmuls) using ARM64 scalar + NEON float64x2_t,
// while hoisting all constant pointers, masks, gains, cursors and filter states out
// of guest big-endian RAM into host registers for steady-state blocks.
//
// Any parameter-ramping block or non-standard channel/line configuration falls back
// directly to the original recompiled __imp__sub_8272C7C0 before mutating guest RAM.

#include <atomic>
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

REXCVAR_DEFINE_BOOL(gh3_dsp_reverb_fast, true, "GH3",
                    "D4: use native ARM64/NEON bit-exact kernel for DSP reverb sub_8272C7C0");
REXCVAR_DEFINE_BOOL(gh3_dsp_reverb_verify, false, "GH3",
                    "D4 diagnostic: verify bit-exactness & measure us/call against __imp__sub_8272C7C0");

extern "C" void __imp__sub_8272C7C0(PPCContext& ctx, uint8_t* base);

namespace gh3::dsp {
namespace {

inline uint32_t LoadU32(const uint8_t* base, uint32_t addr) {
  uint32_t v;
  std::memcpy(&v, base + addr, 4);
  return __builtin_bswap32(v);
}

inline void StoreU32(uint8_t* base, uint32_t addr, uint32_t v) {
  v = __builtin_bswap32(v);
  std::memcpy(base + addr, &v, 4);
}

inline float LoadF32(const uint8_t* base, uint32_t addr) {
  uint32_t u = LoadU32(base, addr);
  float f;
  std::memcpy(&f, &u, 4);
  return f;
}

inline void StoreF32(uint8_t* base, uint32_t addr, float f) {
  uint32_t u;
  std::memcpy(&u, &f, 4);
  StoreU32(base, addr, u);
}

inline float RdF(const uint32_t* p, uint32_t idx) {
  uint32_t u = __builtin_bswap32(p[idx]);
  float f;
  std::memcpy(&f, &u, 4);
  return f;
}

inline void WrF(uint32_t* p, uint32_t idx, float f) {
  uint32_t u;
  std::memcpy(&u, &f, 4);
  p[idx] = __builtin_bswap32(u);
}

inline float PpcAdd(float a, float b) { return float(double(a) + double(b)); }
inline float PpcSub(float a, float b) { return float(double(a) - double(b)); }
inline float PpcMul(float a, float b) { return float(double(a) * double(b)); }
inline float PpcFmadd(float a, float b, float c) {
  return float(std::fma(double(a), double(b), double(c)));
}
inline float PpcFnmsub(float a, float c, float b) {
  return float(-std::fma(double(a), double(c), -double(b)));
}

// Guest constant addresses read by sub_8272C7C0 / sub_8272BB90.
constexpr uint32_t kGuestConstOne = 0x820014D0u;
constexpr uint32_t kGuestConstDither = 0x8207B570u;
constexpr uint32_t kGuestConstZero = 0x82001054u;

bool CanRunFastSteadyState(const uint8_t* base, uint32_t st, int32_t num_ch, uint32_t num_samples) {
  if (num_ch <= 0 || num_ch > 8 || num_samples == 0 || num_samples > 1024) return false;
  if (int32_t(LoadU32(base, st + 512)) != 8) return false;

  // Verify zero parameter ramping across all 9 early taps, 8 late lines, and 3 global gains.
  for (uint32_t k = 0; k < 9; ++k) {
    if (LoadU32(base, st + 888 + k * 4) != LoadU32(base, st + 924 + k * 4)) return false;
  }
  for (uint32_t j = 0; j < 8; ++j) {
    if (LoadU32(base, st + 552 + j * 4) != LoadU32(base, st + 584 + j * 4)) return false;
    if (!(LoadF32(base, st + 332 + j * 4) == LoadF32(base, st + 396 + j * 4))) return false;
    if (!(LoadF32(base, st + 36 + j * 4) == LoadF32(base, st + 172 + j * 4))) return false;
  }
  if (!(LoadF32(base, st + 468) == LoadF32(base, st + 484))) return false;
  if (!(LoadF32(base, st + 464) == LoadF32(base, st + 500))) return false;
  if (!(LoadF32(base, st + 8) == LoadF32(base, st + 24))) return false;
  return true;
}

void RunFastSteadyState(uint8_t* base, uint32_t st, uint32_t in_buf, uint32_t out_buf,
                        int32_t num_ch, uint32_t num_samples, float dry_mix) {
  const float c_one = LoadF32(base, kGuestConstOne);
  const float c_dither = LoadF32(base, kGuestConstDither);
  const float c_zero = LoadF32(base, kGuestConstZero);

  // Step 1 + Step 2 fused: in-place +/-1e-15 dither on in_buf + mono downmix (sub_8272BB90).
  uint32_t* in_u32 = reinterpret_cast<uint32_t*>(base + in_buf);
  uint32_t* out_u32 = reinterpret_cast<uint32_t*>(base + out_buf);
  uint32_t* mono_u32 = reinterpret_cast<uint32_t*>(base + LoadU32(base, st + 0));

  if (num_ch == 1) {
    for (uint32_t s = 0; s < num_samples; ++s) {
      float v = RdF(in_u32, s);
      v = (s & 1u) ? PpcSub(v, c_dither) : PpcAdd(v, c_dither);
      WrF(in_u32, s, v);
      WrF(mono_u32, s, v);
    }
  } else {
    for (uint32_t s = 0; s < num_samples; ++s) {
      float acc = c_zero;
      const uint32_t row = s * uint32_t(num_ch);
      const bool odd = (s & 1u) != 0;
      for (int32_t ch = 0; ch < num_ch; ++ch) {
        float v = RdF(in_u32, row + uint32_t(ch));
        v = odd ? PpcSub(v, c_dither) : PpcAdd(v, c_dither);
        WrF(in_u32, row + uint32_t(ch), v);
        acc = PpcAdd(v, acc);
      }
      WrF(mono_u32, s, acc);
    }
  }

  // Step 3: steady-state parameter setup & hoist into host registers.
  const uint32_t early_mask = LoadU32(base, st + 976);
  uint32_t early_wr = LoadU32(base, st + 980);
  uint32_t early_rd[9];
  for (uint32_t k = 0; k < 9; ++k) {
    const uint32_t d_new = LoadU32(base, st + 888 + k * 4);
    early_rd[k] = (d_new + early_wr - 1u) & early_mask;
    base[st + 960 + k] = 0;
  }

  uint32_t late_mask[8], late_wr[8], late_rd[8], late_out[8];
  float late_gain[8], lp_a[8], lp_b[8], lp_st[8];
  uint32_t* late_ptr[8];
  const uint32_t p_late_arr = LoadU32(base, st + 516);
  for (uint32_t j = 0; j < 8; ++j) {
    late_mask[j] = LoadU32(base, st + 688 + j * 4);
    late_wr[j] = LoadU32(base, st + 720 + j * 4);
    const uint32_t d1 = LoadU32(base, st + 552 + j * 4);
    const uint32_t d2 = LoadU32(base, st + 616 + j * 4);
    late_rd[j] = (d1 + late_wr[j] - 1u) & late_mask[j];
    late_out[j] = (d2 + late_wr[j] - 1u) & late_mask[j];
    base[st + 680 + j] = 0;
    late_gain[j] = LoadF32(base, st + 332 + j * 4);
    StoreF32(base, st + 364 + j * 4, late_gain[j]);
    StoreF32(base, st + 428 + j * 4, late_gain[j]);
    lp_a[j] = LoadF32(base, st + 36 + j * 4);
    lp_b[j] = PpcSub(c_one, lp_a[j]);
    StoreF32(base, st + 76 + j * 4, lp_a[j]);
    StoreF32(base, st + 108 + j * 4, lp_b[j]);
    base[st + 68 + j] = 0;
    lp_st[j] = LoadF32(base, st + 204 + j * 4);
    late_ptr[j] = reinterpret_cast<uint32_t*>(base + LoadU32(base, p_late_arr + j * 4));
  }

  const float c_late_in_gain = LoadF32(base, st + 468);
  StoreF32(base, st + 476, c_late_in_gain);
  base[st + 472] = 0;
  const float c_early_gain = LoadF32(base, st + 464);
  StoreF32(base, st + 492, c_early_gain);
  base[st + 488] = 0;
  const float c_in_lp = LoadF32(base, st + 8);
  StoreF32(base, st + 16, c_in_lp);
  base[st + 12] = 0;
  const float c_in_lp_inv = PpcSub(c_one, c_in_lp);

  float in_lp1 = LoadF32(base, st + 28);
  float in_lp2 = LoadF32(base, st + 32);
  uint32_t* const p_early = reinterpret_cast<uint32_t*>(base + LoadU32(base, st + 848));
  const uint32_t p_ap_arr = LoadU32(base, st + 1156);
  uint32_t* const p_ap0 = reinterpret_cast<uint32_t*>(base + LoadU32(base, p_ap_arr + 0));
  uint32_t* const p_ap1 = reinterpret_cast<uint32_t*>(base + LoadU32(base, p_ap_arr + 4));
  const uint32_t ap0_m = LoadU32(base, st + 1184);
  const uint32_t ap1_m = LoadU32(base, st + 1188);
  uint32_t ap0_w = LoadU32(base, st + 1192);
  uint32_t ap1_w = LoadU32(base, st + 1196);
  uint32_t ap0_r = LoadU32(base, st + 1200);
  uint32_t ap1_r = LoadU32(base, st + 1204);
  const float ap_fb = LoadF32(base, st + 508);
  uint32_t* const p_diff = reinterpret_cast<uint32_t*>(base + LoadU32(base, st + 1056));
  const uint32_t dm = LoadU32(base, st + 1120);
  uint32_t dw = LoadU32(base, st + 1124);
  uint32_t dr[7];
  for (uint32_t t = 0; t < 7; ++t) dr[t] = LoadU32(base, st + 1128 + t * 4);
  const float c_late_fb_scale = LoadF32(base, st + 504);
  const float rot = LoadF32(base, st + 460);
  const bool has_dry = (dry_mix != c_zero);
  const int32_t per_ch = 8 / num_ch;

  float last_st_vals[24] = {};

#if defined(__aarch64__)
  const float64x2_t v_rot = vdupq_n_f64(double(rot));
  const float64x2_t v_late_in = vdupq_n_f64(double(c_late_in_gain));
  const float64x2_t v_fb_scale = vdupq_n_f64(double(c_late_fb_scale));
  float64x2_t v_late_gain[4], v_lp_a[4], v_lp_b[4];
  for (int p = 0; p < 4; ++p) {
    v_late_gain[p] = float64x2_t{double(late_gain[2 * p]), double(late_gain[2 * p + 1])};
    v_lp_a[p] = float64x2_t{double(lp_a[2 * p]), double(lp_a[2 * p + 1])};
    v_lp_b[p] = float64x2_t{double(lp_b[2 * p]), double(lp_b[2 * p + 1])};
  }
  auto neon_fmadd2 = [](float a0, float a1, float64x2_t b, float c0, float c1, float& out0,
                        float& out1) {
    float64x2_t va = {double(a0), double(a1)};
    float64x2_t vc = {double(c0), double(c1)};
    float32x2_t r = vcvt_f32_f64(vfmaq_f64(vc, va, b));
    out0 = vget_lane_f32(r, 0);
    out1 = vget_lane_f32(r, 1);
  };
  auto neon_fnmsub2 = [](float a0, float a1, float64x2_t c, float b0, float b1, float& out0,
                         float& out1) {
    // Exact IEEE-754 match to -fma(a, c, -b) including signed zero (-0.0 vs +0.0).
    float64x2_t va = {double(a0), double(a1)};
    float64x2_t vb = {double(b0), double(b1)};
    float32x2_t r = vcvt_f32_f64(vnegq_f64(vfmaq_f64(vnegq_f64(vb), va, c)));
    out0 = vget_lane_f32(r, 0);
    out1 = vget_lane_f32(r, 1);
  };
#endif

  // Step 4: main per-sample DSP loop.
  for (uint32_t i = 0; i < num_samples; ++i) {
    // Input 2-pole LP
    const float x = RdF(mono_u32, i);
    const float t12 = PpcMul(c_in_lp, x);
    const float t10 = PpcMul(c_in_lp_inv, in_lp2);
    in_lp1 = PpcFmadd(in_lp1, c_in_lp_inv, t12);
    in_lp2 = PpcFmadd(in_lp1, c_in_lp, t10);
    early_wr = (early_wr - 1u) & early_mask;
    WrF(p_early, early_wr, in_lp2);

    // Early tap 0 + 2-stage all-pass diffuser
    early_rd[0] = (early_rd[0] - 1u) & early_mask;
    const float v = PpcMul(RdF(p_early, early_rd[0]), c_early_gain);
    ap0_w = (ap0_w - 1u) & ap0_m;
    ap0_r = (ap0_r - 1u) & ap0_m;
    const float y0 = PpcFnmsub(ap_fb, v, RdF(p_ap0, ap0_r));
    WrF(p_ap0, ap0_w, PpcFmadd(ap_fb, y0, v));

    ap1_w = (ap1_w - 1u) & ap1_m;
    ap1_r = (ap1_r - 1u) & ap1_m;
    const float y1 = PpcFnmsub(ap_fb, y0, RdF(p_ap1, ap1_r));
    WrF(p_ap1, ap1_w, PpcFmadd(ap_fb, y1, y0));

    float er[8];
    er[0] = y1;
    dw = (dw - 1u) & dm;
    WrF(p_diff, dw, y1);
    for (int t = 0; t < 7; ++t) {
      dr[t] = (dr[t] - 1u) & dm;
      er[t + 1] = RdF(p_diff, dr[t]);
    }

    // 8-line FDN input + LP filter
#if defined(__aarch64__)
    for (int p = 0; p < 4; ++p) {
      const int j0 = 2 * p;
      const int j1 = j0 + 1;
      early_rd[j0 + 1] = (early_rd[j0 + 1] - 1u) & early_mask;
      early_rd[j1 + 1] = (early_rd[j1 + 1] - 1u) & early_mask;
      late_rd[j0] = (late_rd[j0] - 1u) & late_mask[j0];
      late_rd[j1] = (late_rd[j1] - 1u) & late_mask[j1];
      late_wr[j0] = (late_wr[j0] - 1u) & late_mask[j0];
      late_wr[j1] = (late_wr[j1] - 1u) & late_mask[j1];

      float64x2_t ve = {double(RdF(p_early, early_rd[j0 + 1])),
                        double(RdF(p_early, early_rd[j1 + 1]))};
      float64x2_t vs = vcvt_f64_f32(vcvt_f32_f64(vmulq_f64(v_late_in, ve)));
      float64x2_t vlv = {double(RdF(late_ptr[j0], late_rd[j0])),
                         double(RdF(late_ptr[j1], late_rd[j1]))};
      vs = vcvt_f64_f32(vcvt_f32_f64(vfmaq_f64(vs, vlv, v_late_gain[p])));
      vs = vcvt_f64_f32(vcvt_f32_f64(vmulq_f64(v_fb_scale, vs)));
      vs = vcvt_f64_f32(vcvt_f32_f64(vmulq_f64(v_lp_a[p], vs)));
      float64x2_t vst = {double(lp_st[j0]), double(lp_st[j1])};
      float32x2_t vout = vcvt_f32_f64(vfmaq_f64(vs, v_lp_b[p], vst));
      lp_st[j0] = vget_lane_f32(vout, 0);
      lp_st[j1] = vget_lane_f32(vout, 1);
    }
#else
    for (int j = 0; j < 8; ++j) {
      early_rd[j + 1] = (early_rd[j + 1] - 1u) & early_mask;
      float s = PpcMul(c_late_in_gain, RdF(p_early, early_rd[j + 1]));
      late_rd[j] = (late_rd[j] - 1u) & late_mask[j];
      const float lv = RdF(late_ptr[j], late_rd[j]);
      s = PpcFmadd(lv, late_gain[j], s);
      s = PpcMul(c_late_fb_scale, s);
      s = PpcMul(lp_a[j], s);
      lp_st[j] = PpcFmadd(lp_b[j], lp_st[j], s);
      late_wr[j] = (late_wr[j] - 1u) & late_mask[j];
    }
#endif

    // 8x8 Butterfly rotation matrix
    float a0, a1, a2, a3, a4, a5, a6, a7;
    float b0, b1, b2, b3, b4, b5, b6, b7;
    float c0, c1, c2, c3, c4, c5, c6, c7;
#if defined(__aarch64__)
    neon_fmadd2(lp_st[1], lp_st[3], v_rot, lp_st[0], lp_st[2], a0, a2);
    neon_fnmsub2(lp_st[0], lp_st[2], v_rot, lp_st[1], lp_st[3], a1, a3);
    neon_fmadd2(lp_st[5], lp_st[7], v_rot, lp_st[4], lp_st[6], a4, a6);
    neon_fnmsub2(lp_st[4], lp_st[6], v_rot, lp_st[5], lp_st[7], a5, a7);

    neon_fmadd2(a2, a3, v_rot, a0, a1, b0, b1);
    neon_fnmsub2(a0, a1, v_rot, a2, a3, b2, b3);
    neon_fmadd2(a6, a7, v_rot, a4, a5, b4, b5);
    neon_fnmsub2(a4, a5, v_rot, a6, a7, b6, b7);

    neon_fmadd2(b4, b5, v_rot, b0, b1, c0, c1);
    neon_fmadd2(b6, b7, v_rot, b2, b3, c2, c3);
    neon_fnmsub2(b0, b1, v_rot, b4, b5, c4, c5);
    neon_fnmsub2(b2, b3, v_rot, b6, b7, c6, c7);
#else
    a0 = PpcFmadd(lp_st[1], rot, lp_st[0]); a1 = PpcFnmsub(lp_st[0], rot, lp_st[1]);
    a2 = PpcFmadd(lp_st[3], rot, lp_st[2]); a3 = PpcFnmsub(lp_st[2], rot, lp_st[3]);
    a4 = PpcFmadd(lp_st[5], rot, lp_st[4]); a5 = PpcFnmsub(lp_st[4], rot, lp_st[5]);
    a6 = PpcFmadd(lp_st[7], rot, lp_st[6]); a7 = PpcFnmsub(lp_st[6], rot, lp_st[7]);
    b0 = PpcFmadd(a2, rot, a0); b1 = PpcFmadd(a3, rot, a1);
    b2 = PpcFnmsub(a0, rot, a2); b3 = PpcFnmsub(a1, rot, a3);
    b4 = PpcFmadd(a6, rot, a4); b5 = PpcFmadd(a7, rot, a5);
    b6 = PpcFnmsub(a4, rot, a6); b7 = PpcFnmsub(a5, rot, a7);
    c0 = PpcFmadd(rot, b4, b0); c1 = PpcFmadd(rot, b5, b1);
    c2 = PpcFmadd(rot, b6, b2); c3 = PpcFmadd(rot, b7, b3);
    c4 = PpcFnmsub(rot, b0, b4); c5 = PpcFnmsub(rot, b1, b5);
    c6 = PpcFnmsub(rot, b2, b6); c7 = PpcFnmsub(rot, b3, b7);
#endif
    WrF(late_ptr[0], late_wr[0], c1);
    WrF(late_ptr[1], late_wr[1], c2);
    WrF(late_ptr[2], late_wr[2], c3);
    WrF(late_ptr[3], late_wr[3], c4);
    WrF(late_ptr[4], late_wr[4], c5);
    WrF(late_ptr[5], late_wr[5], c6);
    WrF(late_ptr[6], late_wr[6], c7);
    WrF(late_ptr[7], late_wr[7], c0);

    if (i == num_samples - 1u) {
      const float tmp[24] = {a0, a1, a2, a3, a4, a5, a6, a7, b0, b1, b2, b3,
                             b4, b5, b6, b7, c0, c1, c2, c3, c4, c5, c6, c7};
      std::memcpy(last_st_vals, tmp, sizeof(tmp));
    }

    // Output channel mix
    const uint32_t row = i * uint32_t(num_ch);
    if (per_ch == 1) {
      for (int32_t ch = 0; ch < num_ch; ++ch) {
        float sum_er = PpcAdd(c_zero, er[ch]);
        late_out[ch] = (late_out[ch] - 1u) & late_mask[ch];
        const float sum_late = PpcAdd(RdF(late_ptr[ch], late_out[ch]), c_zero);
        if (has_dry) {
          sum_er = PpcFmadd(RdF(in_u32, row + uint32_t(ch)), dry_mix, sum_er);
        }
        WrF(out_u32, row + uint32_t(ch), PpcAdd(sum_er, sum_late));
      }
    } else {
      for (int32_t ch = 0; ch < num_ch; ++ch) {
        float sum_er = c_zero;
        float sum_late = c_zero;
        for (int32_t m = 0; m < per_ch; ++m) {
          const int32_t idx = ch + m * num_ch;
          sum_er = PpcAdd(sum_er, er[idx]);
          late_out[idx] = (late_out[idx] - 1u) & late_mask[idx];
          sum_late = PpcAdd(RdF(late_ptr[idx], late_out[idx]), sum_late);
        }
        if (has_dry) {
          sum_er = PpcFmadd(RdF(in_u32, row + uint32_t(ch)), dry_mix, sum_er);
        }
        WrF(out_u32, row + uint32_t(ch), PpcAdd(sum_er, sum_late));
      }
    }
  }

  // Write back updated state once
  StoreF32(base, st + 28, in_lp1);
  StoreF32(base, st + 32, in_lp2);
  StoreU32(base, st + 980, early_wr);
  for (uint32_t k = 0; k < 9; ++k) StoreU32(base, st + 984 + k * 4, early_rd[k]);
  StoreU32(base, st + 1192, ap0_w);
  StoreU32(base, st + 1196, ap1_w);
  StoreU32(base, st + 1200, ap0_r);
  StoreU32(base, st + 1204, ap1_r);
  StoreU32(base, st + 1124, dw);
  for (uint32_t t = 0; t < 7; ++t) StoreU32(base, st + 1128 + t * 4, dr[t]);
  for (uint32_t j = 0; j < 8; ++j) {
    StoreF32(base, st + 204 + j * 4, lp_st[j]);
    StoreU32(base, st + 720 + j * 4, late_wr[j]);
    StoreU32(base, st + 752 + j * 4, late_rd[j]);
    StoreU32(base, st + 816 + j * 4, late_out[j]);
  }
  for (uint32_t k = 0; k < 24; ++k) StoreF32(base, st + 236 + k * 4, last_st_vals[k]);
}

struct VerifySnapshot {
  static constexpr uint32_t kStBytes = 1248;
  uint8_t st_orig[kStBytes];
  std::vector<uint8_t> in_orig;
  std::vector<uint8_t> out_orig;
  std::vector<uint8_t> mono_orig;
  std::vector<uint8_t> early_orig;
  std::vector<uint8_t> ap0_orig;
  std::vector<uint8_t> ap1_orig;
  std::vector<uint8_t> diff_orig;
  std::vector<uint8_t> late_orig[8];
};

void RunVerified(PPCContext& ctx, uint8_t* base, uint32_t st, uint32_t in_buf, uint32_t out_buf,
                 int32_t num_ch, uint32_t num_samples, float dry_mix) {
  static uint64_t verified = 0;
  static uint64_t mismatches = 0;
  static uint64_t orig_ns_sum = 0;
  static uint64_t fast_ns_sum = 0;

  // Snapshot all mutable guest memory touched by sub_8272C7C0.
  const uint32_t p_mono = LoadU32(base, st + 0);
  const uint32_t p_early = LoadU32(base, st + 848);
  const uint32_t early_bytes = (LoadU32(base, st + 976) + 1u) * 4u;
  const uint32_t p_ap_arr = LoadU32(base, st + 1156);
  const uint32_t p_ap0 = LoadU32(base, p_ap_arr + 0);
  const uint32_t p_ap1 = LoadU32(base, p_ap_arr + 4);
  const uint32_t ap0_bytes = (LoadU32(base, st + 1184) + 1u) * 4u;
  const uint32_t ap1_bytes = (LoadU32(base, st + 1188) + 1u) * 4u;
  const uint32_t p_diff = LoadU32(base, st + 1056);
  const uint32_t diff_bytes = (LoadU32(base, st + 1120) + 1u) * 4u;
  const uint32_t p_late_arr = LoadU32(base, st + 516);
  uint32_t p_late[8], late_bytes[8];
  for (int j = 0; j < 8; ++j) {
    p_late[j] = LoadU32(base, p_late_arr + j * 4);
    late_bytes[j] = (LoadU32(base, st + 688 + j * 4) + 1u) * 4u;
  }
  const uint32_t io_bytes = num_samples * uint32_t(num_ch) * 4u;
  const uint32_t mono_bytes = num_samples * 4u;

  VerifySnapshot snap;
  std::memcpy(snap.st_orig, base + st, VerifySnapshot::kStBytes);
  snap.in_orig.assign(base + in_buf, base + in_buf + io_bytes);
  snap.out_orig.assign(base + out_buf, base + out_buf + io_bytes);
  snap.mono_orig.assign(base + p_mono, base + p_mono + mono_bytes);
  snap.early_orig.assign(base + p_early, base + p_early + early_bytes);
  snap.ap0_orig.assign(base + p_ap0, base + p_ap0 + ap0_bytes);
  snap.ap1_orig.assign(base + p_ap1, base + p_ap1 + ap1_bytes);
  snap.diff_orig.assign(base + p_diff, base + p_diff + diff_bytes);
  for (int j = 0; j < 8; ++j) {
    snap.late_orig[j].assign(base + p_late[j], base + p_late[j] + late_bytes[j]);
  }

  // 1) Run original PPC lift.
  PPCContext ctx_copy = ctx;
  const auto t0 = std::chrono::steady_clock::now();
  __imp__sub_8272C7C0(ctx_copy, base);
  const auto t1 = std::chrono::steady_clock::now();
  orig_ns_sum += uint64_t(std::chrono::duration_cast<std::chrono::nanoseconds>(t1 - t0).count());

  // Capture original outputs (st + out_buf + in_buf).
  uint8_t st_ref[VerifySnapshot::kStBytes];
  std::memcpy(st_ref, base + st, VerifySnapshot::kStBytes);
  std::vector<uint8_t> out_ref(base + out_buf, base + out_buf + io_bytes);
  std::vector<uint8_t> in_ref(base + in_buf, base + in_buf + io_bytes);

  // Restore snapshot and run fast kernel.
  std::memcpy(base + st, snap.st_orig, VerifySnapshot::kStBytes);
  std::memcpy(base + in_buf, snap.in_orig.data(), io_bytes);
  std::memcpy(base + out_buf, snap.out_orig.data(), io_bytes);
  std::memcpy(base + p_mono, snap.mono_orig.data(), mono_bytes);
  std::memcpy(base + p_early, snap.early_orig.data(), early_bytes);
  std::memcpy(base + p_ap0, snap.ap0_orig.data(), ap0_bytes);
  std::memcpy(base + p_ap1, snap.ap1_orig.data(), ap1_bytes);
  std::memcpy(base + p_diff, snap.diff_orig.data(), diff_bytes);
  for (int j = 0; j < 8; ++j) {
    std::memcpy(base + p_late[j], snap.late_orig[j].data(), late_bytes[j]);
  }

  const auto t2 = std::chrono::steady_clock::now();
  ctx.fpscr.disableFlushMode();
  RunFastSteadyState(base, st, in_buf, out_buf, num_ch, num_samples, dry_mix);
  const auto t3 = std::chrono::steady_clock::now();
  fast_ns_sum += uint64_t(std::chrono::duration_cast<std::chrono::nanoseconds>(t3 - t2).count());

  bool ok = (std::memcmp(base + out_buf, out_ref.data(), io_bytes) == 0) &&
            (std::memcmp(base + in_buf, in_ref.data(), io_bytes) == 0) &&
            (std::memcmp(base + st, st_ref, VerifySnapshot::kStBytes) == 0);
  ++verified;
  if (!ok) {
    ++mismatches;
    if (mismatches <= 4) {
      REXLOG_WARN("[dsp] D4 verify MISMATCH on block #{} (ch={} n={} dry={})", verified, num_ch,
                  num_samples, dry_mix);
    }
  }
  if (verified == 1 || verified == 64 || (verified % 500) == 0) {
    REXLOG_INFO("[dsp] D4 verify: blocks={} mismatches={} orig_avg_us={:.1f} fast_avg_us={:.1f}",
                verified, mismatches, double(orig_ns_sum) / double(verified * 1000.0),
                double(fast_ns_sum) / double(verified * 1000.0));
  }
}

}  // namespace
}  // namespace gh3::dsp

REX_HOOK_RAW(sub_8272C7C0) {
  static std::atomic<uint64_t> fast_calls{0};
  static std::atomic<uint64_t> fallback_calls{0};
  static std::atomic<bool> logged_once{false};

  if (!REXCVAR_GET(gh3_dsp_reverb_fast)) {
    fallback_calls.fetch_add(1, std::memory_order_relaxed);
    __imp__sub_8272C7C0(ctx, base);
    return;
  }

  const uint32_t st = ctx.r3.u32;
  const uint32_t in_buf = ctx.r4.u32;
  const uint32_t out_buf = ctx.r5.u32;
  const int32_t num_ch = ctx.r6.s32;
  const uint32_t num_samples = ctx.r7.u32;
  const float dry_mix = float(ctx.f2.f64);

  if (!gh3::dsp::CanRunFastSteadyState(base, st, num_ch, num_samples)) {
    fallback_calls.fetch_add(1, std::memory_order_relaxed);
    __imp__sub_8272C7C0(ctx, base);
    return;
  }

  if (REXCVAR_GET(gh3_dsp_reverb_verify)) {
    static std::atomic<uint64_t> verify_count{0};
    if (verify_count.fetch_add(1, std::memory_order_relaxed) < 64) {
      gh3::dsp::RunVerified(ctx, base, st, in_buf, out_buf, num_ch, num_samples, dry_mix);
      fast_calls.fetch_add(1, std::memory_order_relaxed);
      return;
    }
  }

  ctx.fpscr.disableFlushMode();
  gh3::dsp::RunFastSteadyState(base, st, in_buf, out_buf, num_ch, num_samples, dry_mix);
  const uint64_t n = fast_calls.fetch_add(1, std::memory_order_relaxed) + 1;
  if (!logged_once.exchange(true, std::memory_order_relaxed) || (n % 10000) == 0) {
    REXLOG_INFO("[dsp] D4 reverb fast kernel active: fast={} fallback={} (ch={} n={})", n,
                fallback_calls.load(std::memory_order_relaxed), num_ch, num_samples);
  }
}
