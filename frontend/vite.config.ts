import { defineConfig, type Plugin } from "vite";
import react from "@vitejs/plugin-react";

// Builds straight into the Python package's static dir with STABLE names:
// the served URLs (/app.js, /style.css, /) are a contract — the backend's
// cache middleware pattern-matches them and the test suite asserts on their
// content. Minification stays off: this is a localhost tool, gzip does the
// wire-size work, and readable output keeps the bundle debuggable and lets
// backend tests assert on real string literals.
/** CSS comments are notes for us, like the JSDoc the JS output drops
 * (`comments: { jsdoc: false }` below): style.css ships without them, still
 * unminified and readable, every rule as written. A legal comment (`/*! …`)
 * stays, and quoted strings are stepped over so a "/*" inside one is never
 * taken for a comment. (T-122: style.css 1.45 MB → 1.03 MB, under 0.24's
 * 1.26 MB; docs/qa/1.0-performance.md.) */
const CSS_COMMENT = /("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|\/\*(?!!)[\s\S]*?\*\//g;
export function stripCssComments(css: string): string {
  return css
    .replace(CSS_COMMENT, (_m, quoted?: string) => quoted ?? "")
    .replace(/\n\s*\n+/g, "\n")
    .replace(/^\s*\n/, "");
}
function cssWithoutComments(): Plugin {
  return {
    name: "mf-css-without-comments",
    apply: "build",
    // After Vite's own CSS step, which emits style.css in its generateBundle.
    enforce: "post",
    generateBundle(_options, bundle) {
      for (const file of Object.values(bundle)) {
        if (file.type !== "asset" || !file.fileName.endsWith(".css")) continue;
        const text = typeof file.source === "string" ? file.source : new TextDecoder().decode(file.source);
        file.source = stripCssComments(text);
      }
    },
  };
}

export default defineConfig({
  plugins: [react(), cssWithoutComments()],
  build: {
    outDir: "../backend/web/static",
    emptyOutDir: false, // static/ also holds core/, addons/, vendor/, theme.css…
    // 'hidden' still emits app.js.map for local debugging (it's gitignored),
    // but omits the //# sourceMappingURL comment so the committed bundle has no
    // dangling reference to a map that isn't shipped.
    minify: false,
    sourcemap: "hidden",
    cssCodeSplit: false,
    rollupOptions: {
      // Rolldown inlines cross-module consts by default, which erases the named
      // constant a reader (and the backend's bundle assertions) look for:
      // `EMERGE_MS` stops existing and only a bare `2e4` remains. Same reason
      // minification is off above — this bundle is meant to stay readable.
      optimization: { inlineConst: false },
      output: {
        // Vite 8 bundles with Rolldown, which preserves JSDoc blocks that
        // Rollup+esbuild used to drop. Our source comments are long and frank;
        // shipping them verbatim would both bloat the bundle and publish notes
        // meant for us. Legal comments stay (dependency licences must survive)
        // and so do annotations (@__PURE__, @vite-ignore); only JSDoc goes.
        // Plain // and /* */ comments are stripped by Rolldown either way.
        comments: { legal: true, annotation: true, jsdoc: false },
        entryFileNames: "app.js",
        chunkFileNames: "js/chunks/[name].js",
        assetFileNames: (info) =>
          info.names?.some((n) => n.endsWith(".css")) ? "style.css" : "assets/[name][extname]",
      },
    },
  },
  // The Code Tree's layout search runs in a module Web Worker
  // (lib/codetree/layout.worker.ts), and the desktop mic's capture in an
  // AudioWorklet (lib/voiceCapture.worklet.ts, imported `?worker&url`). Each
  // ships as one more stable, unminified file next to app.js, served by the
  // same static mount.
  worker: {
    format: "es",
    rollupOptions: {
      output: {
        entryFileNames: (chunk) =>
          chunk.facadeModuleId?.includes("voiceCapture.worklet") ? "voice-capture-worklet.js" : "codetree-worker.js",
        chunkFileNames: "js/chunks/[name].js",
        comments: { legal: true, annotation: true, jsdoc: false },
      },
    },
  },
  server: {
    port: 5173,
    proxy: Object.fromEntries(
      [
        "/api",
        "/core",
        "/addons",
        // Extension frontends (Addon API v3): built-in ones under static/, user
        // ones mounted per directory by register_addons — both server-served.
        "/extensions",
        "/vendor",
        "/theme.css",
        "/mobile.css",
        "/m",
        "/favicon.png",
        "/logo.png",
        "/bird.png",
        "/apple-touch-icon.png",
      ].map((p) => [
        p,
        { target: "http://127.0.0.1:8765", changeOrigin: true, ws: true },
      ])
    ),
  },
});
