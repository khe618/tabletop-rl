#!/bin/sh
# Builds engines as Python modules for web pages (see README.md beside this file):
#   rust/browser/python/build.sh azul_core          one engine
#   rust/browser/python/build.sh                    all of them
# (once before: rustup target add wasm32-unknown-emscripten)
set -e
here=$(cd "$(dirname "$0")" && pwd)
cd "$here/../.."
[ $# -gt 0 ] || set -- $(ls -d *_core)
RUST_LLD=$(find "$(rustc --print sysroot)" -name rust-lld | head -1)
export RUST_LLD PYO3_CROSS=1 PYO3_CROSS_PYTHON_VERSION=3.14
export CARGO_TARGET_WASM32_UNKNOWN_EMSCRIPTEN_LINKER="$here/link.py"
export RUSTFLAGS="-C target-feature=+simd128 -C relocation-model=pic --remap-path-prefix=$HOME="
for name in "$@"; do
  cargo rustc --release --locked --lib --crate-type cdylib --target wasm32-unknown-emscripten --manifest-path "$name/Cargo.toml"
  install -m 644 "${CARGO_TARGET_DIR:-$name/target}/wasm32-unknown-emscripten/release/$name.wasm" "../tabletop_rl/ui/static/python/$name.wasm"
done
