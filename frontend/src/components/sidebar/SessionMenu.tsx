/** The per-session menu's items (lib/sessionMenu), drawn by ui/Menu: the
 * sidebar row's ⋯ and right-click (RowMenu mounts a ui/Menu for a
 * <SessionMenu> child) and, as a plain list of the same rows, inside the
 * pane header's ⋯ popover.
 *
 * The model's groups become Menu groups (Work, Ship, Session under their
 * small labels), the rare items fold into a "More" submenu, and Close and
 * Delete come last behind a hairline. Delete asks first in a ui/Confirm,
 * mounted on its own so it outlives the menu that opened it. */

import { shortReason } from "../../lib/menuReason";
import { useState, type MouseEvent, type ReactNode, type RefObject } from "react";
import { createRoot } from "react-dom/client";
import type { MenuItem as SessionItem, SessionMenuModel } from "../../lib/sessionMenu";
import type { EndingKind } from "../../state/store";
import { Confirm } from "../ui/Confirm";
import { askDelete } from "./DeleteConfirm";
import type { DeleteHow } from "../../lib/sessionActions";
import { MenuRowContent, menuRowClass, type MenuEntry, type MenuItem } from "../ui/Menu";

/** "Closing…" / "Deleting…": what a row says while its end is in flight. */
export function endingLabel(kind: EndingKind): string {
  return kind === "closing" ? "Closing…" : "Deleting…";
}

/** The menu while the session's Close or Delete is in flight: both ends
 * greyed, saying so, so a second try never hits a session already going. */
export function withEnding(model: SessionMenuModel, kind: EndingKind | undefined): SessionMenuModel {
  if (!kind) return model;
  const off = (it: SessionItem): SessionItem =>
    it.key === "close" || it.key === "delete"
      ? { ...it, disabled: true, confirm: undefined, note: endingLabel(kind), title: endingLabel(kind) }
      : it;
  return {
    ...model,
    groups: model.groups.map((g) => (g.id === "danger" ? { ...g, items: g.items.map(off) } : g)),
  };
}

export interface SessionMenuProps {
  model: SessionMenuModel;
  /** The session's Close / Delete in flight: both ends greyed, saying so. */
  ending?: EndingKind;
  /** After an item ran (the pane's popover closes). */
  onDone?: () => void;
  /** A Delete refused because other sessions hold the folder. */
  onInUse?: (titles: string[]) => void;
  /** The session's shown name, for Delete's question ("Delete api-auth?"). */
  name?: string;
}

export { shortReason };

/** A note short enough to sit on the row's right as its muted detail
 * ("on every prompt", "moving…"). Longer notes explain the verb; a menu row
 * has room for a word or two, not a sentence. */
const DETAIL_MAX = 24;

/** Ask before Delete: a ui/Confirm in a root of its own, so it stays up
 * after the menu that opened it has closed. A session's Delete asks the one
 * Delete question (./DeleteConfirm: the branch's unmerged commits and the
 * box to delete it anyway); anything else asks with its own line. */
export function confirmDelete(item: SessionItem, name: string | undefined, onYes: (how?: DeleteHow) => void, row?: { title: string; branch?: string; in_place?: boolean }) {
  if (typeof document === "undefined") return;
  const verb = item.label.replace(/…$/, "");
  if (item.key === "delete" && row) {
    askDelete([row.title], [row], name ? verb + " " + name + "?" : verb + " this session?", verb === "Delete" ? "Delete session" : verb, (deleteBranch, risks, checked) =>
      onYes({ deleteBranch, risks, checked })
    );
    return;
  }
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  const done = () => {
    root.unmount();
    host.remove();
  };
  // Focus lands on "Keep it", never on the dialog (where Enter runs the
  // verb): a second Enter after the menu's never deletes.
  const keep = {
    get current() {
      const all = document.querySelectorAll<HTMLElement>(".ui-confirm .ui-dlg-cancel");
      return all[all.length - 1] ?? null;
    },
  } as RefObject<HTMLElement | null>;
  root.render(
    <Confirm
      title={name ? verb + " " + name + "?" : verb + " this session?"}
      body={item.confirm}
      verb={verb === "Delete" ? "Delete session" : verb}
      destructive
      initialFocus={keep}
      onCancel={done}
      onConfirm={() => {
        done();
        onYes();
      }}
    />,
  );
}

