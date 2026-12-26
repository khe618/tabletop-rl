"""Work that a person's browser does instead of the server, in Python: the same code runs there.

A page loads Pyodide (Python for web pages), numpy and the game's Rust engine, all built for
WebAssembly and committed under ``static/python`` (``rust/browser/python`` builds them), the
package's own source (``code``) and a bot's network (``network``). ``static/python.js`` starts
as many workers as the device has room for, and each runs ``in_page.py``.

A game takes part by naming its Rust module as ``ENGINE`` in its package. Whatever goes wrong in
the page, the server does the work, as it does for browsers that can't.
"""

from __future__ import annotations

import gzip
import hashlib
import importlib
import io
import shutil
import tempfile
import threading
import zipfile
from functools import lru_cache
from pathlib import Path

import numpy as np

from tabletop_rl.rl.env import GAMES_PACKAGE

PACKAGE = Path(__file__).resolve().parents[1]
FILES = PACKAGE / "ui/static/python"
PACKED = {".zip"}        # compressed already
UI = ("__init__.py", "plugins.py", "review.py", "in_page.py")        # of this folder; the rest is the server's


def _version(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


@lru_cache(maxsize=1)
def files() -> tuple[frozenset[str], str]:
    """The names of the files that every page loads (``FILES``), and one version for them all."""
    h, names = hashlib.sha256(), sorted(f.name for f in FILES.iterdir() if f.is_file())
    for name in names:
        with open(FILES / name, "rb") as f:
            h.update(name.encode() + hashlib.file_digest(f, "sha256").digest())
    return frozenset(names), h.hexdigest()[:16]


_packing = threading.Lock()
_folder: tempfile.TemporaryDirectory | None = None


def packed(name: str) -> Path | None:
    """The file of ``FILES`` compressed with gzip, made when first asked for and kept on the disk,
    not in the small server's memory; None if that would not make it smaller."""
    if Path(name).suffix in PACKED:
        return None
    global _folder
    with _packing:          # several are asked for at once
        _folder = _folder or tempfile.TemporaryDirectory(prefix="tabletop-rl-")
        out = Path(_folder.name) / f"{name}.gz"
        if not out.exists():
            part = out.with_suffix(".part")
            with open(FILES / name, "rb") as f, gzip.open(part, "wb", compresslevel=6) as z:
                shutil.copyfileobj(f, z)
            part.replace(out)
    return out


@lru_cache(maxsize=1)
def code() -> tuple[bytes, str]:
    """The package's source and the games' data as a zip file, and its version."""
    files = [PACKAGE / "__init__.py", *(PACKAGE / "ui" / f for f in UI), *PACKAGE.glob("rl/*.py"),
             *PACKAGE.glob("games/**/*.py"), *PACKAGE.glob("games/**/data/*.json")]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(files):
            # a fixed date, so that the same code is the same file
            z.writestr(zipfile.ZipInfo(f"tabletop_rl/{f.relative_to(PACKAGE).as_posix()}"), f.read_bytes(), zipfile.ZIP_DEFLATED)
    data = out.getvalue()
    return data, _version(data)


@lru_cache(maxsize=32)
def _network(path: Path, mtime: float) -> tuple[bytes, str]:
    with np.load(path, allow_pickle=False) as z:
        arrays = {k: z[k].astype(np.float16) if z[k].dtype == np.float32 else z[k] for k in z.files}
    out = io.BytesIO()
    np.savez(out, **arrays)
    # np.savez writes the time into the file, so its version comes from what is in it
    h = hashlib.sha256()
    for k, x in arrays.items():
        h.update(f"{k} {x.dtype} {x.shape} ".encode() + x.tobytes())
    return out.getvalue(), h.hexdigest()[:16]


def network(path: Path) -> tuple[bytes, str]:
    """An agent's ``.npz`` file at half the size (16-bit floats play as well), and its version."""
    return _network(path, path.stat().st_mtime)


def engine(game: str) -> str | None:
    """The game's Rust module, if web pages can have it."""
    name = getattr(importlib.import_module(f"{GAMES_PACKAGE}.{game}"), "ENGINE", None)
    return name if name and (FILES / f"{name}.wasm").is_file() else None


def needs(game: str, rel: str, path: Path) -> dict | None:
    """What a page loads to run ``in_page.Bot`` for agent ``rel`` (at ``path``); None: it can't."""
    name = engine(game)
    return name and {"game": game, "engines": [name], "files": f"/api/python/files/{files()[1]}/",
                     "code": f"/api/python/code.zip?v={code()[1]}",
                     "network": f"/api/python/network/{rel}?v={network(path)[1]}"}
