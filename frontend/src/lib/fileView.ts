/** The file view's pure parts (components/files/FileView): the calls to the
 * server's workspace routes, a small line tokenizer for syntax colours, find
 * in the file, the window of lines a scroll position draws, and the lines a
 * diff changed. No dependency: a few regexes per colour family, per line, so
 * a 20,000-line file costs only the lines on screen. */

import { api } from "../api/client";

export interface FileDoc {
  path: string;
  text: string | null;
  lines: number;
  sha: string;
  size: number;
  lang: string;
  eol: string;
  binary: boolean;
  too_big: boolean;
}

export interface SearchHit {
  path: string;
  line: number;
  col: number;
  text: string;
}

export interface SearchDoc {
  hits: SearchHit[];
  files: string[];
  more: boolean;
  error: string;
}

export interface EditDone {
  path: string;
  sha: string;
  start: number;
  end: number;
  lines: number;
  told: string;
}

const inst = (title: string) => "/api/instances/" + encodeURIComponent(title);

export function fetchFile(title: string, path: string): Promise<FileDoc> {
  return api<FileDoc>(inst(title) + "/file?path=" + encodeURIComponent(path));
}

export function searchWorkspace(title: string, q: string, opts: { regex?: boolean; caseSensitive?: boolean } = {}): Promise<SearchDoc> {
  const p = new URLSearchParams({ q, regex: opts.regex ? "1" : "0", case: opts.caseSensitive ? "1" : "0" });
  return api<SearchDoc>(inst(title) + "/search?" + p.toString());
}

export function saveLines(title: string, path: string, start: number, end: number, text: string, sha: string): Promise<EditDone> {
  return api<EditDone>(inst(title) + "/file/edit", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ path, start, end, text, sha }),
  });
}

/** Open the file in the person's own editor at that line (POST /ide). */
export function openInEditor(title: string, path?: string, line?: number): Promise<unknown> {
  return api(inst(title) + "/ide", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(path ? { path, line: line || 1 } : {}),
  });
}

/** The text as lines, without their endings. A last newline ends the last
 * line (it starts no empty one); an empty text is no lines. */
export function splitLines(text: string): string[] {
  if (!text) return [];
  const lines = text.split(/\r?\n/);
  if (lines.length && lines[lines.length - 1] === "") lines.pop();
  return lines;
}

// ------------------------------------------------------------------------- //
// Syntax colours
// ------------------------------------------------------------------------- //

/** k keyword · s string · c comment · n number · "" plain */
export type Tone = "k" | "s" | "c" | "n" | "";
export interface Span {
  text: string;
  tone: Tone;
}

const KW: Record<string, string[]> = {
  python: ["def", "class", "return", "if", "elif", "else", "for", "while", "in", "not", "and", "or", "is", "import", "from", "as", "with", "try", "except", "finally", "raise", "yield", "lambda", "pass", "break", "continue", "async", "await", "None", "True", "False", "self", "global", "nonlocal"],
  js: ["const", "let", "var", "function", "return", "if", "else", "for", "while", "do", "switch", "case", "break", "continue", "new", "class", "extends", "import", "from", "export", "default", "async", "await", "try", "catch", "finally", "throw", "typeof", "instanceof", "in", "of", "null", "undefined", "true", "false", "this", "interface", "type", "enum", "implements", "public", "private", "readonly", "as"],
  c: ["func", "fn", "let", "mut", "pub", "struct", "enum", "impl", "trait", "match", "return", "if", "else", "for", "while", "loop", "break", "continue", "switch", "case", "default", "package", "import", "use", "mod", "type", "interface", "class", "public", "private", "protected", "static", "final", "void", "int", "char", "const", "var", "new", "null", "nil", "true", "false", "this", "self", "go", "defer", "chan", "select", "range", "namespace", "using", "include", "define"],
  ruby: ["def", "class", "module", "end", "if", "elsif", "else", "unless", "while", "do", "return", "require", "nil", "true", "false", "self", "yield", "begin", "rescue", "ensure"],
  shell: ["if", "then", "else", "elif", "fi", "for", "in", "do", "done", "while", "case", "esac", "function", "return", "export", "local", "echo", "set", "FROM", "RUN", "COPY", "CMD", "ENV", "WORKDIR"],
  sql: ["select", "from", "where", "join", "left", "right", "inner", "outer", "on", "group", "by", "order", "insert", "into", "values", "update", "set", "delete", "create", "table", "index", "and", "or", "not", "null", "as", "limit"],
  lua: ["local", "function", "end", "if", "then", "else", "elseif", "for", "in", "do", "while", "return", "nil", "true", "false", "not", "and", "or"],
  yaml: ["true", "false", "null", "yes", "no"],
  json: ["true", "false", "null"],
  conf: ["true", "false"],
  css: [],
  html: [],
  markdown: [],
};

