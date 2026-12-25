/** The route-start menu (lib/routeStart): one small menu beside what opened
 * it — the one menu look (ui/Menu, SPEC §4.7), never a dialog — for the
 * three choices a start can need:
 *
 *  - a saved route that an earlier run on this session / branch / ticket left
 *    part way: "Carries on at Push — where it stopped 2h ago (…)", then
 *    Carry on at Push (the default: focused once the menu is placed, so
 *    Enter takes it), Start from the
 *    beginning, Start at another stop…;
 *  - "Start at…": the route's own stops, numbered, each with its kind's icon;
 *  - "Fly again from another stop…": an ended route's stops.
 *
 * Mounted once (App); opened from anywhere through `useRouteStartMenu`. ↑ / ↓
 * move, Enter picks, Esc or a press outside closes it (ui/Menu's keys). It also keeps where
 * the person last pressed (`lastPress`), so a menu opened from a ⋯ item
 * appears by it. */

import { useEffect } from "react";
import { flyAgain } from "../../lib/flightsApi";
import type { StepKindDef } from "../../lib/flights";
import { carryIndex, choiceLine, lastPress, ownSteps, resumeSentence, stopChoices, useRouteStartMenu, type RouteStartOpen, type StopChoice } from "../../lib/routeStart";
import { useFlightKinds } from "../../state/queries";
import { stopIconName } from "../../icons";
import { Menu, type MenuEntry, type MenuHead } from "../ui/Menu";
import "./RouteStartMenu.css";

/** One line of the menu. `note` is a sentence, not a choice; `kind` draws the
 * stop's icon; `primary` is the default (focused when it opens). The keys
 * `pick` (open the stops) and `back` (back to the carry-on line) are the
 * menu's own; any other pick calls `run`. */
export interface RouteMenuLine {
  key: string;
  /** The whole line as words (its accessible name). */
  label: string;
  title?: string;
  note?: boolean;
  kind?: string;
  /** A stop's line, drawn on one row: its number, title (cut with …), "·
   * Kind" and the mark ("where it stopped") — never wrapped apart. */
  stop?: { choice: StopChoice; mark: string };
  primary?: boolean;
  run?(): void;
}

const stopLine = (c: StopChoice, mark: string) => choiceLine(c) + (mark ? " — " + mark : "");

/** What the menu lists for `open` (pure but for the `run` callbacks). */
export function routeMenuLines(open: RouteStartOpen, kinds?: readonly StepKindDef[] | null, now?: number): RouteMenuLine[] {
  if (open.mode === "again") {
    const f = open.flight;
    const own = ownSteps(f);
    const k = carryIndex(f);
    const at = k < own.length ? k : 0;
    return [
      { key: "note", label: "Run “" + f.plan_name + "” again from…", note: true },
      ...stopChoices(own, kinds).map((c, i) => {
        const mark = i === k ? "where it stopped" : i === 0 ? "the beginning" : "";
        return {
          key: "stop:" + c.id,
          label: stopLine(c, mark),
          stop: { choice: c, mark },
          title: i === k ? "Run it again from where it stopped" : "Run it again from “" + c.title + "”",
          kind: c.kind,
          primary: i === at,
          run: () => void flyAgain(f.id, i === k ? "" : c.id),
        };
      }),
    ];
  }
  const resume = open.check?.resume || null;
  if (open.view === "resume" && resume) {
    return [
      { key: "note", label: resumeSentence(resume, now), note: true },
      {
        key: "resume",
        label: "Carry on at " + resume.title,
        title:
          "Start “" + open.plan.name + "” at “" + resume.title + "” — the stops before it are skipped" +
          (resume.in_progress ? "; its agent's work was already under way, so nothing is sent again" : ""),
        primary: true,
        run: () => open.go(resume.stop),
      },
      { key: "fresh", label: "Start from the beginning", title: "Start “" + open.plan.name + "” at its first stop", run: () => open.go("") },
      { key: "pick", label: "Start at another stop…", title: "Pick the stop it starts at" },
    ];
  }
  const want = resume?.stop || open.plan.steps[0]?.id;
  return [
    { key: "note", label: "Start “" + open.plan.name + "” at…", note: true },
    ...stopChoices(open.plan.steps, kinds).map((c, i) => {
      const mark = resume && c.id === resume.stop ? "where it stopped" : "";
      return {
        key: "stop:" + c.id,
        label: stopLine(c, mark),
        stop: { choice: c, mark },
        title: i === 0 ? "Start at its first stop" : "Start at “" + c.title + "” — the stops before it are skipped",
        kind: c.kind,
        primary: c.id === want,
        run: () => open.go(c.id),
      };
    }),
    ...(open.back ? [{ key: "back", label: "← Back", title: "Back to where it carries on" }] : []),
  ];
}

