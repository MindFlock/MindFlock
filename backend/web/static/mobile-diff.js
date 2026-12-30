/* The phone's diff, one file at a time (mobile.js draws it under the Diff
 * tab). The pure half: a unified diff read into its files, each with its
 * added and removed counts and its lines, and the steps between files.
 *
 * Same endpoint and colours as before (GET /api/instances/<t>/diff; "@@"
 * a hunk, "+" added, "-" removed). The header lines git writes that a phone
 * has no room for go: the file's name in the head already says all of them.
 * Lines are text only: mobile.js puts each in with textContent.
 */
var MindFlockDiff = (function () {
  "use strict";

  // A file shows at most this many lines; past it, a note says to read the
  // rest on the computer.
  var MAX_LINES = 4000;
  var NOISE = /^(index |--- |\+\+\+ |new file mode|deleted file mode|old mode|new mode|similarity index|dissimilarity index|rename |copy )/;

  function lineClass(line) {
    if (line.indexOf("@@") === 0) return "hunk";
    var c = line.charAt(0);
    return c === "+" ? "add" : c === "-" ? "del" : "";
  }

  // "diff --git a/x b/y" → "y" (a rename shows where it went).
  function pathOf(head) {
    var m = / b\/(.+)$/.exec(head);
    return m ? m[1] : head.slice(11);
  }

  // A unified diff → [{path, added, removed, lines: [{cls, text}], more}].
  // `more`: lines past MAX_LINES, not kept.
  function parse(content) {
    var files = [];
    var cur = null;
    var lines = String(content || "").split("\n");
    if (lines.length && lines[lines.length - 1] === "") lines.pop();
    for (var i = 0; i < lines.length; i++) {
      var line = lines[i];
      if (line.indexOf("diff --git ") === 0) {
        cur = { path: pathOf(line), added: 0, removed: 0, lines: [], more: 0 };
        files.push(cur);
        continue;
      }
      // A file the change deletes has no whole text to read.
      if (cur && (line.indexOf("deleted file mode") === 0 || line === "+++ /dev/null")) cur.deleted = true;
      if (NOISE.test(line)) continue;
      if (!cur) {
        cur = { path: "", added: 0, removed: 0, lines: [], more: 0 };
        files.push(cur);
      }
      var cls = lineClass(line);
      if (cls === "add") cur.added++;
      else if (cls === "del") cur.removed++;
      if (cur.lines.length >= MAX_LINES) { cur.more++; continue; }
      // An empty context line still needs a box, hence the space.
      cur.lines.push({ cls: cls, text: line || " " });
    }
    return files;
  }

  // The file `d` steps from `at` among `n`, held at the ends.
  function step(at, n, d) {
    if (!n) return 0;
    return Math.max(0, Math.min(n - 1, (at || 0) + d));
  }

  // After a reload: the file the person was reading, by its path, else the
  // same place in the list.
  function keep(files, path, at) {
    for (var i = 0; i < files.length; i++) if (files[i].path === path) return i;
    return step(at, files.length, 0);
  }

  // "2 of 5"; one file says nothing.
  function counter(at, n) {
    return n > 1 ? (at + 1) + " of " + n : "";
  }

  // The last part of a path, for the head; the whole path is its title.
  function baseName(path) {
    var p = String(path || "");
    var i = p.lastIndexOf("/");
    return i >= 0 ? p.slice(i + 1) : p;
  }

  // Where a file's first change starts in the file as it is now ("@@ -a,b
  // +c,d @@" → c): the whole file opens there. 1 without a hunk.
  function firstLine(file) {
    var lines = (file && file.lines) || [];
    for (var i = 0; i < lines.length; i++) {
      if (lines[i].cls !== "hunk") continue;
      var m = /\+(\d+)/.exec(lines[i].text);
      return m ? Math.max(1, +m[1]) : 1;
    }
    return 1;
  }

  return {
    MAX_LINES: MAX_LINES,
    firstLine: firstLine,
    parse: parse,
    step: step,
    keep: keep,
    counter: counter,
    baseName: baseName,
  };
})();

if (typeof window !== "undefined") window.MindFlockDiff = MindFlockDiff;
if (typeof module !== "undefined" && module.exports) module.exports = MindFlockDiff;
