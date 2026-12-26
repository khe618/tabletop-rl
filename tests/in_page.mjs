// Runs Python code with the engines for web pages, as static/python_worker.js loads them:
// node in_page.mjs <static/python> <code.zip> <script.py> <engine>...   prints what the script's last line is
import fs from "node:fs";
import path from "node:path";
import { pathToFileURL } from "node:url";

const [files, code, script, ...engines] = process.argv.slice(2);
const read = (f) => new Uint8Array(fs.readFileSync(f));
const { loadPyodide } = await import(pathToFileURL(path.join(files, "pyodide.mjs")));
const py = await loadPyodide({ indexURL: files + path.sep });
const home = py.runPython("import site; site.getsitepackages()[0]");
for (const zip of [path.join(files, "numpy.zip"), code]) py.unpackArchive(read(zip), "zip", { extractDir: home });
for (const e of engines) py.FS.writeFile(`${home}/${e}.abi3.so`, read(path.join(files, `${e}.wasm`)));
try {
  console.log(py.runPython(fs.readFileSync(script, "utf8")));
} catch (e) {
  console.error(String(e.message || e).slice(-3000));       // not the whole of pyodide.asm.mjs
  process.exit(1);
}