/** The lines as one ui/Menu (SPEC §4.7): the sentence is its head, a stop
 * is a row with its kind's glyph, "N. title" and its mark or kind on the
 * right, and `initial` is the default row's index (focused on open, so
 * Enter takes it). Pure but for the `pick` callback: the tests read it. */
export function routeMenuEntries(open: RouteStartOpen, lines: readonly RouteMenuLine[], pick: (l: RouteMenuLine) => void): { head: MenuHead; entries: MenuEntry[]; initial: number } {
  const note = lines.find((l) => l.note);
  const name = open.mode === "again" ? open.flight.plan_name : open.plan.name;
  const sentence = note && !note.label.startsWith("Start “") && !note.label.startsWith("Run “") ? note.label : "";
  const head: MenuHead = { icon: "route", title: note && !sentence ? note.label : "“" + name + "”", sub: sentence || undefined };
  const rows = lines.filter((l) => !l.note);
  const entries: MenuEntry[] = rows.map((l) => {
    const c = l.stop?.choice;
    return {
      id: l.key,
      label: c ? c.n + ". " + c.title : l.key === "back" ? "Back" : l.label,
      icon: l.kind ? stopIconName(l.kind === "you" ? "perch" : l.kind) : l.key === "back" ? "chev-l" : undefined,
      detail: l.stop ? l.stop.mark || (c && c.label && c.label !== c.title ? c.label : undefined) : undefined,
      onSelect: () => pick(l),
    };
  });
  return { head, entries, initial: Math.max(0, rows.findIndex((l) => l.primary)) };
}

export function RouteStartMenu() {
  const open = useRouteStartMenu((s) => s.open);
  const set = useRouteStartMenu((s) => s.set);
  const kinds = useFlightKinds(!!open).data;

  // Where the person last pressed: a menu opened from a ⋯ item opens there.
  useEffect(() => {
    const onDown = (e: PointerEvent) => {
      lastPress.x = e.clientX;
      lastPress.y = e.clientY;
    };
    document.addEventListener("pointerdown", onDown, true);
    return () => document.removeEventListener("pointerdown", onDown, true);
  }, []);

  if (!open || typeof document === "undefined") return null;
  const view = open.mode === "start" ? open.view : "again";
  const lines = routeMenuLines(open, kinds);
  const pick = (l: RouteMenuLine) => {
    if (open.mode === "start" && l.key === "pick") return set({ ...open, view: "pick", back: true });
    if (open.mode === "start" && l.key === "back") return set({ ...open, view: "resume", back: false });
    set(null);
    l.run?.();
  };
  const { head, entries, initial } = routeMenuEntries(open, lines, pick);
  const label = open.mode === "again" ? "Run “" + open.flight.plan_name + "” again from…" : "Where “" + open.plan.name + "” starts";
  const a = open.anchor;
  return (
    // Beside what opened it, never over it (the opener's row, lib/routeStart
    // `anchorOf`); keyed by its view so a switch to the stops opens afresh.
    <Menu
      key={view}
      label={label}
      head={head}
      entries={entries}
      initialFocus={initial}
      anchor={{ rect: { x: a.left, y: a.top, width: a.right - a.left, height: a.bottom - a.top } }}
      side="right"
      align="start"
      width={340}
      className="fl-routestart"
      onClose={(r) => {
        // A pick sets the menu itself (closed, or the other view).
        if (r !== "select") set(null);
      }}
    />
  );
}
