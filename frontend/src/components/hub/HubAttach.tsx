/** Shared files in a composer (the Thread and Queue tabs' message boxes):
 *
 *  - typing `file:` (or the first codes' `hub:`) offers a picker of shared
 *    files (↑/↓, Enter or Tab picks, Esc closes) — the code goes in as
 *    `file:k7m2`, expanded by the server when the message is sent;
 *  - the paperclip attaches a shared file, or uploads files straight into
 *    Shared files, and puts their codes in;
 *  - a picture or file PASTED into the box goes into Shared files, its code
 *    into the text; shared files DRAGGED onto the box (one, or a selection)
 *    drop their codes.
 *
 * `useHubComposer` wires a controlled <textarea>; it never owns the text. */

import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ClipboardEvent, type DragEvent, type KeyboardEvent, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { spliceAtCaret } from "../../lib/fileDropTextarea";
import { api } from "../../api/client";
import {
  HUB_MIME,
  addFiles,
  dragItems,
  addedToast,
  humanSize,
  matchItems,
  findByRef,
  hasThumb,
  rawUrl,
  remoteItems,
  refTokenAt,
  useHub,
  useHubDevices,
  useHubUi,
  type HubItem,
} from "../../lib/hub";
import { useConfig } from "../../state/queries";
import { Icon } from "../../icons";

interface Opts {
  box: RefObject<HTMLTextAreaElement | null>;
  value: string;
  setValue(v: string): void;
  /** The session this composer belongs to: "Send to session…" and drops on
   * its row can put text into it (useHubUi.insert). */
  title?: string;
  /** The top box: a code this box uploaded and the person then deleted from
   * the words (Backspace, Undo) leaves Shared files too, unless something
   * else still uses it; it comes back if the code does. */
  takeBack?: boolean;
}

/** A file on its way into Shared files: its chip shows at once. */
interface Pending {
  key: number;
  name: string;
  url: string | null;
  cancelled: boolean;
}

/** Take a file this box uploaded back out of Shared files — kept when
 * anything still waiting uses it (DELETE …?unless_used=1). */
export async function takeBackItem(id: string): Promise<void> {
  try {
    await api("/api/hub/items/" + encodeURIComponent(id) + "?unless_used=1", { method: "DELETE" });
  } catch {
    /* gone already, or not ours to take: nothing to say */
  }
}

async function restoreItem(id: string): Promise<void> {
  try {
    await api("/api/hub/items/" + encodeURIComponent(id) + "/restore", { method: "POST" });
  } catch {
    /* past its Undo window: the chip says "not in Shared files" */
  }
}

/** How long a deleted code waits before its file leaves (an Undo, a cut
 * and paste inside the box bring it back first). */
const TAKE_BACK_MS = 4000;

export interface HubComposer {
  /** Call from the textarea's onChange AFTER setting the value. */
  onInput(el: HTMLTextAreaElement): void;
  /** Call first from onKeyDown; true = the picker used the key. */
  onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>): boolean;
  onPaste(e: ClipboardEvent<HTMLTextAreaElement>): void;
  onDragOver(e: DragEvent<HTMLElement>): void;
  onDragLeave(e: DragEvent<HTMLElement>): void;
  onDrop(e: DragEvent<HTMLElement>): void;
  /** Insert text at the caret. */
  insert(text: string): void;
  dropping: boolean;
  /** The picker popup (a portal: render it anywhere). */
  popup: ReactNode;
  /** One chip per hub item the text points at: thumbnail, name, ✕ (render
   * just above the box). */
  chips: ReactNode;
  /** The paperclip (render in the composer's footer). */
  attach: ReactNode;
  /** A pasted, dropped or picked file is still on its way into Shared files. */
  busy: boolean;
  /** Resolves once every file on its way is in (its code in the words):
   * the words as they are then. A send waits on it, never sends without. */
  ready(): Promise<string>;
}

