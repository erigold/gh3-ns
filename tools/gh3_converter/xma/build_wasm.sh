#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"
OUT_WASM="${1:-$REPO_ROOT/out/tools/xma1.wasm}"

# Find an LLVM clang capable of targeting wasm32 alongside wasm-ld
CLANG="${WASM_CLANG:-}"
if [ -z "$CLANG" ]; then
  for cand in /opt/homebrew/opt/llvm/bin/clang /usr/local/opt/llvm/bin/clang clang; do
    if command -v "$cand" >/dev/null 2>&1; then
      if "$cand" --print-targets 2>/dev/null | grep -q "wasm32"; then
        CLANG="$cand"
        break
      fi
    fi
  done
fi

if [ -z "$CLANG" ]; then
  echo "ERROR: No clang with wasm32 target found (install Homebrew llvm + lld)." >&2
  exit 1
fi

WASM_LD="${WASM_LD:-$(command -v wasm-ld || true)}"
if [ -z "$WASM_LD" ] && [ -x "$(dirname "$CLANG")/wasm-ld" ]; then
  WASM_LD="$(dirname "$CLANG")/wasm-ld"
fi
if [ -z "$WASM_LD" ]; then
  echo "ERROR: wasm-ld not found (install Homebrew lld)." >&2
  exit 1
fi

mkdir -p "$(dirname "$OUT_WASM")"
TMP_DIR="$(mktemp -d)"
trap 'rm -rf "$TMP_DIR"' EXIT

CFLAGS=(
  --target=wasm32
  -O3
  -std=c99
  -ffreestanding
  -fno-builtin
  -fno-exceptions
  -I"$SCRIPT_DIR/wasm_include"
  -I"$SCRIPT_DIR"
)

"$CLANG" "${CFLAGS[@]}" -c "$SCRIPT_DIR/xma_encode.c" -o "$TMP_DIR/xma_encode.o"
"$CLANG" "${CFLAGS[@]}" -c "$SCRIPT_DIR/xma1_wasm.c" -o "$TMP_DIR/xma1_wasm.o"

"$WASM_LD" \
  --no-entry \
  --export-dynamic \
  --initial-memory=2097152 \
  --max-memory=268435456 \
  -z stack-size=262144 \
  "$TMP_DIR/xma_encode.o" \
  "$TMP_DIR/xma1_wasm.o" \
  -o "$OUT_WASM"

ls -lh "$OUT_WASM"
