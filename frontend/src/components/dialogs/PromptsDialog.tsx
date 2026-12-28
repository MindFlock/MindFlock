/** The Prompts dialog (port of initPromptsTab, section 23): where saved
 * prompts are managed — read, add, delete — and, like the sidebar Prompts bar,
 * pasted into a running session (POST /send submit:false — nothing is sent
 * until you press Enter there). The daily door is the bar; this is "Manage".
 * The target picker chooses where: the focused session (default), any other
 * running session, or all of them. Same store New's "Saved prompt…" reads.
 * Templates (a saved New-session setup) only ever START a session.
 * Esc closes the ⋮ preview first, then the dialog. */

import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useInstances } from "../../state/queries";
import { useUi } from "../../state/store";
import { toast } from "../../lib/toast";
import { windowName } from "../../lib/windowName";
import { Dialog } from "../ui/Dialog";
import { Picker } from "../ui/Picker";
import { newSessionResume } from "./newSession";
import { ALL_RUNNING, promptTargets, resolveTarget, runningTitles } from "../../lib/promptTargets";
import { pastePrompt as pasteInto } from "../../lib/promptPaste";
import {
  BUILTIN_PRESETS,
  loadUserPresets,
  saveUserPresets,
  upsertUserPreset,
  type Preset,
} from "../../lib/presets";
import { Icon } from "../../icons";

/** Undo of a deleted saved prompt: put it back where it was in the CURRENT
 * list (anything saved since stays), unless one by that name is back already. */
export function restorePreset(current: Preset[], preset: Preset, at: number): Preset[] {
  if (current.some((q) => q.name === preset.name)) return current;
  const list = current.slice();
  list.splice(Math.max(0, Math.min(at, list.length)), 0, preset);
  return list;
}

