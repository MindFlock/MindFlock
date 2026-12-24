/** The ⏩ picker — what the pane head's ⏩ button opens (and Ctrl+K F, the
 * row › menu's "Fast-track…" and the palette open on the same button):
 *
 *   Off / Commit / Push / Open a PR / Merge when green
 *        how far MindFlock carries the session once its agent is done
 *        (POST /api/instances/{t}/lane — the API's word for the target)
 *   Ask me before it ships
 *        a toggle on the same call: stop one step short, wait in the bell
 *
 * Every item acts right away through the server; nothing is typed into the
 * agent. The current target is ticked and the highlight starts on it.
 * Body-mounted and fixed (the pane head scrolls sideways and would clip it),
 * keyboard-first: arrows, Enter, Esc and each item's letter. The menu keeps
 * the focus and names the highlighted item with `aria-activedescendant`. Its
 * id is in the keymap's MODAL_DOM_IDS, so a Delete or Ctrl+W pressed while it
 * is open can never end the session behind it.
 *
 * Doing ONE step by hand is not here: that is the Commit… / Push / Make PR
 * button beside ⏩, which stays the guided manual ladder.
 *
 * While the session's STOPS decide (its flight is built, waiting to take off,
 * or flying — laneActions `flightDecides`), the rungs are not offered: a
 * chain that ends in Push will push whatever ⏩ says, so the picker says how
 * far the stops go ("This session's stops go as far as Push", laneActions
 * `flightReach`) and offers "Edit its stops" (its Flight tab) and "Open in the
 * Sky" instead. */

import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useFlights, useInstances } from "../../state/queries";
import { useUi } from "../../state/store";
import {
  ASK_FIRST_DESC,
  ASK_FIRST_LABEL,
  fastTrackModel,
  flightDecides,
  flightReach,
  pickFastTrack,
  type Lane,
} from "../../lib/laneActions";
import { toast } from "../../lib/toast";
import { Icon } from "../../icons";

/** One row of the picker: a rung, or the ask-first toggle — or, while the
 * session's stops decide, a door to them (its Flight tab, the Sky). */
type Entry = { kind: "lane"; lane: Lane } | { kind: "ask" } | { kind: "stops" } | { kind: "sky" };

