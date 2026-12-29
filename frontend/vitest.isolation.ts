/** Which page-test files may share a worker, and which must each get a fresh
 * one.
 *
 * vitest's default gives EVERY file its own worker with a fresh module graph
 * (`isolate: true`). Most of a page test's time was spent there: importing the
 * component tree and the app's sources again, once per file (800 files, about
 * three quarters of the run in imports). A file that leaves nothing behind can
 * share a worker and its already-imported modules with the next file
 * (`isolate: false`); a file that replaces a module, stubs a global, fakes the
 * clock or spies on a shared object must not, or the next file would see its
 * mocks.
 *
 * The rule is read from each file's own text on every run (vitest.config.ts),
 * so a test that starts mocking moves to the isolated set by itself: there is
 * no list to forget. A file can match on a word in a string or a comment
 * ("window"); that only costs it a worker of its own, never a wrong result.
 * ALSO_ISOLATED names the few files that match no pattern but still leave
 * state behind (found by running the shared set in shuffled orders); each
 * says why. Pure functions only: the config reads the files, and
 * src/__tests__/vitestIsolation.test.ts checks the rule. */

/** A pattern that marks a file as leaving state behind, and why. */
export const SHARED_STATE: ReadonlyArray<readonly [RegExp, string]> = [
  [/\bvi\s*\.\s*(mock|doMock|unmock|doUnmock|hoisted|resetModules|importMock|importActual)\b/, "replaces modules"],
  [/\bvi\s*\.\s*(stubGlobal|stubEnv|unstubAllGlobals|unstubAllEnvs)\b/, "stubs a global"],
  [/\bvi\s*\.\s*(useFakeTimers|setSystemTime|useRealTimers)\b/, "fakes the clock"],
  [/\bvi\s*\.\s*(spyOn|restoreAllMocks)\b/, "spies on a shared object"],
  [/\b(globalThis|window|document|navigator|localStorage|sessionStorage|location|self)\b/, "touches a global"],
  [/\b(defineProperty|setState|setQueryData|setPrototypeOf)\b/, "changes shared state"],
  // Module-level registries (the bars, keymaps, panes): a file that adds to,
  // resets or reads the whole of one sees what every earlier file in the
  // worker imported or registered.
  [/\b(_reset\w*|_clear\w*|register\w*|unregister\w*|barItems|allBarItems)\s*\(/, "uses a shared registry"],
];

/** Files no pattern catches that still must run alone: path under
 * frontend/ → why. Keep it short; prefer fixing the test. */
export const ALSO_ISOLATED: Readonly<Record<string, string>> = {};

/** *text* with its comments and the insides of its string literals blanked,
 * so "window" in a test's name or in a source snippet it looks for is not
 * taken for a use of the global. Rough on purpose: a quote inside a regex
 * literal can blank the rest of that one line (strings never span lines);
 * the shuffled runs of the shared set are the check behind it
 * (docs/development.md, "Shared and isolated workers"). */
export function codeOnly(text: string): string {
  // One left-to-right pass: whichever starts first (a comment or a string)
  // wins, so a "//" inside a string is never read as a comment.
  return text.replace(
    /\/\*[\s\S]*?\*\/|\/\/[^\n]*|'(?:\\.|[^'\\\n])*'|"(?:\\.|[^"\\\n])*"|`(?:\\.|[^`\\])*`/g,
    (m) => {
      if (m.startsWith("/")) return " ";
      // A template literal with ${...} holds code: keep it whole.
      if (m.startsWith("`") && m.includes("${")) return m;
      return '""';
    }
  );
}

/** Why *path* (under frontend/) must run in a worker of its own, or null when
 * it may share one. */
export function isolationReason(path: string, text: string): string | null {
  if (path in ALSO_ISOLATED) return ALSO_ISOLATED[path];
  const code = codeOnly(text);
  for (const [re, why] of SHARED_STATE) if (re.test(code)) return why;
  return null;
}

/** Split test files (path → text) into the ones that share workers and the
 * ones that each get a fresh worker. Both lists sorted. */
export function splitByIsolation(files: Record<string, string>): {
  shared: string[];
  isolated: string[];
} {
  const shared: string[] = [];
  const isolated: string[] = [];
  for (const path of Object.keys(files).sort()) {
    (isolationReason(path, files[path]) === null ? shared : isolated).push(path);
  }
  return { shared, isolated };
}
