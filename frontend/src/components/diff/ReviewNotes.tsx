/** Review notes on the Diff tab: leave notes on a line, a range of lines or
 * a whole file while reading a session's diff, then send them to its agent
 * as ONE prompt (through its prompt queue, so they arrive between turns), or
 * let the agent pull them (MCP `list_review_notes`). docs/web-ui.md "Review
 * notes on the diff".
 *
 * The tab (grid/DiffTab.tsx) wraps its body in <ReviewNotesProvider> and
 * drops in the pieces: <LineAdd> beside each numbered line (hover, focus or
 * the arrow keys show it; Enter opens a note there, Shift+Enter or
 * Shift-click on another line of the same file extends the open note to it),
 * <LineSlot> under each line (its notes and the open composer),
 * <FileNoteButton> / <FileSlot> on each file's header, <NotesToolbar> (Notes
 * N, Send N notes) and <NotesPanel> (every note, with jump-to-line).
 *
 * A note whose code changed under it is "outdated": it leaves the diff and
 * stays in the list with its original quote — it is never drawn at a line
 * that now holds other code. */

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import type { ClipboardEvent, KeyboardEvent, ReactNode } from "react";
import {
  extendTarget,
  indexDiffLines,
  inlineSlots,
  MAX_NOTE_TEXT,
  noteState,
  noteWhere,
  quoteFrom,
  sendLabel,
  sentToast,
  unsentCount,
  type LineIndex,
  type NoteSide,
  type NoteTarget,
  type ReviewNote,
} from "../../lib/reviewNotes";
import {
  addReviewNote,
  deleteReviewNote,
  sendReviewNotes,
  updateReviewNote,
  useReviewNotes,
} from "../../state/reviewNotes";
import { uploadFileToWorkspace } from "../../lib/clipboard";
import { toast } from "../../lib/toast";
import "./ReviewNotes.css";
import { Icon } from "../../icons";

interface Ctx {
  title: string;
  base: "fork" | "head";
  /** False on a server without review notes: nothing is drawn. */
  on: boolean;
  notes: ReviewNote[];
  slots: Map<string, ReviewNote[]>;
  target: NoteTarget | null;
  editing: string;
  panel: boolean;
  setPanel(open: boolean): void;
  begin(file: string, side: NoteSide, line: number, extend: boolean, opener: HTMLElement | null): void;
  beginFile(file: string, opener: HTMLElement | null): void;
  edit(id: string): void;
  close(): void;
  index(file: string): LineIndex | undefined;
  jump(n: ReviewNote): void;
}

const NotesCtx = createContext<Ctx | null>(null);

export interface DiffFileText {
  file: string;
  content: string;
}

/** Where a line's + button and slot are found again (jump-to-line). */
const lineId = (file: string, side: NoteSide, line: number | null) => `${side}:${line ?? ""}:${file}`;

