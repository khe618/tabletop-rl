#!/usr/bin/env python3
"""The linker for ``build.sh``: what rustc asks of ``emcc -sSIDE_MODULE=2``, done by the
``rust-lld`` that comes with Rust, so that nobody needs Emscripten. The result is a WebAssembly
side module; everything it lacks (Python, libc) comes from Pyodide when it is loaded."""

import json
import os
import subprocess
import sys

args, inputs, exports, out = sys.argv[1:], [], [], None
if len(args) == 1 and args[0].startswith("@"):
    args = [a.strip('"') for a in open(args[0][1:], encoding="utf-8").read().splitlines()]
rest = iter(args)
for a in rest:
    if a == "-o":
        out = next(rest)
    elif a == "-L":
        inputs.append("-L" + next(rest))
    elif a.endswith((".o", ".rlib", ".a")):
        inputs.append(a)
    elif a.startswith("EXPORTED_FUNCTIONS="):
        exports = [f"--export={name[1:]}" for name in json.loads(a.partition("=")[2]) if name.startswith("_PyInit_")]
if not exports:
    sys.exit(f"no Python module to link in {args}")
sys.exit(subprocess.call([
    os.environ["RUST_LLD"], "-flavor", "wasm", "-shared", "--experimental-pic", "--unresolved-symbols=import-dynamic",
    "-Bsymbolic", "--gc-sections", "--strip-all", "-O2", "--export=__wasm_call_ctors",
    "--export-if-defined=__wasm_apply_data_relocs", *exports, *inputs, "-o", out]))