export function useHubComposer({ box, value, setValue, title, takeBack }: Opts): HubComposer {
  const guest = !!useConfig().data?.guest;
  const [pend, setPend] = useState<Pending[]>([]);
  const inflight = useRef(new Set<Promise<void>>());
  const pendKey = useRef(0);
  // What this box uploaded (id → nothing), and what it took back out.
  const mine = useRef(new Set<string>());
  const tookBack = useRef(new Set<string>());
  const timers = useRef(new Map<string, ReturnType<typeof setTimeout>>());
  useEffect(() => {
    const t = timers.current;
    return () => t.forEach((h) => clearTimeout(h));
  }, []);
  const [tok, setTok] = useState<{ start: number; prefix: string; query: string } | null>(null);
  const [sel, setSel] = useState(0);
  const [dropping, setDropping] = useState(false);
  const refsIn = useMemo(() => attachedRefs(value), [value]);
  const hub = useHub(!guest && (!!tok || refsIn.length > 0));
  // A code may name an item on another of your devices: its chip says so.
  const devs = useHubDevices(!guest && refsIn.length > 0);
  const remote = useMemo(() => remoteItems(devs.data), [devs.data]);
  const [pickAt, setPickAt] = useState<{ left: number; top?: number; bottom?: number; width: number } | null>(null);
  // The picker floats above the box (or under it when there is no room),
  // in a portal: never clipped by the pane, never over the box's buttons.
  useLayoutEffect(() => {
    if (!tok) {
      setPickAt(null);
      return;
    }
    const r = box.current?.getBoundingClientRect();
    if (!r) return;
    const width = Math.min(380, Math.max(240, r.width - 16));
    setPickAt(
      r.top > 300
        ? { left: r.left + 8, bottom: window.innerHeight - r.top + 4, width }
        : { left: r.left + 8, top: r.bottom + 4, width }
    );
  }, [tok, box]);
  const matches = useMemo(() => (tok ? matchItems(hub.data?.items || [], tok.query) : []), [tok, hub.data]);
  const valueRef = useRef(value);
  valueRef.current = value;

  const place = (next: string, caret: number) => {
    valueRef.current = next; // ready() answers with it before the next render
    setValue(next);
    setTimeout(() => {
      const el = box.current;
      if (!el) return;
      el.focus();
      el.setSelectionRange(caret, caret);
    }, 0);
  };

  const insert = (text: string) => {
    const el = box.current;
    const v = valueRef.current;
    const s = el ? el.selectionStart ?? v.length : v.length;
    const e = el ? el.selectionEnd ?? v.length : v.length;
    const r = spliceAtCaret(v, s, e, text.trim());
    place(r.value, r.caret);
  };

  // "Send to session…" (and a row drop on a busy session) hands text here.
  const pending = useHubUi((s) => (title && s.insert?.title === title ? s.insert : null));
  const seen = useRef(0);
  useEffect(() => {
    if (!pending || pending.n === seen.current) return;
    seen.current = pending.n;
    insert(pending.text);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pending?.n]);

  const choose = (it: HubItem) => {
    if (!tok) return;
    const v = valueRef.current;
    const caret = tok.start + tok.prefix.length + tok.query.length;
    const ins = it.ref + " ";
    place(v.slice(0, tok.start) + ins + v.slice(caret).replace(/^ /, ""), tok.start + ins.length);
    setTok(null);
  };

  // Each file's chip shows at once (its own picture while it uploads); its
  // code goes into the words when it is in. ✕ meanwhile: it never goes in.
  const uploadOne = async (f: File) => {
    const key = ++pendKey.current;
    const url = /^image\//.test(f.type) && typeof URL.createObjectURL === "function" ? URL.createObjectURL(f) : null;
    setPend((list) => [...list, { key, name: f.name || "file", url, cancelled: false }]);
    let refused: Awaited<ReturnType<typeof addFiles>>["refused"] = [];
    try {
      const r = await addFiles([f]);
      refused = r.refused;
      const gone = !pendRef.current.some((p) => p.key === key && !p.cancelled);
      for (const a of r.added) {
        if (gone) void takeBackItem(a.id);
        else {
          mine.current.add(a.id);
          insert(a.ref);
        }
      }
    } finally {
      setPend((list) => list.filter((p) => p.key !== key));
      if (url) URL.revokeObjectURL(url);
    }
    if (refused.length) addedToast({ added: [], refused });
    if (refused.some((x) => x.secret)) useHubUi.getState().setOpen(true);
  };
  const upload = async (files: File[]) => {
    const runs = files.map((f) => {
      const run = uploadOne(f).catch(() => undefined);
      inflight.current.add(run);
      void run.finally(() => inflight.current.delete(run));
      return run;
    });
    await Promise.all(runs);
  };
  const pendRef = useRef(pend);
  pendRef.current = pend;

  const ready = async (): Promise<string> => {
    while (inflight.current.size) await Promise.all(Array.from(inflight.current));
    return valueRef.current;
  };

  // A code this box uploaded, gone from the words by an edit: its file
  // leaves after a moment, unless it comes back first (takeBack only).
  const watchCodes = (text: string) => {
    if (!takeBack || (!mine.current.size && !tookBack.current.size)) return;
    const here = new Set(attachedRefs(text));
    for (const id of mine.current) {
      const inWords = here.has("file:" + id);
      const timer = timers.current.get(id);
      if (inWords) {
        if (timer) clearTimeout(timer);
        timers.current.delete(id);
        if (tookBack.current.delete(id)) void restoreItem(id);
      } else if (!timer && !tookBack.current.has(id)) {
        timers.current.set(
          id,
          setTimeout(() => {
            timers.current.delete(id);
            if (attachedRefs(valueRef.current).includes("file:" + id)) return;
            tookBack.current.add(id);
            void takeBackItem(id);
          }, TAKE_BACK_MS)
        );
      }
    }
  };

  const isHub = (e: DragEvent) => Array.from(e.dataTransfer.types || []).includes(HUB_MIME);
  const isFiles = (e: DragEvent) => Array.from(e.dataTransfer.types || []).includes("Files");

  return {
    insert,
    dropping,
    busy: pend.some((p) => !p.cancelled),
    ready,
    onInput(el) {
      if (guest) return;
      watchCodes(el.value);
      const t = refTokenAt(el.value, el.selectionStart ?? el.value.length);
      setTok(t);
      setSel(0);
    },
    onKeyDown(e) {
      if (!tok || !matches.length) {
        if (tok && e.key === "Escape") {
          e.preventDefault();
          e.stopPropagation();
          setTok(null);
          return true;
        }
        return false;
      }
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        setSel((i) => (i + (e.key === "ArrowDown" ? 1 : -1) + matches.length) % matches.length);
        return true;
      }
      if ((e.key === "Enter" && !e.ctrlKey && !e.metaKey && !e.altKey && !e.shiftKey) || e.key === "Tab") {
        e.preventDefault();
        choose(matches[Math.min(sel, matches.length - 1)]);
        return true;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        setTok(null);
        return true;
      }
      return false;
    },
    onPaste(e) {
      if (guest) return;
      const files = Array.from(e.clipboardData?.files || []);
      if (!files.length) return;
      e.preventDefault();
      void upload(files);
    },
    onDragOver(e) {
      if (guest || (!isHub(e) && !isFiles(e))) return;
      e.preventDefault();
      e.stopPropagation();
      e.dataTransfer.dropEffect = "copy";
      setDropping(true);
    },
    onDragLeave(e) {
      if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDropping(false);
    },
    onDrop(e) {
      if (guest) return;
      if (!isHub(e)) {
        // Files from the computer: into Shared files, a chip each at once.
        const files = Array.from(e.dataTransfer.files || []);
        if (!files.length) return;
        e.preventDefault();
        e.stopPropagation();
        setDropping(false);
        void upload(files);
        return;
      }
      e.preventDefault();
      e.stopPropagation();
      setDropping(false);
      const items = dragItems(e.dataTransfer);
      if (items.length) insert(items.map((i) => i.ref).join(" "));
    },
    chips: refsIn.length || pend.some((p) => !p.cancelled) ? (
      <div className="hub-att-chips" aria-label="From Shared files">
        {pend
          .filter((p) => !p.cancelled)
          .map((p) => (
            <span key={"p" + p.key} className="hub-att-chip is-pending" title={p.name + " — going into Shared files"}>
              {p.url ? (
                <img src={p.url} alt="" className="hub-att-thumb" />
              ) : (
                <span className="hub-att-ext" aria-hidden="true">
                  {(p.name.match(/\.([A-Za-z0-9]{1,4})$/) || [])[1] || "file"}
                </span>
              )}
              <span className="hub-att-name">{p.name}</span>
              <button
                type="button"
                className="hub-att-x"
                aria-label={"Take " + p.name + " out of the message"}
                title="Take it out of the message"
                onClick={() => {
                  setPend((list) => list.map((x) => (x.key === p.key ? { ...x, cancelled: true } : x)));
                  setTimeout(() => box.current?.focus(), 0);
                }}
              >
                <Icon name="x" size={12} />
              </button>
            </span>
          ))}
        {refsIn.map((ref) => {
          const it = findByRef(ref, hub.data?.items || [], remote);
          const on = it?.remote ? " — on " + it.remote.deviceName + " (brought here when it is sent)" : "";
          return (
            <span key={ref} className={"hub-att-chip" + (it ? "" : " is-unknown")} title={it ? it.name + " — " + ref + on : ref + " is not in Shared files"}>
              {it && hasThumb(it) ? (
                <img src={rawUrl(it)} alt="" className="hub-att-thumb" />
              ) : (
                <span className="hub-att-ext" aria-hidden="true">
                  {it ? (it.name.match(/\.([A-Za-z0-9]{1,4})$/) || [])[1] || (it.kind === "text" ? "txt" : "file") : "?"}
                </span>
              )}
              <span className="hub-att-name">{it ? it.name + (it.remote ? " · on " + it.remote.deviceName : "") : ref + " — not in Shared files"}</span>
              <button
                type="button"
                className="hub-att-x"
                aria-label={"Take " + (it ? it.name : ref) + " out of the message"}
                title="Take it out of the message"
                onClick={() => {
                  const next = removeRef(valueRef.current, ref);
                  valueRef.current = next;
                  setValue(next);
                  // A file this box put in Shared files leaves with its chip
                  // (unless something else still uses it).
                  const id = /^file:([a-z0-9]+)$/.exec(ref)?.[1];
                  if (id && mine.current.delete(id)) void takeBackItem(id);
                  setTimeout(() => box.current?.focus(), 0);
                }}
              >
                <Icon name="x" size={12} />
              </button>
            </span>
          );
        })}
      </div>
    ) : null,
    popup:
      tok && matches.length && pickAt ? createPortal(
        <ul
          className="hub-pick hub-pick-float"
          role="listbox"
          aria-label="Shared files — Enter or Tab puts the code in"
          style={{ left: pickAt.left, top: pickAt.top, bottom: pickAt.bottom, width: pickAt.width }}
        >
          <li className="hub-pick-head" role="presentation" aria-hidden="true">
            Shared files · Enter puts the code in
          </li>
          {matches.map((it, i) => (
            <li
              key={it.id}
              role="option"
              aria-selected={i === sel}
              onMouseDown={(e) => {
                e.preventDefault();
                choose(it);
              }}
            >
              {it.kind === "image" ? (
                <img src={rawUrl(it)} alt="" className="hub-pick-thumb" loading="lazy" />
              ) : (
                <span className="hub-pick-thumb hub-pick-thumb-file" aria-hidden="true" />
              )}
              <span className="hub-pick-name">{it.name}</span>
              <span className="hub-pick-ref">{it.ref}</span>
              <span className="hub-pick-ref">{humanSize(it.size)}</span>
            </li>
          ))}
        </ul>,
        document.body
      ) : tok && hub.data && !hub.data.items.length && pickAt ? createPortal(
        <ul className="hub-pick hub-pick-float" role="listbox" aria-label="Shared files" style={{ left: pickAt.left, top: pickAt.top, bottom: pickAt.bottom, width: pickAt.width }}>
          <li className="hub-pick-head" role="presentation">
            Nothing in Shared files yet — paste a file here, or use the paperclip
          </li>
        </ul>,
        document.body
      ) : null,
    attach: guest ? null : <HubAttachButton onInsert={insert} onUpload={upload} />,
  };
}