export function ReviewNotesProvider(props: {
  title: string;
  base: "fork" | "head";
  active: boolean;
  stamp: string;
  /** The diff on screen, per file (a quote is read from here). */
  files: DiffFileText[];
  /** Make `file` visible (leave a one-file view, expand it) before a jump. */
  onShowFile(file: string): void;
  children: ReactNode;
}) {
  const { title, base, active, stamp, files, onShowFile } = props;
  const q = useReviewNotes(title, active, stamp);
  const on = q.data !== null && !q.isError;
  const notes = useMemo(() => q.data || [], [q.data]);
  const slots = useMemo(() => inlineSlots(notes, base), [notes, base]);
  const [target, setTarget] = useState<NoteTarget | null>(null);
  const [editing, setEditing] = useState("");
  const [panel, setPanel] = useState(false);
  const opener = useRef<HTMLElement | null>(null);
  const rootRef = useRef<HTMLDivElement | null>(null);

  // One index per file's text, built when a note needs its quote.
  const indexes = useRef(new Map<string, { content: string; idx: LineIndex }>());
  const byFile = useMemo(() => new Map(files.map((f) => [f.file, f.content])), [files]);
  const index = useCallback(
    (file: string) => {
      const content = byFile.get(file);
      if (content === undefined) return undefined;
      const hit = indexes.current.get(file);
      if (hit && hit.content === content) return hit.idx;
      const idx = indexDiffLines(content);
      indexes.current.set(file, { content, idx });
      return idx;
    },
    [byFile]
  );

  const close = useCallback(() => {
    setTarget(null);
    setEditing("");
    const el = opener.current;
    opener.current = null;
    if (el && el.isConnected) el.focus();
  }, []);

  const begin = useCallback(
    (file: string, side: NoteSide, line: number, extend: boolean, from: HTMLElement | null) => {
      setEditing("");
      if (!extend || !opener.current) opener.current = from;
      setTarget((t) => (extend ? extendTarget(t, file, side, line) : { file, side, start: line, end: line }));
    },
    []
  );
  const beginFile = useCallback((file: string, from: HTMLElement | null) => {
    setEditing("");
    opener.current = from;
    setTarget({ file, side: "", start: null, end: null });
  }, []);
  const edit = useCallback((id: string) => {
    setTarget(null);
    setEditing(id);
  }, []);

  // Jump: make the file visible, then land on the line (or, for a file note
  // or an outdated one, the file's header) once it has drawn.
  const jump = useCallback(
    (n: ReviewNote) => {
      onShowFile(n.file);
      const want =
        n.side && n.start != null && n.status !== "outdated"
          ? lineId(n.file, n.side, n.end ?? n.start)
          : "";
      let tries = 0;
      const look = () => {
        const root = rootRef.current;
        if (!root) return;
        let el: HTMLElement | undefined;
        if (want) {
          el = Array.from(root.querySelectorAll<HTMLElement>("[data-rn-line]")).find((e) => e.dataset.rnLine === want);
        }
        if (!el) {
          el = Array.from(root.querySelectorAll<HTMLElement>("[data-rn-file]")).find((e) => e.dataset.rnFile === n.file);
          if (el && want && tries < 10) el = undefined; // the lines may still be on their way
        }
        if (!el) {
          if (++tries < 20) requestAnimationFrame(look);
          else toast("That line isn't in the diff on screen", { error: true });
          return;
        }
        el.scrollIntoView({ block: "center" });
        const row = el.closest<HTMLElement>(".sd-row, .ul-line, .diff-file-head") || el;
        row.classList.remove("rn-flash");
        void row.offsetWidth;
        row.classList.add("rn-flash");
        if (el.tagName === "BUTTON") el.focus();
      };
      requestAnimationFrame(look);
    },
    [onShowFile]
  );

  // A note open on lines that left the diff (a reload) closes.
  useEffect(() => {
    if (target?.side && !index(target.file)) setTarget(null);
  }, [index, target]);

  const ctx = useMemo<Ctx>(
    () => ({
      title,
      base,
      on,
      notes,
      slots,
      target,
      editing,
      panel,
      setPanel,
      begin,
      beginFile,
      edit,
      close,
      index,
      jump,
    }),
    [title, base, on, notes, slots, target, editing, panel, begin, beginFile, edit, close, index, jump]
  );
  return (
    <NotesCtx.Provider value={ctx}>
      <div className="rn-root" ref={rootRef}>
        {props.children}
      </div>
    </NotesCtx.Provider>
  );
}

function useNotes(): Ctx | null {
  return useContext(NotesCtx);
}

/** Whether `line` of `file`'s `side` is inside the note being written —
 * the rows it covers are tinted. */
export function useInTarget(): (file: string, side: NoteSide, line: number | "") => boolean {
  const c = useNotes();
  const t = c?.target;
  return (file, side, line) =>
    !!t && !!t.side && line !== "" && t.file === file && t.side === side && t.start != null && line >= t.start && line <= (t.end ?? t.start);
}

/** The + beside a numbered line. Hover or focus shows it; ↑/↓ move along
 * the side, ←/→ cross to the other side of a split row; Enter opens a note,
 * Shift+Enter (or Shift-click) extends the open note to this line. */
