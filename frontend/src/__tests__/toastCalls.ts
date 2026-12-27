/** Every toast call in a source text, read without running it: for the test
 * that a toast saying something failed, was refused or did nothing says it
 * with its kind (toastWords.test.ts). A small lexer, not a parser: it skips
 * comments, strings, template literals and regex literals, so a "toast(" in
 * prose is not a call and a quote inside a regex does not open a string. */

export interface ToastCall {
  /** 1-based line of the call's name. */
  line: number;
  /** The callee as written: toast, say or ctx.toast. */
  callee: string;
  /** The arguments' source text, split at the top-level commas. */
  args: string[];
}

const CALLEE = /(?<![\w$.])(toast|say|ctx\.toast)\s*\($/;

/** Where the string, template or regex literal starting at `i` ends (the
 * index after its closing mark). */
function skipQuoted(src: string, i: number): number {
  const q = src[i];
  let j = i + 1;
  let depth = 0;
  while (j < src.length) {
    const c = src[j];
    if (c === "\\") {
      j += 2;
      continue;
    }
    if (q === "`" && c === "$" && src[j + 1] === "{") {
      // ${ … } inside a template: code, with its own strings.
      j = skipCode(src, j + 2, "}");
      continue;
    }
    if (q === "/" && c === "[") depth = 1;
    else if (q === "/" && c === "]") depth = 0;
    else if (c === q && !depth) return j + 1;
    else if (c === "\n" && q !== "`") return j; // an unclosed line: stop there
    j++;
  }
  return j;
}

/** Whether a `/` at `i` starts a regex literal (not a division): the last
 * thing before it is an operator, a bracket or a keyword. */
function startsRegex(src: string, i: number): boolean {
  let k = i - 1;
  while (k >= 0 && /\s/.test(src[k])) k--;
  if (k < 0) return true;
  if ("(,=:[!&|?{};+-*%<>~^".includes(src[k])) return true;
  return /\b(return|typeof|case|in|of|delete|void|throw|new)$/.test(src.slice(Math.max(0, k - 8), k + 1));
}

/** Walk code from `i` to the closing `end` mark at depth 0 (the index after
 * it), skipping comments and literals. */
function skipCode(src: string, i: number, end: string): number {
  let depth = 0;
  let j = i;
  while (j < src.length) {
    const c = src[j];
    if (c === "/" && src[j + 1] === "/") {
      const nl = src.indexOf("\n", j);
      j = nl < 0 ? src.length : nl;
      continue;
    }
    if (c === "/" && src[j + 1] === "*") {
      const close = src.indexOf("*/", j + 2);
      j = close < 0 ? src.length : close + 2;
      continue;
    }
    if (c === '"' || c === "'" || c === "`" || (c === "/" && startsRegex(src, j))) {
      j = skipQuoted(src, j);
      continue;
    }
    if ("([{".includes(c)) depth++;
    else if (")]}".includes(c)) {
      if (depth === 0 && c === end) return j + 1;
      depth--;
    }
    j++;
  }
  return j;
}

/** The arguments of the call whose `(` is at `open`. */
function argsAt(src: string, open: number): string[] {
  const close = skipCode(src, open + 1, ")");
  const body = src.slice(open + 1, close - 1);
  const out: string[] = [];
  let depth = 0;
  let from = 0;
  let j = 0;
  while (j < body.length) {
    const c = body[j];
    if (c === "/" && (body[j + 1] === "/" || body[j + 1] === "*")) {
      j = skipCode(body + "\n)", j, ")") - 1; // a comment: to its end
      continue;
    }
    if (c === '"' || c === "'" || c === "`" || (c === "/" && startsRegex(body, j))) {
      j = skipQuoted(body, j);
      continue;
    }
    if ("([{".includes(c)) depth++;
    else if (")]}".includes(c)) depth--;
    else if (c === "," && depth === 0) {
      out.push(body.slice(from, j).trim());
      from = j + 1;
    }
    j++;
  }
  const last = body.slice(from).trim();
  if (last) out.push(last);
  return out;
}

/** Every toast call in `src`, in order. */
export function toastCalls(src: string): ToastCall[] {
  const out: ToastCall[] = [];
  let line = 1;
  let j = 0;
  while (j < src.length) {
    const c = src[j];
    if (c === "\n") {
      line++;
      j++;
      continue;
    }
    let next = -1;
    if (c === "/" && src[j + 1] === "/") next = src.indexOf("\n", j);
    else if (c === "/" && src[j + 1] === "*") {
      const close = src.indexOf("*/", j + 2);
      next = close < 0 ? src.length : close + 2;
    } else if (c === '"' || c === "'" || c === "`" || (c === "/" && startsRegex(src, j))) next = skipQuoted(src, j);
    if (next >= 0) {
      if (next < 0) next = src.length;
      for (let k = j; k < next; k++) if (src[k] === "\n") line++;
      j = Math.max(next, j + 1);
      continue;
    }
    if (c === "(") {
      const m = CALLEE.exec(src.slice(Math.max(0, j - 12), j + 1));
      if (m && !/function\s+$/.test(src.slice(Math.max(0, j - 30), j - m[1].length))) {
        out.push({ line, callee: m[1], args: argsAt(src, j) });
      }
    }
    j++;
  }
  return out;
}

/** The text of the string and template literals in `arg`, joined (what the
 * toast will say, as far as the source shows it). */
export function literalText(arg: string): string {
  const parts: string[] = [];
  const re = /"((?:[^"\\\n]|\\.)*)"|'((?:[^'\\\n]|\\.)*)'|`((?:[^`\\]|\\.)*)`/g;
  let m: RegExpExecArray | null;
  while ((m = re.exec(arg))) parts.push(m[1] ?? m[2] ?? m[3] ?? "");
  return parts.join(" ");
}
