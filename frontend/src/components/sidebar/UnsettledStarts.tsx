/** Automatic starts sent to another computer that never said whether it
 * started them (backend/web/core/placement_apply.py; docs/web-api.md
 * "Placement", `GET /api/placement/unsettled`).
 *
 * Such a start is not a session anywhere yet, so the rail has no row for it:
 * each one gets a row of its own here, two calm lines like every row (its
 * name; "Waiting to hear from mac-mini whether it started this"), and the
 * row's card (hover, keyboard focus, a click or a tap) holds what to do:
 * **Start it here**, and what happens if both computers turn out to have
 * started it (both run; close one). Start it here is
 * `POST /api/placement/unsettled/{id}/here`; the session it makes is an
 * ordinary row on this computer from then on.
 *
 * The rows carry no `data-title`: nothing selects, moves, renames or opens
 * them as sessions. No count and no badge: the row is the whole signal. */

import { useRef, useState, type KeyboardEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../api/client";
import { Icon } from "../../icons";
import { queryClient, refreshInstances } from "../../state/queries";
import { Button } from "../ui/Button";
import { useRowCard } from "./RowCard";
import "./UnsettledStarts.css";

/** One item of GET /api/placement/unsettled. */
export interface UnsettledStart {
  id: string;
  device: string;
  /** The computer's name as people know it. */
  label: string;
  /** `<device>::<name>`. */
  title: string;
  name: string;
  task: string;
  since: number;
  /** `sending` / `unknown`: waiting on that computer; `here`: a start
   * here that did not finish. */
  state: string;
  /** The server's one sentence ("Waiting to hear from mac-mini whether it
   * started this"). */
  sentence: string;
  /** `["here"]` while Start it here may be pressed. */
  actions: string[];
}

export const UNSETTLED_KEY = ["placement-unsettled"] as const;

/** How often the list is read again (a file read on the server). */
export const UNSETTLED_POLL_MS = 30_000;

/** The waiting starts; [] when there are none or they can't be read (a
 * guest, an older server): the rail then shows nothing new. */
export function useUnsettled(): UnsettledStart[] {
  const q = useQuery({
    queryKey: UNSETTLED_KEY,
    queryFn: async () => (await api<{ items?: UnsettledStart[] }>("/api/placement/unsettled")).items || [],
    refetchInterval: UNSETTLED_POLL_MS,
    retry: false,
  });
  return q.data || [];
}

/** The computer a start waits on, in words. */
export function computerName(u: Pick<UnsettledStart, "label" | "device">): string {
  return u.label || u.device || "the other computer";
}

/** The row's second line: the server's sentence, else the one it would say. */
export function waitingLine(u: UnsettledStart): string {
  return u.sentence || "Waiting to hear from " + computerName(u) + " whether it started this";
}

/** What Start it here does, and what happens if both computers started it,
 * said before the press. Only for a start that waits on the other computer:
 * one that failed here has no one else to hear from. */
export function bothLine(u: UnsettledStart): string {
  if (u.state === "here") return "Start it here tries it on this computer again.";
  const c = computerName(u);
  return (
    "Start it here starts it on this computer now, and " +
    c +
    " is told to cancel it. If " +
    c +
    " had already started it, it runs on both computers: close the one you don't need."
  );
}

/** The row's name: the session's own name, else the task's first words. */
export function startName(u: UnsettledStart): string {
  return u.name || u.task.split("\n")[0].slice(0, 60) || "A start";
}

/** Every waiting start, as rows (`<li>`s inside the rail's list). */
export function UnsettledRows() {
  const items = useUnsettled();
  return (
    <>
      {items.map((u) => (
        <UnsettledRow key={u.id} start={u} />
      ))}
    </>
  );
}

export function UnsettledRow({ start: u }: { start: UnsettledStart }) {
  const rowRef = useRef<HTMLDivElement | null>(null);
  const card = useRowCard(rowRef);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const name = startName(u);
  const line = waitingLine(u);
  const canHere = u.actions.includes("here");

  const startHere = async () => {
    setBusy(true);
    setErr("");
    try {
      await api("/api/placement/unsettled/" + encodeURIComponent(u.id) + "/here", { method: "POST" });
      card.close();
      refreshInstances();
    } catch (e) {
      setErr((e as Error).message || "It didn't start.");
    }
    setBusy(false);
    void queryClient.invalidateQueries({ queryKey: UNSETTLED_KEY });
  };

  return (
    <li
      className="inst unsettled-start"
      data-unsettled={u.id}
      tabIndex={-1}
      aria-label={name + ", " + line}
      onFocus={card.onRowFocus}
      onBlur={card.onRowBlur}
      onKeyDown={(e: KeyboardEvent<HTMLLIElement>) => {
        if (e.target !== e.currentTarget || (e.key !== "Enter" && e.key !== " ")) return;
        e.preventDefault();
        card.openNow();
      }}
    >
      <div ref={rowRef} className="inst-row" {...card.rowProps} onClick={card.openNow}>
        <span className="idx" aria-hidden="true" />
        <span className="row-status" title={line}>
          <Icon name="st-waiting" size={18} />
        </span>
        <span className="meta">
          <span className="title">{name}</span>
        </span>
        <div className="row-l2">
          <span className="lineage unsettled-line">{line}</span>
        </div>
      </div>
      <div
        className="row-card"
        hidden={!card.open}
        role="group"
        aria-label={"About " + name}
        style={card.style}
        {...card.cardProps}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="rc-head">
          <Icon name="st-waiting" size={16} />
          <span className="rc-name">{name}</span>
        </div>
        <div className="rc-tip">{line}</div>
        {u.task && u.task !== name ? <div className="rc-line unsettled-task">{u.task}</div> : null}
        {canHere ? (
          <>
            <div className="rc-line">{bothLine(u)}</div>
            <div className="rc-state">
              <Button size="sm" className="unsettled-here" disabled={busy} onClick={() => void startHere()}>
                {busy ? "Starting…" : "Start it here"}
              </Button>
              {err ? (
                <span className="rc-line" role="status">
                  {err}
                </span>
              ) : null}
            </div>
          </>
        ) : null}
      </div>
    </li>
  );
}