/** Runs an item: Delete asks first; a refused Delete names who holds the
 * folder (onInUse). */
function runner({ onInUse, onDone, name }: Pick<SessionMenuProps, "onInUse" | "onDone" | "name">) {
  const go = (it: SessionItem, how?: DeleteHow) => {
    const r = it.run(how);
    if (it.key === "delete" && r && typeof (r as Promise<unknown>).then === "function")
      void (r as Promise<unknown>).then((res) => {
        const inUse = (res as { inUse?: string[] } | null)?.inUse;
        if (inUse) onInUse?.(inUse);
      });
  };
  return (it: SessionItem) => {
    if (it.disabled) return;
    onDone?.();
    if (it.confirm) confirmDelete(it, name, (how) => go(it, how), it.row);
    else go(it);
  };
}

/** One model item as a ui/Menu row. */
function toEntry(it: SessionItem, run: (it: SessionItem) => void): MenuItem {
  const note = it.note && it.note.length <= DETAIL_MAX ? it.note : undefined;
  return {
    id: it.key,
    label: it.label,
    icon: it.icon ?? (it.external ? "external" : undefined),
    checked: it.checked,
    detail: it.disabled ? undefined : note,
    // A disabled row says why in its detail; a second line beside a long
    // reason wraps a word per line, so it goes.
    sub: it.disabled ? undefined : it.sub,
    shortcut: it.keys,
    disabled: it.disabled ? shortReason(it.note || it.title || "") : undefined,
    danger: it.danger,
    // Move to ›: the computers (devices/MoveToMenu), one level in.
    submenu: it.submenu && !it.disabled ? it.submenu : undefined,
    onSelect: () => run(it),
  };
}

/** The three moves' keys in the model: to another computer, to a folder, to
 * another repo. */
const MOVES = ["moveToDevice", "move", "moveToRepo"] as const;

/** The rare ones of Work, Ship and Session: the row's ⋯ draws them first
 * under More, so the open menu is twelve rows, not nineteen (whole-day
 * judge, fault 18). Nothing is taken away: each is one level in. */
export const ROW_RARE = ["queue", "checklist", "popout", "pause", "couldntDo"] as const;

/** The three moves as ONE "Move to ›" (whole-day judge, fault 18: "Move to",
 * "Move to a folder…" and "Move to repo…" side by side read as three verbs):
 * your computers first (devices/MoveToMenu's rows), then A folder… and
 * Another project…, the words the pane's ⋯ uses (lib/paneHeader). Null when
 * the session has none of them. */
export function moveToEntry(items: SessionItem[], run: (it: SessionItem) => void): MenuItem | null {
  const by = new Map(items.map((it) => [it.key, it]));
  const dev = by.get("moveToDevice");
  const computers: MenuEntry[] = dev?.submenu && !dev.disabled ? dev.submenu : [];
  const words: Record<string, string> = { move: "A folder…", moveToRepo: "Another project…" };
  const folders = (["move", "moveToRepo"] as const)
    .map((k) => by.get(k))
    .filter((it): it is SessionItem => !!it)
    .map((it) => ({ ...toEntry(it, run), label: words[it.key] }));
  const rows: MenuEntry[] = [...computers, ...(computers.length && folders.length ? [{ kind: "group" as const }] : []), ...folders];
  if (!rows.length) return null;
  return { id: "move-to", label: "Move to", icon: "k-move", submenu: rows };
}