export function LineAdd(props: { file: string; side: NoteSide; line: number; first?: boolean }) {
  const c = useNotes();
  if (!c?.on) return null;
  const { file, side, line } = props;
  // Only a real line of the file (not a "\ No newline" or trailing row).
  if (!side || !c.index(file)?.[side].has(line)) return null;
  const label = `Add a note on ${side === "old" ? "removed " : ""}line ${line}`;
  const onKey = (e: KeyboardEvent<HTMLButtonElement>) => {
    const me = e.currentTarget;
    if (e.key === "Enter" && e.shiftKey) {
      e.preventDefault();
      c.begin(file, side, line, true, me);
      return;
    }
    const vertical = e.key === "ArrowDown" || e.key === "ArrowUp";
    const across = e.key === "ArrowLeft" || e.key === "ArrowRight";
    if (!vertical && !across) return;
    let next: HTMLButtonElement | undefined;
    if (across) {
      const row = me.closest(".sd-row");
      next = row
        ? Array.from(row.querySelectorAll<HTMLButtonElement>("button.rn-add")).find((b) => b !== me)
        : undefined;
    } else {
      const root = me.closest(".pane-diff-inner") || document;
      const all = Array.from(root.querySelectorAll<HTMLButtonElement>("button.rn-add"));
      const same = all.filter((b) => b === me || b.dataset.rnSide === me.dataset.rnSide);
      const list = same.length > 1 ? same : all;
      next = list[list.indexOf(me) + (e.key === "ArrowDown" ? 1 : -1)];
    }
    if (!next) return;
    e.preventDefault();
    me.tabIndex = -1;
    next.tabIndex = 0;
    next.focus();
    next.scrollIntoView({ block: "nearest" });
  };
  return (
    <button
      type="button"
      className="rn-add"
      tabIndex={props.first ? 0 : -1}
      data-rn-side={side}
      data-rn-line={lineId(file, side, line)}
      aria-label={label}
      title={label + " (Shift-click: stretch the open note to this line)"}
      onClick={(e) => {
        e.stopPropagation();
        c.begin(file, side, line, e.shiftKey, e.currentTarget);
      }}
      onKeyDown={onKey}
    >
      +
    </button>
  );
}

/** Under a line: the notes that end there, and the composer when the note
 * being written ends there. Nothing (no element) otherwise. */
export function LineSlot(props: { file: string; side: NoteSide; line: number | "" }) {
  const c = useNotes();
  if (!c?.on || props.line === "") return null;
  const { file, side, line } = props;
  const here = c.slots.get(`${file}\u0000${side}\u0000${line}`) || [];
  const t = c.target;
  const composing = !!t && !!t.side && t.file === file && t.side === side && (t.end ?? t.start) === line;
  if (!here.length && !composing) return null;
  return (
    <div className="rn-slot">
      {here.map((n) => (c.editing === n.id ? <Composer key={n.id} note={n} /> : <NoteCard key={n.id} note={n} />))}
      {composing && t && <Composer target={t} />}
    </div>
  );
}

/** "Note" on a file's header: a note on the whole file. */
export function FileNoteButton(props: { file: string }) {
  const c = useNotes();
  if (!c?.on) return null;
  return (
    <button
      type="button"
      className="diff-file-map rn-file-btn"
      title={`Add a note on the whole of ${props.file}`}
      aria-label={`Add a note on the whole of ${props.file}`}
      onClick={(ev) => {
        ev.stopPropagation();
        c.beginFile(props.file, ev.currentTarget);
      }}
    >
      <span aria-hidden="true">✎</span>
      <span>Note</span>
    </button>
  );
}

/** Under a file's header: its whole-file notes and their composer. */
export function FileSlot(props: { file: string }) {
  const c = useNotes();
  if (!c?.on) return null;
  const mine = c.notes.filter((n) => n.file === props.file && !n.side);
  const t = c.target;
  const composing = !!t && !t.side && t.file === props.file;
  if (!mine.length && !composing) return null;
  return (
    <div className="rn-slot rn-file-slot">
      {mine.map((n) => (c.editing === n.id ? <Composer key={n.id} note={n} /> : <NoteCard key={n.id} note={n} />))}
      {composing && t && <Composer target={t} />}
    </div>
  );
}

