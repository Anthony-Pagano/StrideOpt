// Run with plain `node` (Node 22+ strips types): keep to erasable syntax only.
import { writeFile } from "node:fs/promises";

const base = (process.env.VITE_API_BASE_URL ?? "http://localhost:8000").replace(/\/+$/, "");
const url = `${base}/openapi.json`;

let body: unknown;
try {
  const res = await fetch(url);
  if (!res.ok) {
    throw new Error(`HTTP ${String(res.status)}`);
  }
  body = await res.json();
} catch (err) {
  const reason = err instanceof Error ? err.message : String(err);
  console.error(`Could not fetch ${url} (${reason}). Is the StrideOpt API running?`);
  process.exit(1);
}

const out = new URL("../openapi.json", import.meta.url);
await writeFile(out, JSON.stringify(body, null, 2) + "\n");
console.log(`Wrote ${out.pathname}`);
