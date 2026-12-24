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
import { spliceAtCaret } from "../../lib/fileDropTextarea";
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
}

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
}

export function useHubComposer({ box, value, setValue, title }: Opts): HubComposer {
  const guest = !!useConfig().data?.guest;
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

  const upload = async (files: File[]) => {
    const r = await addFiles(files);
    addedToast({ added: [], refused: r.refused });
    if (r.added.length) {
      insert(r.added.map((a) => a.ref).join(" "));
      // The chips above the box show what is attached: no toast over it.
    }
    if (r.refused.some((x) => x.secret))
      useHubUi.getState().setOpen(true);
  };

  const isHub = (e: DragEvent) => Array.from(e.dataTransfer.types || []).includes(HUB_MIME);

  return {
    insert,
    dropping,
    onInput(el) {
      if (guest) return;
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
      if (guest || !isHub(e)) return;
      e.preventDefault();
      e.stopPropagation();
      e.dataTransfer.dropEffect = "copy";
      setDropping(true);
    },
    onDragLeave(e) {
      if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDropping(false);
    },
    onDrop(e) {
      if (guest || !isHub(e)) return;
      e.preventDefault();
      e.stopPropagation();
      setDropping(false);
      const items = dragItems(e.dataTransfer);
      if (items.length) insert(items.map((i) => i.ref).join(" "));
    },
    chips: refsIn.length ? (
      <div className="hub-att-chips" aria-label="From Shared files">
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
                  setValue(removeRef(valueRef.current, ref));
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

/** The paperclip: attach a shared file, or upload into Shared files. */
export function HubAttachButton(props: { onInsert(text: string): void; onUpload(files: File[]): Promise<void> }) {
  const [open, setOpen] = useState(false);
  const hub = useHub(open);
  const wrap = useRef<HTMLDivElement>(null);
  const file = useRef<HTMLInputElement>(null);
  const items = (hub.data?.items || []).slice(0, 8);

  useEffect(() => {
    if (!open) return;
    wrap.current?.querySelector<HTMLElement>("[data-first]")?.focus();
    const onDown = (e: MouseEvent) => {
      if (!wrap.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      setOpen(false);
      return;
    }
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    const rows = Array.from(wrap.current?.querySelectorAll<HTMLElement>(".hub-pick button") || []);
    if (!rows.length) return;
    e.preventDefault();
    const at = rows.indexOf(document.activeElement as HTMLElement);
    rows[(at + (e.key === "ArrowDown" ? 1 : -1) + rows.length) % rows.length].focus();
  };

  return (
    <div className="hub-attach" ref={wrap} onKeyDown={onKey}>
      <button
        type="button"
        className="hub-attach-btn"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="Attach from Shared files"
        title="Attach from Shared files — or paste a picture or file straight into the box"
        onClick={() => setOpen((v) => !v)}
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
          setOpen(false);
          void props.onUpload(fs);
        }}
      />
      {open && (
        <ul className="hub-pick" role="menu" aria-label="Attach from Shared files">
          <li role="none">
            <button type="button" role="menuitem" data-first="" onClick={() => file.current?.click()}>
              Upload files to Shared files…
            </button>
          </li>
          {items.length > 0 && (
            <li className="hub-pick-head" role="presentation">
              Recent in Shared files
            </li>
          )}
          {items.map((it) => (
            <li key={it.id} role="none">
              <button
                type="button"
                role="menuitem"
                onClick={() => {
                  setOpen(false);
                  props.onInsert(it.ref);
                }}
              >
                <span className="hub-pick-ref">{it.ref}</span> <span className="hub-pick-name">{it.name}</span>
              </button>
            </li>
          ))}
          {hub.data && !items.length && (
            <li className="hub-pick-head" role="presentation">
              Nothing in Shared files yet
            </li>
          )}
          <li role="none">
            <button
              type="button"
              role="menuitem"
              onClick={() => {
                setOpen(false);
                useHubUi.getState().setOpen(true);
              }}
            >
              Open Shared files
            </button>
          </li>
        </ul>
      )}
    </div>
  );
}