/** The composer: a new note on `target`, or `note` being edited. Ctrl/⌘+Enter
 * saves, Esc cancels; pasting an image attaches it (saved in the session's
 * folder, its path goes with the note). */
function Composer(props: { target?: NoteTarget; note?: ReviewNote }) {
  const c = useNotes()!;
  const editing = props.note;
  const where = editing || props.target!;
  const [text, setText] = useState(editing?.text || "");
  const [image, setImage] = useState(editing?.image || "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const area = useRef<HTMLTextAreaElement | null>(null);
  useEffect(() => {
    area.current?.focus();
  }, []);

  const save = async () => {
    const body = text.trim();
    if (!body) {
      setErr("Write the note first.");
      return;
    }
    setBusy(true);
    setErr("");
    try {
      if (editing) {
        await updateReviewNote(c.title, editing.id, { text: body, image });
      } else {
        const t = props.target!;
        const q = quoteFrom(c.index(t.file), t.side, t.start, t.end);
        if ("error" in q) throw new Error(q.error);
        await addReviewNote(c.title, { ...t, quote: q.quote, text: body, image, base: c.base });
      }
      c.close();
    } catch (e) {
      setErr((e as Error).message || "Couldn't save the note");
      setBusy(false);
    }
  };
  const onPaste = async (e: ClipboardEvent<HTMLTextAreaElement>) => {
    const file = Array.from(e.clipboardData?.files || []).find((f) => f.type.startsWith("image/"));
    if (!file) return;
    e.preventDefault();
    setErr("");
    try {
      setImage(await uploadFileToWorkspace(file, c.title, file.name || undefined));
    } catch (er) {
      setErr("Image paste failed: " + ((er as Error).message || "error"));
    }
  };
  return (
    <div
      className="rn-composer"
      role="group"
      aria-label={editing ? "Edit note" : "New note"}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          c.close();
        } else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
          e.preventDefault();
          void save();
        }
      }}
    >
      <div className="rn-composer-head">
        <span className="rn-where">{noteWhere(where)}</span>
        {!editing && where.side && (
          <span className="muted rn-hint">Shift-click another line's + to cover a range</span>
        )}
      </div>
      <textarea
        ref={area}
        className="rn-text"
        rows={3}
        maxLength={MAX_NOTE_TEXT}
        value={text}
        placeholder="What should the agent change here?"
        aria-label="Note"
        onChange={(e) => setText(e.target.value)}
        onPaste={onPaste}
      />
      {image && (
        <div className="rn-image">
          <span title={image}>📎 {image.split(/[\\/]/).pop()}</span>
          <button type="button" className="rn-link" onClick={() => setImage("")} aria-label="Remove the image" title="Remove the image">
            <Icon name="x" size={12} />
          </button>
        </div>
      )}
      {err && (
        <div className="rn-error" role="alert">
          {err}
        </div>
      )}
      <div className="rn-actions">
        <button type="button" className="btn btn-secondary btn-sm" onClick={c.close} disabled={busy}>
          Cancel
        </button>
        <button type="button" className="btn btn-primary btn-sm rn-primary" disabled={busy} onClick={() => void save()}>
          {editing ? "Save" : "Add note"}
        </button>
        <span className="muted rn-keys">Ctrl+Enter saves · Esc cancels · paste an image to attach it</span>
      </div>
    </div>
  );
}

