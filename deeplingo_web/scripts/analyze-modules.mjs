// WEB-8C module composition analysis — LOCAL TOOL, not shipped/CI.
//
//   node scripts/analyze-modules.mjs
//
// Builds with an inline reporting plugin and prints the largest modules
// (by rendered size) grouped per package/source area, plus per-chunk size.
// Uses the installed vite build API; no extra dependency.

import { build } from "vite";

const perModule = [];

await build({
  logLevel: "warn",
  plugins: [
    {
      name: "web-8c-module-report",
      generateBundle(_options, bundle) {
        for (const [name, chunk] of Object.entries(bundle)) {
          if (chunk.type !== "chunk") continue;
          console.log(`chunk ${name}  raw ${(Buffer.byteLength(chunk.code) / 1024).toFixed(1)} KiB  modules: ${Object.keys(chunk.modules).length}`);
          for (const [id, info] of Object.entries(chunk.modules)) {
            perModule.push({ chunk: name, id, size: info.renderedLength ?? 0 });
          }
        }
      },
    },
  ],
});

function area(id) {
  const normalized = id.replaceAll("\\", "/");
  const nm = normalized.indexOf("node_modules/");
  if (nm >= 0) {
    const rest = normalized.slice(nm + "node_modules/".length);
    const parts = rest.split("/");
    return `npm:${parts[0].startsWith("@") ? `${parts[0]}/${parts[1]}` : parts[0]}`;
  }
  if (normalized.includes("/src/")) {
    const rel = normalized.slice(normalized.indexOf("/src/") + "/src/".length);
    const parts = rel.split("/");
    return parts.length > 1 ? `src:${parts[0]}/${parts[1] ?? ""}` : `src:${parts[0]}`;
  }
  return "other";
}

const grouped = new Map();
for (const m of perModule) {
  const key = `${m.chunk}::${area(m.id)}`;
  grouped.set(key, (grouped.get(key) ?? 0) + m.size);
}

console.log("\n=== largest module areas (rendered bytes) ===");
for (const [key, size] of [...grouped.entries()].sort((a, b) => b[1] - a[1]).slice(0, 24)) {
  const [chunk, areaName] = key.split("::");
  console.log(`${String(size).padStart(8)}  ${areaName.padEnd(34)} (${chunk})`);
}