export function PromptsPanel({
  onUse,
  onDirty,
}: {
  /** Opened from New's Task box: a click puts the prompt in that Task box
   * (through this) instead of pasting it into a running session — there is
   * no "Paste into" while you are making a new one. */
  onUse?: (prompt: string) => void;
  /** Something is typed in the add form (the dialog then keeps it on a
   * stray press on the scrim). */
  onDirty?: (dirty: boolean) => void;
} = {}) {
  const closeDialog = useUi((s) => s.closeDialog);
  const focused = useUi((s) => s.focused);
  const railOrder = useUi((s) => s.railOrder);
  const aliases = useUi((s) => s.aliases);
  const { data: instances } = useInstances();
  // null = "follow the focused session"; a pick sticks while it is offered.
  const [picked, setPicked] = useState<string | null>(null);
  const [saved, setSaved] = useState<Preset[]>([]);
  const [name, setName] = useState("");
  const [text, setText] = useState("");
  const [pop, setPop] = useState<{ anchor: DOMRect; text: string; key: string } | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setSaved(loadUserPresets());
    setPop(null);
  }, []);

  const typed = name.trim() !== "" || text.trim() !== "";
  useEffect(() => {
    onDirty?.(typed);
  }, [typed, onDirty]);

  // The fixed preview popover anchors to a point — dismiss on scroll/resize.
  useEffect(() => {
    const closePop = () => setPop(null);
    const list = listRef.current;
    list?.addEventListener("scroll", closePop);
    window.addEventListener("resize", closePop);
    return () => {
      list?.removeEventListener("scroll", closePop);
      window.removeEventListener("resize", closePop);
    };
  }, []);

  // First Esc closes the preview, not the dialog: claim it (preventDefault)
  // in the capture phase, before the dialog's own Esc (ui/Dialog, on its
  // panel) sees the key and reads it as "handled".
  useEffect(() => {
    if (!pop) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.preventDefault();
      setPop(null);
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, [pop]);

  // The rail's name for each row (rename, else ticket/PR label, else title).
  // `aliases` is read so a rename re-labels the picker without a refetch.
  const running = useMemo(() => runningTitles(instances, railOrder), [instances, railOrder]);
  const options = useMemo(
    () => promptTargets(focused, running, (t) => aliases[t] || windowName(t)),
    [focused, running, aliases]
  );
  const target = resolveTarget(picked, focused, options);

  // Close only if this is still the open dialog: the paste awaits the server
  // (once per session for All), and a dialog opened meanwhile — the user
  // pressed Esc and moved on — must not be the one this closes.
  const pastePrompt = async (prompt: string) => {
    if (!(await pasteInto(target, running, prompt))) return;
    setPop(null);
    if (useUi.getState().openDialog === "prompts") closeDialog();
  };

  const addPrompt = () => {
    const n = name.trim();
    const t = text.trim();
    if (!n) {
      toast("Give the prompt a name");
      return;
    }
    if (!t) {
      toast("Enter the prompt text");
      return;
    }
    // A name is the same prompt ignoring case (the server's rule): replace
    // it, and say so when the old one was spelled differently.
    const { replaced } = upsertUserPreset(n, t);
    setSaved(loadUserPresets());
    setName("");
    setText("");
    toast(
      replaced
        ? `Saved prompt “${n}” — it replaced “${replaced}” (names ignore case)`
        : `Added prompt “${n}”`
    );
  };

  const section = (label: string, items: Preset[], deletable: boolean, kind: string) =>
    items.length ? (
      <div key={label}>
        <div className="prompts-group-label">{label}</div>
        {items.map((p) => {
          const key = kind + ":" + p.name;
          return (
            <div className="prompt-card" key={key}>
              <div className="prompt-card-row">
                <button
                  type="button"
                  className="prompt-card-main"
                  title={
                    onUse
                      ? "Put it in the new session's Task box"
                      : target === ALL_RUNNING
                        ? "Paste into every running session"
                        : "Paste into the chosen session"
                  }
                  onClick={() => (onUse ? onUse(p.prompt) : pastePrompt(p.prompt))}
                >
                  <span className="prompt-card-name">{p.name}</span>
                </button>
                <button
                  type="button"
                  className={"prompt-card-expand" + (pop?.key === key ? " open" : "")}
                  title="Show the full prompt"
                  aria-expanded={pop?.key === key}
                  onClick={(e) => {
                    e.stopPropagation();
                    // Read the rect NOW: React clears e.currentTarget once the
                    // handler returns, and the setPop updater runs later — a
                    // read in there threw and blanked the app.
                    const anchor = e.currentTarget.getBoundingClientRect();
                    setPop((cur) => (cur?.key === key ? null : { anchor, text: p.prompt, key }));
                  }}
                >
                  <Icon name="more" size={14} />
                </button>
                {deletable && (
                  <button
                    type="button"
                    className="prompt-card-del"
                    title="Delete this saved prompt"
                    onClick={(e) => {
                      e.stopPropagation();
                      setPop(null);
                      const before = loadUserPresets();
                      const at = before.findIndex((q) => q.name === p.name);
                      const gone = at >= 0 ? before[at] : p;
                      const list = before.filter((q) => q.name !== p.name);
                      saveUserPresets(list);
                      setSaved(list);
                      toast("Deleted “" + p.name + "”", {
                        action: {
                          label: "Undo",
                          onClick: () => {
                            const back = restorePreset(loadUserPresets(), gone, at);
                            saveUserPresets(back);
                            setSaved(back);
                          },
                          ariaLabel: "Undo deleting “" + p.name + "”",
                        },
                        duration: 6000,
                      });
                    }}
                  >
                    <Icon name="x" size={12} />
                  </button>
                )}
              </div>
            </div>
          );
        })}
      </div>
    ) : null;

  // Right-align the preview's edge to the ⋮, clamped to the viewport; flip
  // above the row if it would spill past the bottom (approximated by height cap).
  const popStyle = pop
    ? (() => {
        const w = Math.min(380, window.innerWidth - 24);
        const left = Math.max(12, Math.min(pop.anchor.right - w, window.innerWidth - w - 12));
        return { width: w + "px", left: left + "px", top: pop.anchor.bottom + 6 + "px" };
      })()
    : undefined;

  return (
    <div
      id="prompts-panel"
      onClick={() => {
        if (pop) setPop(null);
      }}
    >
      {!onUse && (
      <div className="cz-tab-head">
        <div className="prompts-target-wrap" onClick={(e) => e.stopPropagation()}>
          <span className="muted" aria-hidden="true">
            Paste into
          </span>
          <Picker
            id="prompts-target"
            label="Paste into"
            className={!target ? "prompts-notarget" : ""}
            value={target || null}
            placeholder="no session selected"
            disabled={!options.length}
            onChange={(v) => setPicked(v || null)}
            items={options.map((o) => ({ id: o.value, label: o.label }))}
            searchPlaceholder="Find a session…"
          />
        </div>
      </div>
      )}
      <p className="prompts-hint">
        {onUse
          ? "Click a prompt to put it in the new session's Task box."
          : "Click a prompt to paste it into the chosen session — nothing is sent until you press Enter there."}
      </p>
      <div id="prompts-list" ref={listRef}>
        {section("Built-in", BUILTIN_PRESETS, false, "b")}
        {section("Saved", saved, true, "u")}
      </div>
      <div className="prompts-add">
        <input
          type="text"
          id="prompts-add-name"
          autoComplete="off"
          spellCheck={false}
          placeholder="New prompt name…"
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
        <textarea
          id="prompts-add-text"
          rows={3}
          placeholder="Prompt text…"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if ((e.ctrlKey || e.metaKey) && e.key === "Enter") {
              e.preventDefault();
              addPrompt();
            }
          }}
        />
        <button className="btn btn-primary" type="button" id="prompts-add-btn" onClick={addPrompt}>
          Add prompt
        </button>
      </div>
      {pop &&
        createPortal(
          <div className="prompt-pop" style={popStyle} onClick={(e) => e.stopPropagation()}>
            {pop.text}
          </div>,
          document.body
        )}
    </div>
  );
}

/** The dialog (ui/Dialog, L): its title, what it is for, the ×; Esc and a
 * press on the scrim close it (not while a new prompt is typed). Opened by
 * the Prompts bar's "Manage", New's "Manage…" and the palette. */
export function PromptsDialog() {
  const open = useUi((s) => s.openDialog === "prompts");
  const target = useUi((s) => s.dialogTarget);
  const closeUi = useUi((s) => s.closeDialog);
  const [dirty, setDirty] = useState(false);
  // Opened from New's Task box (Manage…): Close hands the person back to the
  // New dialog as they left it.
  const closeDialog = () => {
    closeUi();
    setDirty(false);
    if (target === "new") {
      newSessionResume.keep = true;
      useUi.getState().openDialogFor("new-session");
    }
  };

  if (!open) return null;
  return (
    <Dialog
      size="L"
      id="prompts-dialog"
      panelId="prompts-dialog-panel"
      title="Saved prompts"
      purpose="Saved prompts you send to a running session. To start a new session from a saved setup, use Schedule."
      onCancel={closeDialog}
      dirty={dirty}
    >
      <PromptsPanel
        onDirty={setDirty}
        onUse={
          target === "new"
            ? (text) => {
                newSessionResume.prompt = text;
                closeDialog();
              }
            : undefined
        }
      />
    </Dialog>
  );
}