/** One note: its words, its state, Edit / Send again / Delete. */
function NoteCard(props: { note: ReviewNote; inList?: boolean }) {
  const c = useNotes()!;
  const n = props.note;
  const [busy, setBusy] = useState(false);
  const state = noteState(n);
  const del = async () => {
    setBusy(true);
    try {
      await deleteReviewNote(c.title, n.id);
      const { file, side, start, end, quote, text, image, base } = n;
      toast("Note deleted", {
        action: {
          label: "Undo",
          onClick: () => void addReviewNote(c.title, { file, side, start, end, quote, text, image, base }),
        },
      });
    } catch (e) {
      toast("Couldn't delete the note: " + ((e as Error).message || "error"), { error: true });
      setBusy(false);
    }
  };
  const again = async () => {
    setBusy(true);
    try {
      toast(sentToast(await sendReviewNotes(c.title, [n.id])));
    } catch (e) {
      toast("Couldn't send the note: " + ((e as Error).message || "error"), { error: true });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className={"rn-note" + (n.sent ? " sent" : "") + (n.status === "outdated" ? " outdated" : "")}>
      {props.inList && (
        <div className="rn-note-head">
          <button
            type="button"
            className="rn-link rn-jump"
            title={n.status === "outdated" || !n.side ? "Show this file in the diff" : "Jump to this line in the diff"}
            onClick={() => c.jump(n)}
          >
            {n.file} · {noteWhere(n)}
          </button>
        </div>
      )}
      {props.inList && n.status === "outdated" && n.quote.length > 0 && (
        <div className="rn-quote-box">
          <div className="muted">The code there has changed since. It read:</div>
          <pre className="rn-quote">{n.quote.slice(0, 8).join("\n") + (n.quote.length > 8 ? "\n…" : "")}</pre>
        </div>
      )}
      <div className="rn-body">{n.text}</div>
      {n.image && (
        <div className="rn-image muted" title={n.image}>
          📎 {n.image.split(/[\\/]/).pop()}
        </div>
      )}
      <div className="rn-note-foot">
        {state && <span className={"rn-state" + (n.status === "outdated" ? " warn" : "")}>{state}</span>}
        <span className="rn-note-acts">
          <button type="button" className="rn-link" disabled={busy} onClick={() => c.edit(n.id)}>
            Edit
          </button>
          {!!n.sent && (
            <button type="button" className="rn-link" disabled={busy} onClick={() => void again()}>
              Send again
            </button>
          )}
          <button type="button" className="rn-link" disabled={busy} onClick={() => void del()}>
            Delete
          </button>
        </span>
      </div>
    </div>
  );
}

/** In the Diff tab's toolbar: Notes N (the list) and Send N notes. */
export function NotesToolbar() {
  const c = useNotes();
  const [busy, setBusy] = useState(false);
  if (!c?.on) return null;
  const unsent = unsentCount(c.notes);
  const total = c.notes.length;
  const send = async () => {
    setBusy(true);
    try {
      toast(sentToast(await sendReviewNotes(c.title)));
    } catch (e) {
      toast("Couldn't send the notes: " + ((e as Error).message || "error"), { error: true });
    } finally {
      setBusy(false);
    }
  };
  return (
    <span className="rn-toolbar">
      <button
        type="button"
        className={"btn btn-secondary btn-sm rn-toggle" + (c.panel ? " active" : "")}
        aria-expanded={c.panel}
        title="Your notes on this diff: hover a line and press + to add one"
        onClick={() => c.setPanel(!c.panel)}
      >
        Notes{total ? ` ${total}` : ""}
      </button>
      {unsent > 0 && (
        <button
          type="button"
          className="btn btn-primary btn-sm rn-send"
          disabled={busy}
          title="Send every unsent note to the agent as one message (it arrives between turns)"
          onClick={() => void send()}
        >
          {sendLabel(unsent)}
        </button>
      )}
    </span>
  );
}

/** Every note on the session, unsent first: jump to its line, edit, send
 * again, delete. Outdated notes show the code they were left on. */
export function NotesPanel() {
  const c = useNotes();
  if (!c?.on || !c.panel) return null;
  const list = [...c.notes].sort((a, b) => Number(!!a.sent) - Number(!!b.sent));
  return (
    <div className="rn-panel" role="region" aria-label="Review notes">
      {list.length === 0 ? (
        <div className="muted rn-empty">
          No notes yet. Hover a line (or focus it and use ↑/↓) and press <b>+</b> to note it; Shift-click a second
          line for a range; <b>Note</b> on a file's header notes the whole file. <b>Send</b> gives them to the agent as
          one message, or tell it "I left notes on the diff".
        </div>
      ) : (
        list.map((n) => (c.editing === n.id ? <Composer key={n.id} note={n} /> : <NoteCard key={n.id} note={n} inList />))
      )}
    </div>
  );
}
