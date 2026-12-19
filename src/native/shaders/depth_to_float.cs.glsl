#version 450
// SPDX-License-Identifier: GPL-3.0-or-later
//
// Copies a rectangle of a depth buffer into the R32_SFLOAT image the
// translated shaders sample a depth resolve (k_24_8, k_24_8_FLOAT) as, in one
// pass. Reading the depth through a buffer with two copies cost about 1 ms of
// GPU time per full-screen resolve on this GPU; this is a small fraction.
//
// Rebuild depth_to_float_cs.h after editing:
//   glslangValidator -S comp -V --target-env vulkan1.1
//     --vn kDepthToFloatCs -o depth_to_float_cs.h depth_to_float.cs.glsl
#extension GL_EXT_samplerless_texture_functions : require
layout(local_size_x = 16, local_size_y = 8) in;
layout(set = 0, binding = 0) uniform texture2D depth_buffer;
layout(set = 0, binding = 1, r32f) uniform writeonly image2D dest;
layout(push_constant) uniform Params {
  ivec2 origin;
  uvec2 size;
};
void main() {
  uint y = gl_GlobalInvocationID.y;
  if (y >= size.y) {
    return;
  }
  uint x0 = gl_GlobalInvocationID.x * 2u;
  if (x0 >= size.x) {
    return;
  }
  ivec2 c0 = origin + ivec2(int(x0), int(y));
  float d0 = texelFetch(depth_buffer, c0, 0).r;
  if (x0 + 1u < size.x) {
    float d1 = texelFetch(depth_buffer, c0 + ivec2(1, 0), 0).r;
    imageStore(dest, c0, vec4(d0));
    imageStore(dest, c0 + ivec2(1, 0), vec4(d1));
  } else {
    imageStore(dest, c0, vec4(d0));
  }
}
