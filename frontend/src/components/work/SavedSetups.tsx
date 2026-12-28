/** What New keeps from 0.24 on its one screen (T-166, SPEC §12.2):
 *
 *   Saved setups ▾     beside the chips (W2): every template — a 0.24 one
 *                      included — with what it sets; picking one puts its
 *                      agent, folder, task and route into New, and Start
 *                      starts the same session it always did. "Manage
 *                      saved setups…" opens Templates.
 *   Save this setup…   in Start's split ▾ (W2): a name, then the chips, the
 *                      folder, the task and the route are kept as a
 *                      template (POST /api/templates, the same store).
 *   Saved prompts ▾    at the box's right end (W7): a saved prompt goes in
 *                      at the caret.
 *   Shared files ▾     at the box's right end: a shared file goes in as the
 *                      words a send would paste for it (POST
 *                      /api/hub/expand), so the agent gets its path.
 *   File it as a ticket…  in Start's split ▾ (I19): the box's words become
 *                      a ticket's brief (dialogs/NewTicketPane).
 *
 * The menus are ui/Menu, the buttons ui/Button and ui/Field; the template
 * store is lib/templates; the saved prompts lib/presets. */

import { useEffect, useState, type RefObject } from "react";
import { api } from "../../api/client";
import { Icon } from "../../icons";
import { useHub } from "../../lib/hub";
import { BUILTIN_PRESETS, type Preset } from "../../lib/presets";
import { hasSchedule, templateScheduleLine, type Template } from "../../lib/templates";
import { Button } from "../ui/Button";
import { Field } from "../ui/Field";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { insertSaved } from "../dialogs/newSession/PromptFold";
import { ChipMenu } from "./NewWorkWindow";

// ---- Saved setups ▾ ---------------------------------------------------------

/** What a setup's row says beside its name: the folder and the agent. */
export function setupDetail(t: Template): string {
  const leaf = (t.repo_path || "").replace(/[\\/]+$/, "").split(/[\\/]/).pop() || "";
  return [leaf || "no project", t.program || ""].filter(Boolean).join(" · ");
}

/** Its second line, only for one on a timer ("Weekdays at 21:00"). */
export function setupTimer(t: Template): string | undefined {
  return hasSchedule(t) ? templateScheduleLine(t) || "on a timer" : undefined;
}

/** The chip's entries: each setup (checked when it is the one in New), then
 * Manage. Empty: one line that says how to make one. */
export function setupEntries(templates: readonly Template[], active: string, onPick: (t: Template) => void, onManage: () => void): MenuEntry[] {
  const rows: MenuEntry[] = templates.map((t) => ({
    id: "setup:" + t.name,
    label: t.name,
    detail: setupDetail(t),
    sub: setupTimer(t),
    checked: t.name === active,
    onSelect: () => onPick(t),
  }));
  if (!rows.length) rows.push({ id: "none", label: "No saved setups yet", disabled: "Save this setup… (in the menu beside Start) keeps the one in New" });
  return [...rows, { kind: "group" }, { id: "manage", label: "Manage saved setups…", icon: "gear", onSelect: onManage }];
}

export function SavedSetupsChip({
  templates,
  active,
  onPick,
  onManage,
}: {
  templates: readonly Template[];
  active: string;
  onPick(t: Template): void;
  onManage(): void;
}) {
  const on = templates.some((t) => t.name === active);
  return (
    <ChipMenu
      id="new-setups-chip"
      label={on ? active : "Saved setups"}
      icon="star"
      title="Start from a setup you saved: its agent, folder, task and route"
      menuLabel="Saved setups"
      entries={setupEntries(templates, active, onPick, onManage)}
    />
  );
}

// ---- Save this setup… -------------------------------------------------------

/** Why the name cannot be saved, or "". The server keeps templates by name,
 * so a name another setup has would replace it. */
export function setupNameProblem(name: string, templates: readonly Template[]): string {
  const n = name.trim();
  if (!n) return "Give it a name.";
  if (templates.some((t) => t.name.toLowerCase() === n.toLowerCase())) return "Another saved setup has that name.";
  return "";
}

/** The row under the box while "Save this setup…" is open: a name, Save. */
export function SaveSetupRow({
  name,
  setName,
  problem,
  busy,
  onSave,
  onCancel,
}: {
  name: string;
  setName(v: string): void;
  problem: string;
  busy?: boolean;
  onSave(): void;
  onCancel(): void;
}) {
  return (
    <div className="nw-sched ss-save" id="new-save-setup">
      <Field label="Save this setup as" className="ss-name" value={name} onChange={setName} placeholder="e.g. Docs fix in acme-api" autoFocus />
      <span className="nw-grow muted ss-why">{name.trim() ? problem : "The agent, the folder, the task and the route"}</span>
      <Button size="sm" variant="quiet" onClick={onCancel}>
        Cancel
      </Button>
      <Button size="sm" variant="primary" id="new-save-setup-go" disabled={!!problem || busy} onClick={onSave}>
        {busy ? "Saving…" : "Save setup"}
      </Button>
    </div>
  );
}

