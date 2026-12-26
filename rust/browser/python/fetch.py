"""Puts Python itself for web pages under ``tabletop_rl/ui/static/python``: Pyodide and the parts
of numpy that the bots use. Both are committed; run this again to move to newer versions
(numpy's wheel must be for the same Python and the same ``pyemscripten`` ABI as Pyodide)."""

import hashlib
import io
import json
import tarfile
import urllib.request
import zipfile
from pathlib import Path

OUT = Path(__file__).resolve().parents[3] / "tabletop_rl/ui/static/python"
PYODIDE = ("https://registry.npmjs.org/pyodide/-/pyodide-314.0.8.tgz",
           "9a52704e0ae5b07aaacb8e4fed9f1658e8024694a078695ea45ac79dee4cefcb")
NUMPY = ("https://files.pythonhosted.org/packages/17/b2/61f2d05541958d904dd53fc991ad5f40211958b96a78fd79ecc5f3b18d3f/"
         "numpy-2.6.0rc1-cp314-cp314-pyemscripten_2026_0_wasm32.whl",
         "e716de8a724cf127b8a0accf200d13cc1f985021dfa99894085ea60c16755da8")
FILES = ("pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "python_stdlib.zip")
UNUSED = ("/tests/", "numpy/f2py/", "numpy/polynomial/", "numpy/testing/", "numpy/_pyinstaller/", "numpy/doc/", "numpy/typing/")


def get(url: str, sha256: str) -> io.BytesIO:
    with urllib.request.urlopen(url) as r:
        data = r.read()
    if hashlib.sha256(data).hexdigest() != sha256:
        raise SystemExit(f"{url} isn't the file it was: {hashlib.sha256(data).hexdigest()}")
    return io.BytesIO(data)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=get(*PYODIDE)) as t:
        for name in FILES:
            (OUT / name).write_bytes(t.extractfile(f"package/{name}").read())
        info = json.load(t.extractfile("package/pyodide-lock.json"))["info"]
    # no packages: ours don't come from Pyodide's collection
    (OUT / "pyodide-lock.json").write_text(json.dumps({"info": info, "packages": {}}) + "\n", encoding="utf-8")
    with zipfile.ZipFile(get(*NUMPY)) as z, zipfile.ZipFile(OUT / "numpy.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as out:
        for i in z.infolist():
            if not any(u in i.filename for u in UNUSED) and not i.filename.endswith((".pyi", ".h", ".a", ".pxd")):
                out.writestr(zipfile.ZipInfo(i.filename), z.read(i), zipfile.ZIP_DEFLATED)


if __name__ == "__main__":
    main()
