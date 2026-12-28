/** ui/Picker — THE select (SPEC §4.7): agent, account, model, folder,
 * branch, device, route, base branch. A 32 px field showing the value with
 * its logo or icon; pressed, it opens a list on the Menu's surface and row
 * (float.css):
 *
 *   1. a search row first ("Find an agent…"), which has focus,
 *   2. the usable items,
 *   3. the not-usable ones folded into one row ("Not installed · 38 more",
 *      press it to unfold them; each says "Install…"); a search shows the
 *      ones that match under the same group label,
 *   4. a footer action ("Add your own agent…").
 *
 * Keys: type to filter (best match first: the name starting with what you
 * typed, then a word in it, then anywhere), ↑ ↓ move, Enter picks, Esc
 * clears the search and then closes, Tab closes. Digits 0–9 pick a numbered
 * item while the search is empty — on the open list or on the focused
 * field (`numbered` numbers the usable items 1–9 then 0; an item's own
 * `digit` wins). Any other letter typed on the field opens the list with it.
 *
 * Roles: the field is a button with aria-haspopup="listbox"; the search is
 * a combobox whose aria-activedescendant follows the active row; the rows
 * are options.
 *
 *   <Picker label="Agent" value={agent} onChange={setAgent}
 *     items={installed} searchPlaceholder="Find an agent…"
 *     unusable={{ label: "Not installed", items: rest, detail: "Install…", onPick: install }}
 *     footer={{ label: "Add your own agent…", icon: "plus", onSelect: addOwn }} />
 *
 * `PickerList` is the open list alone, for a trigger of your own (the
 * ChipPicker's More ▾). */

import { useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Icon, type IconName } from "../../icons";
import { Kbd } from "./Kbd";
import { controlNaming, useRowLabels } from "./Row";
import {
  FLOAT_TREE_ATTR,
  inLayer,
  inTree,
  useDismiss,
  useFloatPosition,
  useIsoLayoutEffect,
  useReturnFocus,
  useTreeId,
  type Anchor,
} from "./placement";
import "./float.css";
import "./form.css";

export type PickerItem = {
  id: string;
  label: string;
  icon?: IconName;
  /** A logo node for the icon column and the field (`<AgentLogo size={16}>`). */
  logo?: ReactNode;
  /** Muted words on the right ("Signed in", "main"). */
  detail?: string;
  /** Why it cannot be picked now; dims it and shows as its detail. */
  disabled?: string;
  /** The row's tooltip (what an <option title> said): the whole of a long
   * label the list cuts, or a hint about the choice. */
  title?: string;
  /** More words the search matches ("yolo", the provider id). */
  keywords?: string[];
  /** The digit (0–9) that picks it. */
  digit?: number;
  /** The heading it sits under while nothing is searched ("Your routes"):
   * one heading where the group changes from the row before. */
  group?: string;
  /** A second, muted line under the name (a route's "What it does"); the
   * search matches it too. */
  sub?: string;
};

export type PickerUnusable = {
  /** The group's name: "Not installed", "Signed out". */
  label: string;
  items: PickerItem[];
  /** Each row's detail: "Install…". */
  detail?: string;
  /** Picking one (to install it, sign in…). Left out, they only show. */
  onPick?(item: PickerItem): void;
};

export type PickerFooter = { label: string; icon?: IconName; onSelect(): void };

/** How well `item` matches `q`: 0 its name starts with it, 1 a word of the
 * name does, 2 the name holds it, 3 its id or a keyword does, 4 its second
 * line does; -1 no match. */
export function pickerRank(item: PickerItem, q: string): number {
  const s = q.trim().toLowerCase();
  if (!s) return 0;
  const name = item.label.toLowerCase();
  if (name.startsWith(s)) return 0;
  if (name.split(/[\s\-_/.·]+/).some((w) => w.startsWith(s))) return 1;
  if (name.includes(s)) return 2;
  if (item.id.toLowerCase().includes(s) || (item.keywords ?? []).some((k) => k.toLowerCase().includes(s))) return 3;
  if (item.sub && item.sub.toLowerCase().includes(s)) return 4;
  return -1;
}