export function FastTrackMenu({
  title,
  anchor,
  onClose,
}: {
  title: string;
  anchor: HTMLElement;
  /** `refocus`: give the keyboard back to the pane's terminal (Esc). */
  onClose(refocus: boolean): void;
}) {
  const { data: rows } = useInstances();
  const name = useUi((s) => s.aliases[title]) || title;
  const inst = (rows || []).find((r) => r.title === title && !r.device) ||
    (rows || []).find((r) => r.title === title);
  const model = useMemo(() => fastTrackModel(inst || {}), [inst]);
  // The session's stops decide while its flight is on (not the rungs).
  const flightRow = inst && flightDecides(inst.flight) ? inst.flight : null;
  const { data: flights } = useFlights(!!flightRow);
  const flightSteps = flightRow ? (flights || []).find((f) => f.id === flightRow.id)?.steps : undefined;
  const reach = useMemo(() => (flightRow ? flightReach(flightRow, flightSteps) : null), [flightRow, flightSteps]);
  const entries: Entry[] = useMemo(
    () =>
      reach
        ? [{ kind: "stops" as const }, { kind: "sky" as const }]
        : [...model.items.map((i) => ({ kind: "lane" as const, lane: i.lane })), { kind: "ask" as const }],
    [model, reach]
  );
  // The highlight starts on the current target — what Enter would re-affirm.
  const [selAt, setSel] = useState(() =>
    flightRow
      ? 0
      : Math.max(
          0,
          model.items.findIndex((i) => i.current)
        )
  );
  // The rows can change under an open picker (a flight lands or ends).
  const sel = Math.min(selAt, entries.length - 1);
  const menuRef = useRef<HTMLDivElement | null>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const uid = useId();
  const itemId = (i: number) => uid + "-item-" + i;

  // The keyboard belongs to the picker while it is open — arrows and letters
  // pressed next must not go on into the agent's terminal.
  useEffect(() => {
    menuRef.current?.focus({ preventScroll: true });
  }, []);

  // Under the button, right edges aligned; clamped to the window. A pane low
  // in the grid has little room below its head, so the picker opens UPWARD
  // when it doesn't fit below and there is more room above; whatever still
  // doesn't fit scrolls rather than running off the screen.
  const placeRef = useRef<() => void>(() => {});
  placeRef.current = () => {
    const m = menuRef.current;
    if (!m) return;
    const r = anchor.getBoundingClientRect();
    m.style.maxHeight = "none";
    const natural = m.scrollHeight;
    const below = window.innerHeight - r.bottom - 18;
    const above = r.top - 18;
    if (natural > below && above > below) {
      const h = Math.min(natural, above);
      m.style.top = Math.max(8, Math.round(r.top - 6 - h)) + "px";
      m.style.maxHeight = h + "px";
    } else {
      const top = Math.round(r.bottom + 6);
      m.style.top = top + "px";
      m.style.maxHeight = Math.max(160, window.innerHeight - top - 12) + "px";
    }
    let left = r.right - m.offsetWidth + 10;
    left = Math.min(left, window.innerWidth - m.offsetWidth - 8);
    m.style.left = Math.max(8, left) + "px";
  };
  useLayoutEffect(() => placeRef.current());

  // Outside click, resize and a scroll anywhere but inside the picker close
  // it. The anchor is exempt: its own click handler toggles. A scroll of
  // something that HOLDS the ⏩ button follows it instead: the pane head
  // scrolls sideways, and a click on a button it has half hidden scrolls it
  // into view in the same gesture — closing on that scroll made the picker
  // vanish the instant it opened on any busy header.
  useEffect(() => {
    const inside = (t: EventTarget | null) =>
      t instanceof Node && (!!menuRef.current?.contains(t) || anchor.contains(t));
    const onDown = (e: MouseEvent) => {
      if (!inside(e.target)) onCloseRef.current(false);
    };
    const onScroll = (e: Event) => {
      const t = e.target;
      if (inside(t)) return;
      if (t instanceof Node && t !== document && t.contains(anchor)) {
        placeRef.current();
        return;
      }
      onCloseRef.current(false);
    };
    const onResize = () => onCloseRef.current(false);
    document.addEventListener("mousedown", onDown, true);
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", onResize);
    return () => {
      document.removeEventListener("mousedown", onDown, true);
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", onResize);
    };
  }, [anchor]);

  const close = (refocus = false) => onCloseRef.current(refocus);

  const whyOf = (e: Entry): string => (e.kind === "ask" ? model.ask.why : e.kind === "lane" ? model.lock : "");
  const keyOf = (e: Entry): string =>
    e.kind === "ask"
      ? "A"
      : e.kind === "stops"
        ? "E"
        : e.kind === "sky"
          ? "S"
          : model.items.find((i) => i.lane === e.lane)?.key || "";

  // `byKey`: picked with Enter, Space or its letter — the keyboard goes back
  // to the terminal the picker took it from, as Escape does. A click leaves
  // focus where the person clicked. Edit its stops / Open in the Sky move to
  // another view, so they never pull focus to the (hidden) terminal.
  const activate = (e: Entry | undefined, byKey = false) => {
    if (!e) return;
    const why = whyOf(e);
    if (why) {
      toast(why, { duration: 5000 });
      return;
    }
    if (e.kind === "stops" || e.kind === "sky") {
      close();
      const ui = useUi.getState();
      if (e.kind === "stops") ui.setLastTab(title, "flight");
      else ui.showSky(title);
      return;
    }
    if (!inst) return;
    // Close first: the answer is the ⏩ button itself (it flips at once) and a
    // toast, not this picker.
    close(byKey);
    const cur = model.current;
    if (e.kind === "ask") void pickFastTrack(title, name, cur.lane, !model.ask.on);
    else void pickFastTrack(title, name, e.lane, cur.askFirst);
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const k = e.key;
    const handled = () => {
      e.preventDefault();
      e.stopPropagation();
    };
    if (k === "ArrowDown") {
      handled();
      setSel((i) => (i + 1) % entries.length);
    } else if (k === "ArrowUp") {
      handled();
      setSel((i) => (i - 1 + entries.length) % entries.length);
    } else if (k === "Enter" || k === " ") {
      handled();
      activate(entries[sel], true);
    } else if (k === "Escape") {
      handled();
      close(true);
    } else if (k.length === 1 && /[a-z]/i.test(k)) {
      const i = entries.findIndex((x) => keyOf(x) === k.toUpperCase());
      if (i >= 0) {
        handled();
        setSel(i);
        activate(entries[i], true);
      }
    }
  };

  const row = (e: Entry, i: number) => {
    if (e.kind === "stops" || e.kind === "sky")
      return (
        <div
          key={e.kind}
          id={itemId(i)}
          className={"pb-item" + (i === sel ? " sel" : "")}
          role="menuitem"
          tabIndex={-1}
          data-ft={e.kind === "stops" ? "edit-stops" : "open-sky"}
          onMouseMove={() => setSel(i)}
          onClick={() => activate(e)}
        >
          <span className="pb-name">
            <span className="ft-check" aria-hidden="true" />
            {e.kind === "stops" ? "Edit its stops" : "Open in the Overview"}
          </span>
          <span className="pb-key">{keyOf(e)}</span>
          <span className="pb-desc">
            {e.kind === "stops" ? "Its Route tab: add, remove or move its stops" : "Its route on the Overview"}
          </span>
        </div>
      );
    const why = whyOf(e);
    const it = e.kind === "lane" ? model.items.find((x) => x.lane === e.lane) : null;
    const checked = it ? it.current : model.ask.on;
    const label = it ? it.label : ASK_FIRST_LABEL;
    const desc = it ? it.desc : ASK_FIRST_DESC;
    return (
      <div
        key={e.kind === "lane" ? e.lane : "ask"}
        id={itemId(i)}
        className={"pb-item" + (i === sel ? " sel" : "") + (why ? " off" : "") + (checked ? " on" : "")}
        role={e.kind === "lane" ? "menuitemradio" : "menuitemcheckbox"}
        aria-checked={checked}
        tabIndex={-1}
        aria-disabled={why ? true : undefined}
        title={why || undefined}
        data-ft={e.kind === "lane" ? e.lane : "ask"}
        onMouseMove={() => setSel(i)}
        onClick={() => activate(e)}
      >
        <span className="pb-name">
          <span className="ft-check" aria-hidden="true">
            {checked && <Icon name="check" size={14} />}
          </span>
          {label}
        </span>
        <span className="pb-key">{keyOf(e)}</span>
        <span className={"pb-desc" + (why ? " pb-why" : "")}>{why || desc}</span>
      </div>
    );
  };

  return createPortal(
    <div
      id="fast-track-menu"
      className="pb-menu ft-menu"
      role="menu"
      aria-label={`Goes as far as — ${name}`}
      tabIndex={-1}
      ref={menuRef}
      aria-activedescendant={itemId(sel)}
      style={{ top: 0, left: 0 }}
      onKeyDown={onKeyDown}
      onMouseDown={(e) => e.stopPropagation()}
    >
      <div className="pb-head">
        <b>
          <Icon name="route" size={14} /> Goes as far as
        </b>
        <span className="muted">→ {name}</span>
      </div>
      {reach ? (
        <>
          {/* The truth, not "Off": the stops decide how far it goes. */}
          <div className="ft-flight" data-ft-flight={reach.lane || "none"}>
            <div className="ft-flight-head">{reach.head}</div>
            <div className="ft-flight-desc">{reach.desc}</div>
          </div>
          {entries.map((e, i) => row(e, i))}
          <div className="pb-foot">
            Set aside while its stops are on: they decide how far it goes. It comes back once they finish or halt.
          </div>
        </>
      ) : (
        <>
          <div className="pb-sec">When the agent is done, it goes as far as</div>
          {entries.slice(0, -1).map((e, i) => row(e, i))}
          <div className="pb-sep" />
          {row(entries[entries.length - 1], entries.length - 1)}
          <div className="pb-foot">
            Acts right away — nothing is typed into the agent. To do one of these yourself, use the
            button beside <b>Goes as far as</b>. New sessions start at Settings → Workspace's default.
          </div>
        </>
      )}
    </div>,
    document.body
  );
}
