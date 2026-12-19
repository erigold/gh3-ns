#version 450
// SPDX-License-Identifier: GPL-3.0-or-later
//
// Copies a rectangle of a color image into another of the same format, for
// resolves. vkCmdCopyImage on NVK draws through its meta path, which creates
// image views and buffers for every copy and destroys them when the command
// buffer is reset: with about 30 resolves a frame that was 5% of the command
// ring thread. This needs no objects of its own (shaderStorageImageWrite-
// WithoutFormat covers every destination format with one pipeline).
//
// Rebuild copy_color_cs.h after editing:
//   glslangValidator -S comp -V --target-env vulkan1.1
//     --vn kCopyColorCs -o copy_color_cs.h copy_color.cs.glsl
#extension GL_EXT_samplerless_texture_functions : require
layout(local_size_x = 16, local_size_y = 8) in;
layout(set = 0, binding = 0) uniform texture2D source;
layout(set = 0, binding = 1) uniform writeonly image2D dest;
layout(push_constant) uniform Params {
  ivec2 source_origin;
  ivec2 dest_origin;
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
  ivec2 sp0 = source_origin + ivec2(int(x0), int(y));
  ivec2 dp0 = dest_origin + ivec2(int(x0), int(y));
  vec4 c0 = texelFetch(source, sp0, 0);
  if (x0 + 1u < size.x) {
    vec4 c1 = texelFetch(source, sp0 + ivec2(1, 0), 0);
    imageStore(dest, dp0, c0);
    imageStore(dest, dp0 + ivec2(1, 0), c1);
  } else {
    imageStore(dest, dp0, c0);
  }
}