/** The items that match `q`, best first, in their own order within a rank. */
export function filterPicker(items: PickerItem[], q: string): PickerItem[] {
  if (!q.trim()) return items;
  return items
    .map((item, i) => ({ item, i, r: pickerRank(item, q) }))
    .filter((x) => x.r >= 0)
    .sort((a, b) => a.r - b.r || a.i - b.i)
    .map((x) => x.item);
}

/** Each item's digit: its own, else (when `numbered`) 1–9 then 0 in order
 * for items without one. */
export function pickerDigits(items: PickerItem[], numbered = false): Map<string, number> {
  const out = new Map<string, number>();
  const taken = new Set<number>();
  for (const it of items) if (it.digit !== undefined) (out.set(it.id, it.digit), taken.add(it.digit));
  if (numbered) {
    const free = [1, 2, 3, 4, 5, 6, 7, 8, 9, 0].filter((d) => !taken.has(d));
    for (const it of items) {
      if (out.has(it.id) || it.disabled) continue;
      const d = free.shift();
      if (d === undefined) break;
      out.set(it.id, d);
    }
  }
  return out;
}

/** The item a digit picks, or undefined. */
export function itemForDigit(items: PickerItem[], digits: Map<string, number>, key: string): PickerItem | undefined {
  if (!/^[0-9]$/.test(key)) return undefined;
  const d = Number(key);
  return items.find((it) => digits.get(it.id) === d && !it.disabled);
}

/** The words of the folded not-usable row: "Not installed · 38 more". */
export function unusableFoldLabel(u: PickerUnusable): string {
  return `${u.label} · ${u.items.length} more`;
}

type Entry =
  | { kind: "item"; item: PickerItem }
  | { kind: "unusable"; item: PickerItem }
  | { kind: "expand" }
  | { kind: "foot" };

/** What the open list shows for a query: the usable matches, then the
 * not-usable fold (empty query) or matches (a query), then the footer. */
export function pickerEntries(
  items: PickerItem[],
  unusable: PickerUnusable | undefined,
  q: string,
  expanded: boolean,
  footer?: PickerFooter,
): { entries: Entry[]; unusableLabelAt: number } {
  const entries: Entry[] = filterPicker(items, q).map((item) => ({ kind: "item" as const, item }));
  let unusableLabelAt = -1;
  if (unusable && unusable.items.length) {
    if (!q.trim() && !expanded) entries.push({ kind: "expand" });
    else {
      const more = filterPicker(unusable.items, q);
      if (more.length) unusableLabelAt = entries.length;
      for (const item of more) entries.push({ kind: "unusable", item });
    }
  }
  if (footer) entries.push({ kind: "foot" });
  return { entries, unusableLabelAt };
}

export type PickerCloseReason = "select" | "escape" | "outside" | "tab";

export type PickerListProps = {
  /** The list's name ("Agent"). */
  label: string;
  items: PickerItem[];
  unusable?: PickerUnusable;
  footer?: PickerFooter;
  value?: string | null;
  onPick(id: string): void;
  onClose(reason: PickerCloseReason): void;
  anchor: Anchor;
  searchPlaceholder?: string;
  /** What the search starts with (a letter typed on the field). */
  initialQuery?: string;
  numbered?: boolean;
  /** At least this wide (the field's width); held between 260 and 340. */
  minWidth?: number;
  id?: string;
};

/** The open list. Mount it to open it; it calls `onClose` and the owner
 * unmounts it. */
