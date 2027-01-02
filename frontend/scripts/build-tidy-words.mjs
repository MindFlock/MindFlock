// Builds backend/web/static/mobile-tidy-words.js from
// src/components/tidy/tidyPhone.ts: Left over's words for the phone page
// (window.MindFlockTidyWords), with vite's own bundler.
// `--stdout` prints the file instead (tests/unit/test_mobile_leftovers.py
// compares it with the committed one).
import { writeFileSync } from "node:fs";
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";

// Paths from this file, wherever it is run from.
const FRONT = fileURLToPath(new URL("..", import.meta.url));
const OUT = fileURLToPath(new URL("../../backend/web/static/mobile-tidy-words.js", import.meta.url));

// rolldown comes with vite (node_modules/vite/node_modules/rolldown).
const require = createRequire(import.meta.url);
const { rolldown } = createRequire(require.resolve("vite/package.json"))("rolldown");

const BANNER = `/* MindFlock Left over words — the phone page's twin of
 * frontend/src/components/tidy/tidyPhone.ts (GENERATED from it: in frontend/,
 * node scripts/build-tidy-words.mjs; do not edit here).
 * window.MindFlockTidyWords: heldLine, emptyBody, emptiedLine, putBackLine,
 * othersText, startHere, START_HERE, HELD_EMPTY, seenOf, humanSize, relTime — the
 * desktop's own words for backend/web/static/mobile-leftovers.js. */`;

const bundle = await rolldown({ input: FRONT + "src/components/tidy/tidyPhone.ts", cwd: FRONT, logLevel: "silent" });
const { output } = await bundle.generate({ format: "iife", name: "MindFlockTidyWords", banner: BANNER });
const code = output[0].code;
if (process.argv.includes("--stdout")) process.stdout.write(code);
else writeFileSync(OUT, code);
