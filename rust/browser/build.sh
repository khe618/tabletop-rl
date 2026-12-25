#!/bin/sh
# Builds a game's engine for web pages: rust/browser/build.sh patchwork
# (once before: rustup target add wasm32-unknown-unknown)
set -e
cd "$(dirname "$0")/.."
RUSTFLAGS="-C target-feature=+simd128 -C strip=symbols --remap-path-prefix=$HOME=" \
  cargo build --release --locked --no-default-features --target wasm32-unknown-unknown --manifest-path "$1_core/Cargo.toml"
cp "$1_core/target/wasm32-unknown-unknown/release/$1_core.wasm" "../tabletop_rl/ui/static/games/$1.wasm"
