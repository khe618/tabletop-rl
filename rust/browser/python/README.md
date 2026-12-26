# Python in the player's browser

Bots think in the browser of a person who plays alone against them, and reviews of finished games are
worked out in the browser of whoever opens them, by the same Python code that the server has (`tabletop_rl/ui/browser.py`, `in_page.py`; `static/python.js`, `python_worker.js`).
What that needs lies in `tabletop_rl/ui/static/python`, committed so that neither the site nor its
visitors depend on another host:

- `fetch.py` puts [Pyodide](https://pyodide.org) (Python for WebAssembly, MPL-2.0; it contains CPython,
  PSF licence) and the used parts of numpy (BSD-3-Clause) there, unchanged.
- `build.sh` builds the Rust engines as Python modules for it. It needs `rustup target add
  wasm32-unknown-emscripten`, but not Emscripten: `link.py` does the linking with Rust's own linker.

**After a change to an engine, run `build.sh <crate>` as well as building its wheel.**
`tests/test_in_page.py` plays the same games with both and fails if they differ.

`rust/dense_core` multiplies matrices there, where numpy has no BLAS.