export function PickerList(props: PickerListProps) {
  const { label, items, unusable, footer, value, onPick, onClose, anchor, numbered } = props;
  const tree = useTreeId();
  const auto = useId();
  const id = props.id ?? auto;
  const surface = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const [q, setQ] = useState(props.initialQuery ?? "");
  const [expanded, setExpanded] = useState(false);
  const digits = useMemo(() => pickerDigits(items, numbered), [items, numbered]);
  const { entries, unusableLabelAt } = pickerEntries(items, unusable, q, expanded, footer);

  const firstActive = () => {
    if (!q.trim()) {
      const cur = entries.findIndex((e) => e.kind === "item" && e.item.id === value);
      if (cur >= 0) return cur;
    }
    const usable = entries.findIndex((e) => e.kind !== "item" || !e.item.disabled);
    return usable;
  };
  const [active, setActive] = useState(firstActive);
  // A new query starts at its best match.
  const lastQ = useRef(q);
  if (lastQ.current !== q) {
    lastQ.current = q;
    const i = entries.findIndex((e) => e.kind !== "item" || !e.item.disabled);
    if (i !== active) setActive(i);
  }

  useDismiss({ tree, anchor, onOutside: () => onClose("outside"), onEscape: () => onClose("escape") });
  useReturnFocus((el) => inTree(el, tree), anchor);
  const { style, placement } = useFloatPosition(anchor, surface, { side: "bottom", align: "start", gap: 4 });

  const placed = placement !== null;
  useIsoLayoutEffect(() => {
    if (placed) input.current?.focus({ preventScroll: true });
  }, [placed]);

  const rowId = (i: number) => `${id}-r${i}`;
  useEffect(() => {
    if (active < 0 || typeof document === "undefined") return;
    document.getElementById(rowId(active))?.scrollIntoView?.({ block: "nearest" });
  }, [active, expanded]);

  const activate = (i: number) => {
    const e = entries[i];
    if (!e) return;
    if (e.kind === "item") {
      if (e.item.disabled) return;
      onClose("select");
      onPick(e.item.id);
    } else if (e.kind === "unusable") {
      if (!unusable?.onPick) return;
      onClose("select");
      unusable.onPick(e.item);
    } else if (e.kind === "expand") {
      setExpanded(true);
      // The first not-usable row takes the place of the fold row.
      setActive(i);
    } else {
      onClose("select");
      footer?.onSelect();
    }
  };

  const move = (step: 1 | -1) => {
    const n = entries.length;
    if (!n) return;
    let i = active;
    for (let k = 0; k < n; k++) {
      i = (((i + step) % n) + n) % n;
      const e = entries[i];
      if (e.kind !== "item" || !e.item.disabled) break;
    }
    setActive(i);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLInputElement>) => {
    let handled = true;
    if (e.key === "ArrowDown") move(1);
    else if (e.key === "ArrowUp") move(-1);
    else if (e.key === "Enter") activate(active);
    else if (e.key === "Escape") {
      if (q) setQ("");
      else onClose("escape");
    } else if (e.key === "Tab") onClose("tab");
    else if (!q && !e.ctrlKey && !e.metaKey && !e.altKey && itemForDigit(items, digits, e.key)) {
      const it = itemForDigit(items, digits, e.key)!;
      onClose("select");
      onPick(it.id);
    } else handled = false;
    if (handled) {
      e.preventDefault();
      e.stopPropagation();
    }
  };

  const row = (i: number, content: ReactNode, cls: string, extra: Record<string, unknown> = {}) => (
    <div
      key={i + "-" + cls}
      id={rowId(i)}
      role="option"
      aria-selected={active === i}
      className={"mf-mrow" + (active === i ? " is-active" : "") + cls}
      onPointerMove={(ev) => {
        if (ev.pointerType === "mouse" && active !== i) setActive(i);
      }}
      onMouseDown={(ev) => ev.preventDefault()}
      onClick={() => activate(i)}
      {...extra}
    >
      {content}
    </div>
  );

  const itemContent = (it: PickerItem, detail?: string, checked?: boolean) => {
    const d = digits.get(it.id);
    const right = it.disabled ?? detail ?? it.detail;
    return (
      <>
        <span className="mf-mrow-ic" aria-hidden="true">
          {it.logo ?? (it.icon ? <Icon name={it.icon} size={14} /> : null)}
        </span>
        <span className="mf-mrow-label">
          {it.label}
          {it.sub ? <span className="mf-mrow-sub2">{it.sub}</span> : null}
        </span>
        {right ? <span className="mf-mrow-detail">{right}</span> : null}
        {checked ? <Icon name="check" size={14} className="mf-mrow-sub" /> : null}
        {d !== undefined && !q ? (
          <kbd className="mf-mrow-key" aria-hidden="true">
            {d}
          </kbd>
        ) : null}
      </>
    );
  };

  const body: ReactNode[] = [];
  const footRow: ReactNode[] = [];
  entries.forEach((e, i) => {
    const before = entries[i - 1];
    if (e.kind === "item" && e.item.group && !q.trim() && (before?.kind !== "item" || before.item.group !== e.item.group)) {
      body.push(
        <div key={"g-" + e.item.group} className="mf-mlabel" role="presentation">
          {e.item.group}
        </div>,
      );
    }
    if (i === unusableLabelAt && unusable) {
      body.push(
        <div key="u-label" className="mf-mlabel" role="presentation">
          {unusable.label}
        </div>,
      );
    }
    if (e.kind === "item") {
      const checked = e.item.id === value;
      body.push(
        row(i, itemContent(e.item, undefined, checked), (e.item.disabled ? " is-disabled" : "") + (checked ? " is-checked" : "") + (e.item.sub ? " has-sub" : ""), {
          "aria-disabled": e.item.disabled ? true : undefined,
          "aria-label": [e.item.label, e.item.disabled ?? e.item.detail, e.item.sub].filter(Boolean).join(", "),
          title: e.item.title,
        }),
      );
    } else if (e.kind === "unusable") {
      body.push(
        row(i, itemContent(e.item, unusable?.detail), unusable?.onPick ? "" : " is-disabled", {
          "aria-label": [e.item.label, unusable?.label, unusable?.detail].filter(Boolean).join(", "),
          title: e.item.title,
        }),
      );
    } else if (e.kind === "expand" && unusable) {
      body.push(
        row(
          i,
          <>
            <span className="mf-mrow-ic" aria-hidden="true" />
            <span className="mf-mrow-label">{unusableFoldLabel(unusable)}</span>
            <Icon name="chev-d" size={12} className="mf-mrow-sub" />
          </>,
          " ui-picker-fold",
          { "aria-expanded": false },
        ),
      );
    } else if (e.kind === "foot" && footer) {
      footRow.push(
        row(
          i,
          <>
            <span className="mf-mrow-ic" aria-hidden="true">
              {footer.icon ? <Icon name={footer.icon} size={14} /> : null}
            </span>
            <span className="mf-mrow-label">{footer.label}</span>
          </>,
          " ui-picker-action",
        ),
      );
    }
  });
  const nothing = !entries.some((e) => e.kind === "item" || e.kind === "unusable" || e.kind === "expand");

  // Rows with a sentence under the name get the full width at once.
  const width = props.items.some((it) => it.sub) ? 340 : Math.min(340, Math.max(260, props.minWidth ?? 0));
  return inLayer(
    <div
      ref={surface}
      className="mf-float mf-menu ui-picker-menu"
      data-side={placement?.side}
      {...{ [FLOAT_TREE_ATTR]: tree }}
      style={{ ...style, width }}
    >
      <div className="ui-picker-search">
        <Icon name="search" size={14} />
        <input
          ref={input}
          type="text"
          role="combobox"
          aria-label={props.searchPlaceholder ?? "Find"}
          aria-expanded={true}
          aria-controls={id}
          aria-autocomplete="list"
          aria-activedescendant={active >= 0 ? rowId(active) : undefined}
          placeholder={props.searchPlaceholder ?? "Find…"}
          value={q}
          spellCheck={false}
          autoComplete="off"
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={onKeyDown}
        />
        {!q && digits.size ? <Kbd>0–9</Kbd> : null}
      </div>
      <div id={id} role="listbox" aria-label={label} className="ui-picker-box">
        <div ref={list} className="ui-picker-list" role="presentation">
          {body}
          {nothing ? <div className="ui-picker-none">{q.trim() ? `Nothing matches “${q.trim()}”` : "Nothing to pick yet"}</div> : null}
        </div>
        {footRow.length ? (
          <div className="ui-picker-foot" role="presentation">
            {footRow}
          </div>
        ) : null}
      </div>
    </div>,
  );
}

