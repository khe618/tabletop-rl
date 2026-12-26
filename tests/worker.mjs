// Runs static/python_worker.js in Node, with files for a server:
// node worker.mjs <worker> <asks.json>   asks: [[ask, body]...]; prints the replies as JSON
import fs from "node:fs";
import { fileURLToPath, pathToFileURL } from "node:url";

const [worker, asks] = process.argv.slice(2);
globalThis.fetch = async (url) => new Response(fs.readFileSync(String(url).startsWith("file:") ? fileURLToPath(url) : url),
  { headers: { "Content-Type": String(url).endsWith(".wasm") ? "application/wasm" : "application/octet-stream" } });
let heard;
globalThis.self = { postMessage: (x) => heard(x) };
await import(pathToFileURL(worker));
const replies = [];
for (const [ask, body] of JSON.parse(fs.readFileSync(asks, "utf8"))) {
  const answer = new Promise((done) => { heard = done; });
  self.onmessage({ data: { id: 1, ask, body } });
  replies.push(await answer);
}
fs.writeFileSync(1, JSON.stringify(replies, null, 0));
process.exit(0);
