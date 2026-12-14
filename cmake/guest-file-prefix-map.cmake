# Loaded by the standalone Runtime SDK guest project on macOS.
# Use libnx's original specs. GCC resolves its DEVKITPRO reference even when
# the prefix contains spaces. Quote the whole driver argument for Ninja.
string(REPLACE "-specs=${CMAKE_BINARY_DIR}/switch.specs"
    "\"-specs=${DEVKITPRO}/libnx/switch.specs\""
    CMAKE_EXE_LINKER_FLAGS "${CMAKE_EXE_LINKER_FLAGS}")

add_compile_options(
    "-ffile-prefix-map=${GH3_RUNTIME_SDK}=/sdk"
    "-ffile-prefix-map=${GH3_GENERATED_DIR}=/generated"
    "-ffile-prefix-map=${CMAKE_BINARY_DIR}=/build"
    "-ffile-prefix-map=${DEVKITPRO}=/opt/devkitpro")