/** The shared-file codes a message points at, in order, each once — as
 * `file:<id>` whichever prefix was typed (an old `hub:` code is the same
 * item). */
export function attachedRefs(text: string): string[] {
  const out: string[] = [];
  const re = /(?<![A-Za-z0-9_./:@-])(?:file|hub)(?:@([A-Za-z0-9][A-Za-z0-9-]{0,62}))?:([A-Za-z0-9]{4,8})(?![A-Za-z0-9_])/gi;
  for (const m of (text || "").matchAll(re)) {
    // A device code (file@mac-mini:k7m2) keeps its device: another item.
    const ref = (m[1] ? "file@" + m[1].toLowerCase() + ":" : "file:") + m[2].toLowerCase();
    if (!out.includes(ref)) out.push(ref);
  }
  return out;
}

/** `text` without the code `ref` (every occurrence, either prefix, and the
 * space after). */
export function removeRef(text: string, ref: string): string {
  const m = /^(?:file|hub)(?:@([A-Za-z0-9-]+))?:(.*)$/i.exec(ref);
  const dev = (m?.[1] || "").replace(/[^A-Za-z0-9-]/g, "");
  const id = (m ? m[2] : ref).replace(/[^A-Za-z0-9]/g, "");
  const re = new RegExp("(?<![A-Za-z0-9_./:@-])(?:file|hub)" + (dev ? "@" + dev : "") + ":" + id + "(?![A-Za-z0-9_]) ?", "gi");
  return text.replace(re, "").replace(/ {2,}/g, " ");
}

