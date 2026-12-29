import { createHash } from "node:crypto";
import { readFileSync, readdirSync, renameSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import type { Plugin } from "vite";
import { defineConfig } from "vitest/config";
import { splitByIsolation } from "./vitest.isolation.ts";

// Unit tests cover the pure, side-effect-free logic modules (layout / diff /
// keymap / ordering / stage). They need no DOM, so the lightweight "node"
// environment is used. This config is separate from vite.config.ts on
// purpose: the production build (vite build) is untouched by test settings.

const HERE = fileURLToPath(new URL(".", import.meta.url));

/** Every test file under src/, path relative to frontend/ → its text. */
function testFiles(dir = join(HERE, "src"), out: Record<string, string> = {}) {
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const p = join(dir, entry.name);
    if (entry.isDirectory()) testFiles(p, out);
    else if (entry.name.endsWith(".test.ts")) out[relative(HERE, p).split("\\").join("/")] = readFileSync(p, "utf8");
  }
  return out;
}

/** The app's sources for src/__tests__/sourceText.ts, as one module:
 * `virtual:mf-app-sources` → { "lib/keymap.ts": "<its text>", … }, every
 * .ts/.tsx/.css under src/ but src/__tests__/.
 *
 * It replaces an eager `import.meta.glob(…?raw)`: that made every isolated
 * test file that reads source text load ~1,000 modules, 13 MB of text sent
 * to its worker and parsed again, about half a second each. The plugin
 * writes the text once per run to one JSON file in the system temp folder;
 * the module reads it from disk in the worker (one read, one JSON.parse). */
function appSources(): Plugin {
  const id = "virtual:mf-app-sources";
  const resolved = "\0" + id;
  return {
    name: "mf-app-sources",
    resolveId: (source) => (source === id ? resolved : null),
    load(loadId) {
      if (loadId !== resolved) return null;
      const src = join(HERE, "src");
      const out: Record<string, string> = {};
      const walk = (dir: string) => {
        for (const entry of readdirSync(dir, { withFileTypes: true })) {
          const p = join(dir, entry.name);
          if (entry.isDirectory()) {
            if (p !== join(src, "__tests__")) walk(p);
          } else if (/\.(ts|tsx|css)$/.test(entry.name)) {
            out[relative(src, p).split("\\").join("/")] = readFileSync(p, "utf8");
            this.addWatchFile(p);
          }
        }
      };
      walk(src);
      const sorted = Object.fromEntries(Object.keys(out).sort().map((k) => [k, out[k]]));
      // One file per checkout in the system temp folder, replaced whole
      // (write then rename), so a second run never reads half of it and
      // nothing piles up.
      const key = createHash("sha1").update(HERE).digest("hex").slice(0, 12);
      const file = join(tmpdir(), `mf-app-sources-${key}.json`);
      const part = `${file}.${process.pid}`;
      writeFileSync(part, JSON.stringify(sorted));
      renameSync(part, file);
      return [
        'const fs = globalThis.process.getBuiltinModule("node:fs");',
        `export default JSON.parse(fs.readFileSync(${JSON.stringify(file)}, "utf8"));`,
      ].join("\n");
    },
  };
}

// Two projects over the same files: the ones that leave nothing behind share
// workers and their imported modules (`isolate: false`, far fewer imports);
// the ones that mock, stub or fake get a fresh worker each, as before.
// vitest.isolation.ts says which is which, from each file's own text.
const { shared, isolated } = splitByIsolation(testFiles());

export default defineConfig({
  plugins: [appSources()],
  test: {
    environment: "node",
    setupFiles: ["./src/__tests__/setup.ts"],
    // CSS is skipped by default, which turns `import X from "./foo.css?raw"`
    // into "". The structural tests read stylesheets as text (`?raw` only — a
    // component's plain `import "./Foo.css"` stays unprocessed).
    css: { include: [/\.css\?raw$/] },
    // Many tests start with `await import("../components/…")`, which compiles
    // that component's whole module graph inside the test's own clock. On a
    // busy machine (the Python suite running beside it, a loaded CI runner)
    // that alone passed vitest's 5 s default: r5wSetup timed out importing
    // the sidebar, and passed in 3 s on its own. A test that really hangs
    // still fails, later.
    testTimeout: 20_000,
    // Worker threads, not child processes: starting a fresh worker for each
    // isolated file is the cost that repeats 560 times, and a thread starts
    // faster than a process (120 isolated files at 2 workers: ~38 s against
    // ~54 s). No test uses process.chdir or a native addon, the two things
    // threads cannot do. (vmThreads was tried: no faster, and a timing test
    // failed in its VM realm.)
    pool: "threads",
    // No `include` here: projects inherit this config and arrays are joined,
    // so a root include would put every file in both projects.
    projects: [
      { extends: true, test: { name: "shared", include: shared, isolate: false } },
      { extends: true, test: { name: "isolated", include: isolated, isolate: true } },
    ],
  },
});