/** The model as ui/Menu entries: its groups under their labels, More as a
 * submenu, then Close and Delete behind a hairline (Delete, the danger row,
 * last of all). */
export function sessionMenuEntries(props: SessionMenuProps): MenuEntry[] {
  const model = withEnding(props.model, props.ending);
  const run = runner(props);
  const out: MenuEntry[] = [];
  const rare: SessionItem[] = [];
  for (const g of model.groups.filter((g) => g.id !== "danger")) {
    const items = g.items.filter((it) => {
      if (!(ROW_RARE as readonly string[]).includes(it.key)) return true;
      rare.push(it);
      return false;
    });
    if (!items.length) continue;
    out.push({ kind: "group", label: g.label || undefined });
    let moved = false;
    for (const it of items) {
      if ((MOVES as readonly string[]).includes(it.key)) {
        if (moved) continue;
        moved = true;
        const move = moveToEntry(items, run);
        if (move) out.push(move);
        continue;
      }
      out.push(toEntry(it, run));
    }
  }
  const more = [...rare, ...model.more];
  if (more.length) {
    out.push({ kind: "group" });
    out.push({ id: "more", label: "More", submenu: more.map((it) => toEntry(it, run)) });
  }
  const danger = model.groups.find((g) => g.id === "danger");
  if (danger) {
    out.push({ kind: "group" });
    for (const it of danger.items) out.push(toEntry(it, run));
  }
  return out;
}

/** The same rows as a plain list, for a host that draws its own floating
 * surface (the pane header's ⋯ popover). More unfolds in place; the list
 * scrolls inside the host's placed height (SessionMenu.css .sm-list). */
export function SessionMenu(props: SessionMenuProps) {
  // The one submenu unfolded in place (More, or Move to), by id.
  const [openSub, setOpenSub] = useState<string | null>(null);
  const entries = sessionMenuEntries(props);
  const click = (it: MenuItem) => (e: MouseEvent) => {
    e.stopPropagation();
    if (it.submenu) setOpenSub((v) => (v === (it.id ?? it.label) ? null : it.id ?? it.label));
    else if (!it.disabled) it.onSelect?.();
  };
  const row = (it: MenuItem) => (
    <button
      key={it.id ?? it.label}
      type="button"
      role="menuitem"
      data-menu={it.id}
      className={menuRowClass(it)}
      aria-disabled={it.disabled ? true : undefined}
      aria-expanded={it.submenu ? openSub === (it.id ?? it.label) : undefined}
      onClick={click(it)}
    >
      <MenuRowContent item={it.submenu ? { ...it, submenu: undefined } : it} chevron={!!it.submenu} />
    </button>
  );
  // Groups in order; danger rows last behind a hairline, as ui/Menu does.
  const body: ReactNode[] = [];
  const danger: MenuItem[] = [];
  let sep = "none"; // "none" · "line" · a group's label
  let any = false;
  for (const e of entries) {
    if (e.kind === "group") {
      sep = e.label ?? "line";
      continue;
    }
    if (e.danger) {
      danger.push(e);
      continue;
    }
    if (sep !== "none") {
      if (sep === "line") {
        if (any) body.push(<div key={"s" + body.length} role="separator" className="mf-msep" />);
      } else
        body.push(
          <div key={"l" + body.length} className="mf-mlabel" aria-hidden="true">
            {sep}
          </div>,
        );
      sep = "none";
    }
    any = true;
    body.push(row(e));
    if (e.submenu && openSub === (e.id ?? e.label))
      for (const s of e.submenu) if (s.kind !== "group") body.push(row(s));
  }
  // Close and Delete… pinned at the foot while the rest scrolls, so the two
  // ends are never below the fold of a short window.
  return (
    <div role="none" className="sm-list">
      {body}
      {danger.length > 0 && (
        <div role="none" className="sm-list-foot">
          {any && <div role="separator" className="mf-msep" />}
          {danger.map(row)}
        </div>
      )}
    </div>
  );
}