const COMMENT: Record<string, RegExp | null> = {
  python: /#/,
  shell: /#/,
  ruby: /#/,
  yaml: /#/,
  conf: /[#;]/,
  js: /\/\//,
  c: /\/\//,
  css: null,
  sql: /--/,
  lua: /--/,
  json: null,
  html: null,
  markdown: null,
};

const kwSets = new Map<string, Set<string>>();
function kwSet(lang: string): Set<string> {
  let s = kwSets.get(lang);
  if (!s) {
    s = new Set(lang === "sql" ? KW.sql.flatMap((k) => [k, k.toUpperCase()]) : KW[lang] || []);
    kwSets.set(lang, s);
  }
  return s;
}

/** The longest line coloured; past it a line is drawn plain (a minified
 * bundle's one line must not stall the frame). */
export const TOKENIZE_MAX = 2000;

/** One line in coloured spans. Per line only (a string or comment that
 * spans lines is coloured on its first line): calm, cheap, never wrong
 * about the text itself, which is always drawn whole. Pure. */
export function tokenizeLine(line: string, lang: string): Span[] {
  if (!lang || !(lang in KW) || line.length > TOKENIZE_MAX || lang === "markdown") {
    if (lang === "markdown" && /^\s{0,3}#/.test(line)) return [{ text: line, tone: "k" }];
    return line ? [{ text: line, tone: "" }] : [];
  }
  const out: Span[] = [];
  const push = (text: string, tone: Tone) => {
    if (!text) return;
    const last = out[out.length - 1];
    if (last && last.tone === tone) last.text += text;
    else out.push({ text, tone });
  };
  const kws = kwSet(lang);
  const com = COMMENT[lang];
  const blockCom = lang === "css" || lang === "js" || lang === "c";
  let i = 0;
  const n = line.length;
  while (i < n) {
    const ch = line[i];
    const rest = line.slice(i);
    if (lang === "html" && rest.startsWith("<!--")) {
      push(rest, "c");
      break;
    }
    if (blockCom && rest.startsWith("/*")) {
      const end = rest.indexOf("*/", 2);
      const len = end < 0 ? rest.length : end + 2;
      push(rest.slice(0, len), "c");
      i += len;
      continue;
    }
    if (com) {
      const m = com.exec(rest);
      if (m && m.index === 0 && !(lang === "shell" && ch === "#" && i > 0 && /\S/.test(line[i - 1]))) {
        push(rest, "c");
        break;
      }
    }
    if (ch === '"' || ch === "'" || ch === "`") {
      let j = i + 1;
      while (j < n && line[j] !== ch) j += line[j] === "\\" ? 2 : 1;
      push(line.slice(i, Math.min(n, j + 1)), "s");
      i = Math.min(n, j + 1);
      continue;
    }
    if (/[0-9]/.test(ch) && (i === 0 || !/[A-Za-z_$]/.test(line[i - 1]))) {
      const m = /^(0x[0-9a-fA-F_]+|[0-9][0-9_]*(\.[0-9_]+)?([eE][-+]?[0-9]+)?)/.exec(rest);
      const len = m ? m[0].length : 1;
      push(rest.slice(0, len), "n");
      i += len;
      continue;
    }
    if (/[A-Za-z_$]/.test(ch)) {
      const m = /^[A-Za-z_$][A-Za-z0-9_$]*/.exec(rest)!;
      const w = m[0];
      push(w, kws.has(w) ? "k" : "");
      i += w.length;
      continue;
    }
    if (lang === "html" && ch === "<") {
      const m = /^<\/?[A-Za-z][A-Za-z0-9-]*/.exec(rest);
      if (m) {
        push(m[0], "k");
        i += m[0].length;
        continue;
      }
    }
    push(ch, "");
    i += 1;
  }
  return out;
}

// ------------------------------------------------------------------------- //
// Find in the file
// ------------------------------------------------------------------------- //

export interface Match {
  line: number; // 1-based
  start: number; // 0-based column
  end: number;
}

/** The most matches found in one file (the count says "5000+"). */
export const FIND_MAX = 5000;

/** Every place ``q`` is in ``lines``: plain text, any case unless
 * ``caseSensitive``; ``regex`` reads it as a pattern (an invalid one finds
 * nothing). Pure. */
export function findInLines(lines: string[], q: string, opts: { caseSensitive?: boolean; regex?: boolean } = {}): Match[] {
  if (!q) return [];
  let re: RegExp;
  try {
    re = new RegExp(opts.regex ? q : q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"), opts.caseSensitive ? "g" : "gi");
  } catch {
    return [];
  }
  const out: Match[] = [];
  for (let i = 0; i < lines.length; i++) {
    const text = lines[i];
    re.lastIndex = 0;
    let m: RegExpExecArray | null;
    while ((m = re.exec(text))) {
      if (m[0].length === 0) {
        re.lastIndex++;
        continue;
      }
      out.push({ line: i + 1, start: m.index, end: m.index + m[0].length });
      if (out.length >= FIND_MAX) return out;
    }
  }
  return out;
}

/** The match to go to from ``line`` (1-based) going ``dir``: the first one at
 * or after it forwards, the last one before it backwards, wrapping. Pure. */
export function nextMatch(matches: Match[], current: number, dir: 1 | -1): number {
  if (!matches.length) return -1;
  if (current < 0) return dir > 0 ? 0 : matches.length - 1;
  return (current + dir + matches.length) % matches.length;
}

// ------------------------------------------------------------------------- //
// The lines a scroll position draws
// ------------------------------------------------------------------------- //

/** One line's height in the file view (12 px mono, 1.5). */
export const LINE_PX = 18;
/** Lines drawn past each edge of the view. */
export const OVERSCAN = 30;

/** ``[first, last)`` (0-based) of the lines to draw for a scroll position:
 * the visible ones and :data:`OVERSCAN` either side. Pure. */
export function lineWindow(scrollTop: number, viewHeight: number, total: number, lineH = LINE_PX, overscan = OVERSCAN): [number, number] {
  const first = Math.max(0, Math.floor(scrollTop / lineH) - overscan);
  const last = Math.min(total, Math.ceil((scrollTop + Math.max(viewHeight, lineH)) / lineH) + overscan);
  return [first, Math.max(first, last)];
}

/** The scrollTop that puts ``line`` (1-based) a third of the way down. Pure. */
export function scrollFor(line: number, viewHeight: number, lineH = LINE_PX): number {
  return Math.max(0, (line - 1) * lineH - Math.floor(viewHeight / 3));
}

// ------------------------------------------------------------------------- //
// What the session changed in this file
// ------------------------------------------------------------------------- //

/** New-side line numbers a unified diff of ONE file adds or changes (the
 * file view's gutter marks them). Pure. */
export function changedLines(diff: string): Set<number> {
  const out = new Set<number>();
  let n = 0;
  let inHunk = false;
  for (const l of diff.split("\n")) {
    const h = /^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@/.exec(l);
    if (h) {
      n = parseInt(h[1], 10);
      inHunk = true;
      continue;
    }
    if (!inHunk) continue;
    if (l.startsWith("+") && !l.startsWith("+++")) out.add(n++);
    else if (l.startsWith("-") && !l.startsWith("---")) continue;
    else if (l.startsWith("\\")) continue;
    else n++;
  }
  return out;
}

/** The first changed line, or 1. Pure. */
export function firstChanged(changed: Set<number>): number {
  let best = 0;
  for (const n of changed) if (!best || n < best) best = n;
  return best || 1;
}

/** Where a file view goes as its text or its changed lines arrive: the
 * asked line, else the first changed line, but only while the view has
 * not been placed yet; 0 = stay where it is. The changed lines are a second
 * answer and may come after the text has drawn at the asked line (a busy
 * machine, a big new file): counted again, they pulled the view from line
 * 19,999 back to line 1, and from where a person was reading when the file
 * reloaded after an edit. */
export function openAt(asked: number | null, placed: boolean, changed: Set<number>): number {
  if (asked) return asked;
  if (placed || !changed.size) return 0;
  return firstChanged(changed);
}

/** A selection of lines as the edit box shows it: "line 4" / "lines 4–9". */
export function linesWord(a: number, b: number): string {
  return a === b ? "line " + a : "lines " + a + "–" + b;
}