export type PickerProps = {
  /** What is picked ("Agent"): the field's and the list's name. */
  label?: string;
  items: PickerItem[];
  unusable?: PickerUnusable;
  footer?: PickerFooter;
  value: string | null;
  onChange(id: string): void;
  /** The field's words with nothing picked ("Choose an agent"). */
  placeholder?: string;
  searchPlaceholder?: string;
  numbered?: boolean;
  disabled?: boolean;
  /** Hold open/closed yourself (else the picker keeps it). */
  open?: boolean;
  onOpenChange?(open: boolean): void;
  id?: string;
  className?: string;
  /** A tooltip on the field (what a native select's `title` said). */
  title?: string;
  /** The field holds a value that will not save (its error is shown under it). */
  invalid?: boolean;
};

export function Picker(props: PickerProps) {
  const { label, items, unusable, value, onChange, numbered, disabled } = props;
  const row = useRowLabels();
  const field = useRef<HTMLButtonElement>(null);
  const [ownOpen, setOwnOpen] = useState(false);
  const [seed, setSeed] = useState("");
  const open = props.open ?? ownOpen;
  const setOpen = (v: boolean) => {
    if (props.open === undefined) setOwnOpen(v);
    props.onOpenChange?.(v);
  };
  const listId = useId();
  const digits = useMemo(() => pickerDigits(items, numbered), [items, numbered]);
  const picked = items.find((i) => i.id === value) ?? unusable?.items.find((i) => i.id === value);

  const onKeyDown = (e: KeyboardEvent<HTMLButtonElement>) => {
    if (disabled || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      setSeed("");
      setOpen(true);
      return;
    }
    const it = itemForDigit(items, digits, e.key);
    if (it) {
      e.preventDefault();
      onChange(it.id);
      return;
    }
    if (e.key.length === 1 && e.key !== " ") {
      e.preventDefault();
      setSeed(e.key);
      setOpen(true);
    }
  };

  const naming = controlNaming({ label: undefined }, row);
  // The name starts with the words on the field, the value it shows, and
  // then says what it is for ("Claude Code, Default agent"): a screen reader
  // says what is chosen, and a person who speaks a control by the words they
  // see on it reaches it (SPEC §15.1, label in name).
  const valueId = useId();
  const shown = picked?.label ?? props.placeholder ?? "Choose…";
  const labelledBy = naming["aria-labelledby"] ? valueId + " " + naming["aria-labelledby"] : undefined;
  return (
    <>
      <button
        ref={field}
        id={props.id}
        type="button"
        className={"ui-picker" + (props.className ? " " + props.className : "")}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={open ? listId : undefined}
        aria-labelledby={labelledBy}
        aria-describedby={naming["aria-describedby"]}
        aria-label={naming["aria-labelledby"] ? undefined : [shown, label].filter(Boolean).join(", ") || undefined}
        disabled={disabled}
        title={props.title}
        aria-invalid={props.invalid ? true : undefined}
        onClick={() => {
          setSeed("");
          setOpen(!open);
        }}
        onKeyDown={onKeyDown}
      >
        {picked?.logo || picked?.icon ? (
          <span className="ui-picker-lead">{picked.logo ?? <Icon name={picked.icon!} size={14} />}</span>
        ) : null}
        <span id={valueId} className={"ui-picker-value" + (picked ? "" : " is-empty")}>
          {shown}
        </span>
        <Icon name="chev-d" size={12} />
      </button>
      {open ? (
        <PickerList
          id={listId}
          label={label ?? "Choose"}
          items={items}
          unusable={unusable}
          footer={props.footer}
          value={value}
          numbered={numbered}
          searchPlaceholder={props.searchPlaceholder}
          initialQuery={seed}
          anchor={{ ref: field }}
          minWidth={field.current?.offsetWidth}
          onPick={onChange}
          onClose={() => setOpen(false)}
        />
      ) : null}
    </>
  );
}