/** The paperclip: attach a shared file, or upload into Shared files. Its
 * list is a ui/Menu (SPEC §4.7): arrows, type-ahead, Esc and focus back on
 * the paperclip come from there. */
export function HubAttachButton(props: { onInsert(text: string): void; onUpload(files: File[]): Promise<void> }) {
  const m = useMenuTrigger();
  const hub = useHub(m.open);
  const file = useRef<HTMLInputElement>(null);
  const items = (hub.data?.items || []).slice(0, 8);
  const entries: MenuEntry[] = [
    { id: "upload", label: "Upload files to Shared files…", icon: "plus", onSelect: () => file.current?.click() },
    ...(items.length ? [{ kind: "group" as const, label: "Recent in Shared files" }] : []),
    ...items.map((it) => ({ id: it.id, label: it.name, detail: it.ref, onSelect: () => props.onInsert(it.ref) })),
    ...(hub.data && !items.length ? [{ kind: "group" as const, label: "Nothing in Shared files yet" }] : []),
    { kind: "group" as const },
    { id: "open", label: "Open Shared files", icon: "shared", onSelect: () => useHubUi.getState().setOpen(true) },
  ];

  return (
    <div className="hub-attach">
      <button
        type="button"
        className="hub-attach-btn"
        aria-label="Attach from Shared files"
        title="Attach from Shared files — or paste a picture or file straight into the box"
        {...m.triggerProps}
      >
        <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M20.5 11.5l-8.2 8.2a5 5 0 0 1-7.1-7.1l8.6-8.6a3.4 3.4 0 0 1 4.8 4.8l-8.6 8.6a1.7 1.7 0 0 1-2.4-2.4l7.9-7.9" />
        </svg>
        Shared files
      </button>
      <input
        ref={file}
        type="file"
        multiple
        hidden
        aria-hidden="true"
        tabIndex={-1}
        onChange={(e) => {
          const fs = Array.from(e.target.files || []);
          e.target.value = "";
          void props.onUpload(fs);
        }}
      />
      {m.open && <Menu {...m.menuProps} label="Attach from Shared files" side="top" entries={entries} />}
    </div>
  );
}
