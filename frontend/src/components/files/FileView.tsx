/** The file view (the Diff tab's, opened from a diff's file name or line, a
 * check card's file, a review thread): one file of the session's workspace,
 * read calmly. Syntax colours, the lines this session changed marked in the
 * gutter, find in the file (Ctrl+F), go to a line (Ctrl+G), find across the
 * workspace (Ctrl+Shift+F), and a small hand edit: pick a line (Shift+click
 * for several), Edit, Save. The edit lands in the worktree, the diff shows it
 * within a second, and the agent is told in one line with its next prompt.
 * "Open in my editor" opens the same file at the same line in the person's
 * own editor. Not an editor: one file at a time, no tabs, nothing to
 * install.
 *
 * Only the lines near the view are drawn (lib/fileView lineWindow), so a
 * 20,000-line file opens and scrolls like a short one. `readOnly` (the
 * phone's rule) hides Edit. */

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import type { KeyboardEvent as ReactKeyboardEvent, ReactNode } from "react";
import { ApiError, instApi } from "../../api/client";
import { toast } from "../../lib/toast";
import {
  changedLines,
  fetchFile,
  findInLines,
  FIND_MAX,
  openAt,
  lineWindow,
  LINE_PX,
  linesWord,
  nextMatch,
  openInEditor,
  saveLines,
  scrollFor,
  searchWorkspace,
  splitLines,
  tokenizeLine,
  type FileDoc,
  type Match,
  type SearchDoc,
} from "../../lib/fileView";
import "./FileView.css";

export interface FileViewProps {
  title: string;
  path: string;
  /** The line to open at (1-based); none: the first changed line. */
  line?: number;
  /** Changes the open line again when it moves (a second "open at"). */
  seq?: number;
  onClose(): void;
  /** A hand edit is in the file: whoever shows its diff loads it again
   * (the Diff tab, so ← Changes shows the edit at once). */
  onSaved?(): void;
  /** Opens another file of the workspace (a workspace search hit). */
  onOpen(path: string, line?: number): void;
  readOnly?: boolean;
  /** The Diff tab's base, for the changed-line marks. */
  base?: string;
}

function errText(err: unknown): string {
  return err instanceof Error ? err.message : String(err || "failed");
}