// ---- At the box's right end: saved text, shared files ----------------------

/** A saved prompt's first words, for its row's second line. */
function clip(text: string): string {
  const one = text.replace(/\s+/g, " ").trim();
  return one.length > 64 ? one.slice(0, 63) + "…" : one;
}

/** Saved prompts ▾'s entries: your saved prompts, then the built-in ones. */
export function savedTextEntries(saved: readonly Preset[], onInsert: (p: Preset) => void): MenuEntry[] {
  const row = (p: Preset, k: string): MenuEntry => ({ id: k + p.name, label: p.name, sub: clip(p.prompt), onSelect: () => onInsert(p) });
  const out: MenuEntry[] = saved.map((p) => row(p, "u:"));
  if (saved.length && BUILTIN_PRESETS.length) out.push({ kind: "group" });
  return [...out, ...BUILTIN_PRESETS.map((p) => row(p, "b:"))];
}

/** The two small buttons at the box's right end, each with its words
 * (judge 6 newcomer 7: two unlabelled icons). `insert` puts words in at
 * the caret (or after what is there). */
export function BoxTools({
  boxRef,
  text,
  setText,
  saved,
  onInserted,
}: {
  boxRef: RefObject<HTMLTextAreaElement | null>;
  text: string;
  setText(t: string): void;
  saved: readonly Preset[];
  /** After each insert: the inserted words belong to the task already in
   * the box, so New keeps it one session (work/ManyLines keepOne). */
  onInserted?(): void;
}) {
  const savedMenu = useMenuTrigger<HTMLButtonElement>();
  const filesMenu = useMenuTrigger<HTMLButtonElement>();
  const hub = useHub(filesMenu.open);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (!err) return;
    const t = window.setTimeout(() => setErr(""), 5000);
    return () => window.clearTimeout(t);
  }, [err]);
  const insert = (words: string) => {
    const el = boxRef.current;
    const caret = el && document.activeElement === el ? { start: el.selectionStart, end: el.selectionEnd } : null;
    onInserted?.();
    setText(insertSaved(text, words, caret));
    window.setTimeout(() => boxRef.current?.focus(), 0);
  };
  const attach = async (ref: string) => {
    try {
      const r = await api<{ text: string }>("/api/hub/expand", { json: { text: ref } });
      insert(r.text || ref);
    } catch {
      setErr("Couldn't read that shared file; its code is in the box instead.");
      insert(ref);
    }
  };
  const items = (hub.data?.items || []).slice(0, 10);
  const fileEntries: MenuEntry[] = items.length
    ? items.map((it) => ({ id: it.id, label: it.name, detail: it.ref, onSelect: () => void attach(it.ref) }))
    : [{ id: "none", label: hub.data ? "Nothing in Shared files yet" : "Reading Shared files…", disabled: hub.data ? "empty" : "a moment" }];
  return (
    <span className="ss-tools">
      <Button size="sm" variant="quiet" icon="edit" id="new-saved-text" aria-label="Insert a saved prompt" title="Put one of your saved prompts in the box, where the caret is" {...savedMenu.triggerProps}>
        Saved prompts
      </Button>
      {savedMenu.open && <Menu {...savedMenu.menuProps} label="Insert a saved prompt" align="end" width={340} entries={savedTextEntries(saved, (p) => insert(p.prompt))} />}
      <Button size="sm" variant="quiet" icon="shared" id="new-shared-files" aria-label="Attach from Shared files" title="Attach from Shared files: the agent gets its path" {...filesMenu.triggerProps}>
        Shared files
      </Button>
      {filesMenu.open && <Menu {...filesMenu.menuProps} label="Attach from Shared files" align="end" width={300} entries={fileEntries} />}
      {err ? (
        <span className="ss-err" role="alert">
          <Icon name="x" size={12} /> {err}
        </span>
      ) : null}
    </span>
  );
}

// ---- Start ▾'s extra rows ----------------------------------------------------

/** The rows Start's split ▾ gains under its two ways to keep the task. */
export function keepEntries(o: { onSaveSetup(): void; onFileTicket(): void; several: boolean }): MenuEntry[] {
  return [
    { kind: "group" },
    { id: "save-setup", label: "Save this setup…", icon: "star", onSelect: o.onSaveSetup },
    ...(o.several ? [] : [{ id: "ticket", label: "File it as a ticket…", icon: "incoming" as const, onSelect: o.onFileTicket }]),
  ];
}