export function FileView(p: FileViewProps) {
  const { title, path } = p;
  const [doc, setDoc] = useState<FileDoc | null>(null);
  const [error, setError] = useState("");
  const [changed, setChanged] = useState<Set<number>>(new Set());
  const [sel, setSel] = useState<[number, number] | null>(null);
  const [findQ, setFindQ] = useState("");
  const [findOn, setFindOn] = useState(false);
  const [cur, setCur] = useState(-1);
  const [gotoOn, setGotoOn] = useState(false);
  const [gotoQ, setGotoQ] = useState("");
  const [wsQ, setWsQ] = useState("");
  const [wsOn, setWsOn] = useState(false);
  const [ws, setWs] = useState<SearchDoc | null>(null);
  const [wsBusy, setWsBusy] = useState(false);
  const [editing, setEditing] = useState<{ start: number; end: number; text: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [stale, setStale] = useState(false);
  const [scrollTop, setScrollTop] = useState(0);
  const [viewH, setViewH] = useState(600);
  const bodyRef = useRef<HTMLDivElement | null>(null);
  const findRef = useRef<HTMLInputElement | null>(null);
  const gotoRef = useRef<HTMLInputElement | null>(null);
  const wsRef = useRef<HTMLInputElement | null>(null);
  const pendingLine = useRef<number | null>(p.line || null);
  // Placed at its asked or first changed line once (lib/fileView openAt): a
  // later answer, or a reload after an edit, never moves the view again.
  const placed = useRef(false);

  const load = useCallback(async () => {
    setError("");
    try {
      const d = await fetchFile(title, path);
      setDoc(d);
      setStale(false);
    } catch (err) {
      setError(errText(err));
    }
    try {
      const fd = await instApi<{ content?: string }>(
        title,
        `/file-diff?path=${encodeURIComponent(path)}&base=${p.base || "fork"}`
      );
      setChanged(changedLines(fd.content || ""));
    } catch {
      setChanged(new Set());
    }
  }, [title, path, p.base]);

  useEffect(() => {
    setDoc(null);
    setSel(null);
    setEditing(null);
    pendingLine.current = p.line || null;
    placed.current = false;
    void load();
  }, [load]); // eslint-disable-line react-hooks/exhaustive-deps

  // A second "open at" on the same file (a review thread, a search hit).
  useEffect(() => {
    if (p.line) {
      pendingLine.current = p.line;
      setSel([p.line, p.line]);
      jumpTo(p.line);
    }
  }, [p.seq]); // eslint-disable-line react-hooks/exhaustive-deps

  const lines = useMemo(() => splitLines(doc?.text || ""), [doc?.text]);
  const matches: Match[] = useMemo(() => (findOn ? findInLines(lines, findQ) : []), [findOn, lines, findQ]);

  const jumpTo = useCallback(
    (line: number) => {
      const el = bodyRef.current;
      if (!el) return;
      el.scrollTop = scrollFor(line, el.clientHeight || viewH);
      setScrollTop(el.scrollTop);
    },
    [viewH]
  );

  // The first paint: the asked line, else the first changed one.
  useLayoutEffect(() => {
    if (!doc || doc.text == null) return;
    const el = bodyRef.current;
    if (el) setViewH(el.clientHeight || 600);
    const target = openAt(pendingLine.current, placed.current, changed);
    if (target) {
      if (pendingLine.current) setSel([target, target]);
      jumpTo(target);
      placed.current = true;
      if (pendingLine.current) pendingLine.current = null;
    }
  }, [doc, changed]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    const el = bodyRef.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(() => setViewH(el.clientHeight || 600));
    ro.observe(el);
    return () => ro.disconnect();
  }, [doc]);

  const [first, last] = lineWindow(scrollTop, viewH, lines.length);

  const goMatch = (dir: 1 | -1) => {
    const i = nextMatch(matches, cur, dir);
    if (i < 0) return;
    setCur(i);
    jumpTo(matches[i].line);
  };

  const openFind = () => {
    setFindOn(true);
    setTimeout(() => findRef.current?.select(), 0);
  };
  const openGoto = () => {
    setGotoOn(true);
    setTimeout(() => gotoRef.current?.select(), 0);
  };
  const openWs = () => {
    setWsOn(true);
    setTimeout(() => wsRef.current?.select(), 0);
  };

  const onKey = (e: ReactKeyboardEvent) => {
    const mod = e.metaKey || e.ctrlKey;
    if (mod && e.shiftKey && e.key.toLowerCase() === "f") {
      e.preventDefault();
      e.stopPropagation();
      openWs();
    } else if (mod && e.key.toLowerCase() === "f") {
      e.preventDefault();
      e.stopPropagation();
      openFind();
    } else if (mod && e.key.toLowerCase() === "g") {
      e.preventDefault();
      e.stopPropagation();
      openGoto();
    } else if (e.key === "Escape") {
      if (editing) setEditing(null);
      else if (wsOn) setWsOn(false);
      else if (findOn) setFindOn(false);
      else if (gotoOn) setGotoOn(false);
      else return;
      e.stopPropagation();
    }
  };

  const runWs = async (q: string) => {
    setWsBusy(true);
    try {
      setWs(await searchWorkspace(title, q));
    } catch (err) {
      setWs({ hits: [], files: [], more: false, error: errText(err) });
    } finally {
      setWsBusy(false);
    }
  };

  const pick = (n: number, shift: boolean) => {
    if (shift && sel) setSel([Math.min(sel[0], n), Math.max(sel[1], n)]);
    else setSel(sel && sel[0] === n && sel[1] === n ? null : [n, n]);
  };

  const startEdit = () => {
    if (!sel || !doc) return;
    setEditing({ start: sel[0], end: sel[1], text: lines.slice(sel[0] - 1, sel[1]).join("\n") });
  };

  const save = async () => {
    if (!editing || !doc) return;
    setSaving(true);
    try {
      const done = await saveLines(title, path, editing.start, editing.end, editing.text, doc.sha);
      setEditing(null);
      setSel(done.end >= done.start ? [done.start, done.end] : null);
      p.onSaved?.();
      toast("Saved " + linesWord(done.start, Math.max(done.start, done.end)) + ". The agent is told with its next prompt.");
      await load();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) setStale(true);
      else toast(errText(err), { error: true });
    } finally {
      setSaving(false);
    }
  };

  const editor = async () => {
    try {
      await openInEditor(title, path, sel ? sel[0] : first + 1);
    } catch (err) {
      toast(errText(err), { error: true });
    }
  };

  const curMatch = cur >= 0 ? matches[cur] : null;

  return (
    <div className="fv" onKeyDown={onKey} tabIndex={-1} data-path={path}>
      <div className="fv-bar">
        <button type="button" className="btn btn-secondary btn-sm fv-back" onClick={p.onClose} title="Back to the changes">
          ← Changes
        </button>
        <span className="fv-path" title={path}>
          {path}
        </span>
        {doc && doc.text != null && <span className="fv-count muted">{lines.length.toLocaleString()} lines</span>}
        <span className="fv-gap" />
        <button type="button" className="btn btn-secondary btn-sm fv-find-btn" onClick={openFind} title="Find in this file (Ctrl+F)">
          Find
        </button>
        <button type="button" className="btn btn-secondary btn-sm fv-goto-btn" onClick={openGoto} title="Go to a line (Ctrl+G)">
          Line
        </button>
        <button type="button" className="btn btn-secondary btn-sm fv-ws-btn" onClick={openWs} title="Find across the workspace (Ctrl+Shift+F)">
          Search files
        </button>
        <button type="button" className="btn btn-secondary btn-sm fv-editor" onClick={() => void editor()} title="Open this file at this line in your own editor">
          Open in my editor
        </button>
      </div>

      {(findOn || gotoOn || wsOn) && (
        <div className="fv-tools">
          {findOn && (
            <span className="fv-tool">
              <input
                ref={findRef}
                className="fv-find"
                aria-label="Find in this file"
                placeholder="Find in this file"
                value={findQ}
                onChange={(e) => {
                  setFindQ(e.target.value);
                  setCur(-1);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    goMatch(e.shiftKey ? -1 : 1);
                  }
                }}
              />
              <span className="fv-matches muted" aria-live="polite">
                {findQ ? (matches.length ? (cur >= 0 ? cur + 1 + " of " : "") + matches.length + (matches.length >= FIND_MAX ? "+" : "") : "none") : ""}
              </span>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => goMatch(-1)} aria-label="Previous match">
                ↑
              </button>
              <button type="button" className="btn btn-secondary btn-sm" onClick={() => goMatch(1)} aria-label="Next match">
                ↓
              </button>
            </span>
          )}
          {gotoOn && (
            <span className="fv-tool">
              <input
                ref={gotoRef}
                className="fv-goto"
                aria-label="Go to line"
                placeholder={"Line (1–" + lines.length + ")"}
                inputMode="numeric"
                value={gotoQ}
                onChange={(e) => setGotoQ(e.target.value.replace(/[^0-9]/g, ""))}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    const n = Math.min(Math.max(1, parseInt(gotoQ || "1", 10)), Math.max(1, lines.length));
                    setSel([n, n]);
                    jumpTo(n);
                  }
                }}
              />
            </span>
          )}
          {wsOn && (
            <span className="fv-tool fv-tool-grow">
              <input
                ref={wsRef}
                className="fv-ws"
                aria-label="Find across the workspace"
                placeholder="Find across the workspace, then Enter"
                value={wsQ}
                onChange={(e) => setWsQ(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    void runWs(wsQ);
                  }
                }}
              />
              {wsBusy && <span className="muted">Searching…</span>}
            </span>
          )}
        </div>
      )}

      {wsOn && ws && (
        <div className="fv-results" aria-label="Workspace search results">
          {ws.error && <p className="fv-note">{ws.error}</p>}
          {!ws.error && !ws.hits.length && !ws.files.length && <p className="fv-note muted">Nothing found.</p>}
          {ws.files.length > 0 && (
            <div className="fv-res-group">
              <div className="fv-res-file muted">Files named like it</div>
              {ws.files.map((f) => (
                <button key={"f:" + f} type="button" className="fv-hit" onClick={() => (setWsOn(false), p.onOpen(f))}>
                  <code>{f}</code>
                </button>
              ))}
            </div>
          )}
          {groupHits(ws).map(([file, hits]) => (
            <div key={file} className="fv-res-group">
              <div className="fv-res-file">
                <code>{file}</code> <span className="muted">{hits.length}</span>
              </div>
              {hits.map((h) => (
                <button
                  key={file + ":" + h.line + ":" + h.col}
                  type="button"
                  className="fv-hit"
                  data-hit={file + ":" + h.line}
                  onClick={() => (setWsOn(false), p.onOpen(h.path, h.line))}
                >
                  <span className="fv-hit-ln muted">{h.line}</span>
                  <span className="fv-hit-text">{h.text}</span>
                </button>
              ))}
            </div>
          ))}
          {ws.more && <p className="fv-note muted">More found than shown: make the search longer.</p>}
        </div>
      )}

      {stale && (
        <div className="fv-stale" role="alert">
          The file changed since you opened it (the agent may have written it), so nothing was saved.
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => void load()}>
            Reload
          </button>
        </div>
      )}

      {sel && !editing && !p.readOnly && doc?.text != null && (
        <div className="fv-selbar">
          <span className="muted">{linesWord(sel[0], sel[1])}</span>
          <button type="button" className="btn btn-secondary btn-sm fv-edit" onClick={startEdit}>
            Edit {sel[0] === sel[1] ? "line" : "lines"}
          </button>
        </div>
      )}

      {editing && (
        <div className="fv-editbox">
          <div className="fv-edit-head muted">
            Editing {path} {linesWord(editing.start, editing.end)} · the agent is told with its next prompt
          </div>
          <textarea
            className="fv-edit-text"
            aria-label={"New text for " + linesWord(editing.start, editing.end)}
            value={editing.text}
            rows={Math.min(12, Math.max(2, editing.text.split("\n").length + 1))}
            autoFocus
            spellCheck={false}
            onChange={(e) => setEditing({ ...editing, text: e.target.value })}
            onKeyDown={(e) => {
              if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
                e.preventDefault();
                void save();
              }
            }}
          />
          <div className="fv-edit-acts">
            <button type="button" className="btn-primary btn-sm fv-save" disabled={saving} onClick={() => void save()}>
              {saving ? "Saving…" : "Save"}
            </button>
            <button type="button" className="btn btn-secondary btn-sm" onClick={() => setEditing(null)}>
              Cancel
            </button>
          </div>
        </div>
      )}

      {error ? (
        <div className="fv-note" role="alert">
          Couldn't open {path}: {error}
        </div>
      ) : !doc ? (
        <div className="fv-note muted">Opening {path}…</div>
      ) : doc.text == null ? (
        <div className="fv-note">
          {doc.binary ? "This is not a text file." : "This file is too big to show here."}{" "}
          <button type="button" className="linklike" onClick={() => void editor()}>
            Open it in your editor
          </button>
        </div>
      ) : (
        <div
          className="fv-body"
          ref={bodyRef}
          onScroll={(e) => setScrollTop((e.target as HTMLElement).scrollTop)}
          role="region"
          aria-label={"The text of " + path}
        >
          <div className="fv-space" style={{ height: lines.length * LINE_PX }}>
            <div className="fv-win" style={{ transform: `translateY(${first * LINE_PX}px)` }}>
              {lines.slice(first, last).map((text, k) => {
                const n = first + k + 1;
                const picked = !!sel && n >= sel[0] && n <= sel[1];
                return (
                  <div
                    key={n}
                    className={"fv-line" + (picked ? " is-sel" : "") + (changed.has(n) ? " is-changed" : "")}
                    data-line={n}
                  >
                    <button
                      type="button"
                      className="fv-ln"
                      tabIndex={-1}
                      title={p.readOnly ? "Line " + n : "Pick line " + n + " (Shift+click for several)"}
                      onClick={(e) => pick(n, e.shiftKey)}
                    >
                      {n}
                    </button>
                    <span className="fv-code">
                      <Code text={text} lang={doc.lang} line={n} matches={findOn ? matches : null} cur={curMatch} />
                    </span>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function groupHits(ws: SearchDoc): [string, SearchDoc["hits"]][] {
  const by = new Map<string, SearchDoc["hits"]>();
  for (const h of ws.hits) {
    const list = by.get(h.path) || [];
    list.push(h);
    by.set(h.path, list);
  }
  return [...by.entries()];
}

/** One line's text, coloured, with find matches marked. */
function Code({ text, lang, line, matches, cur }: { text: string; lang: string; line: number; matches: Match[] | null; cur: Match | null }) {
  const spans = tokenizeLine(text, lang);
  const marks = matches ? matches.filter((m) => m.line === line) : [];
  if (!marks.length) {
    return (
      <>
        {spans.map((s, i) =>
          s.tone ? (
            <span key={i} className={"fv-t-" + s.tone}>
              {s.text}
            </span>
          ) : (
            s.text
          )
        )}
      </>
    );
  }
  // With marks: cut the coloured spans at each mark's edges.
  const out: ReactNode[] = [];
  let pos = 0;
  let key = 0;
  for (const s of spans) {
    const a = pos;
    const b = pos + s.text.length;
    let i = a;
    while (i < b) {
      const m = marks.find((mm) => mm.start <= i && i < mm.end) || null;
      const nextEdge = m
        ? Math.min(b, m.end)
        : Math.min(b, ...marks.filter((mm) => mm.start > i).map((mm) => mm.start), b);
      const piece = s.text.slice(i - a, nextEdge - a);
      const cls = (s.tone ? "fv-t-" + s.tone : "") + (m ? (m === cur || (cur && m.start === cur.start && m.line === cur.line) ? " fv-mark is-cur" : " fv-mark") : "");
      out.push(
        cls ? (
          <span key={key++} className={cls.trim()}>
            {piece}
          </span>
        ) : (
          <span key={key++}>{piece}</span>
        )
      );
      i = nextEdge;
    }
    pos = b;
  }
  return <>{out}</>;
}
