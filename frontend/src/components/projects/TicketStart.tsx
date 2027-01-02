/** "New project from a ticket or an epic" (w200), on the Projects page: one
 * button; pressing it reads the tickets and epics Intake lists (every
 * ticket source: Shortcut, Jira, Linear, GitHub Issues, Asana; epics where
 * the source reads them) and offers them in one searchable list. Picking
 * one makes the project (an epic's stories become its tickets) and opens
 * it. A ticket that already has a project opens that one. */
import { useRef, useState } from "react";
import { Icon } from "../../icons";
import { toast } from "../../lib/toast";
import { btnClass } from "../ui/Button";
import { PickerList, type PickerItem } from "../ui/Picker";
import { openProjects } from "./address";
import { errorWords, projectFromEpic, projectFromTicket, readTicketsAndEpics, type SourceEpic, type SourceTicket } from "./projectsApi";

/** The list's entries: epics first (a whole project each), then tickets. */
export function ticketItems(tickets: readonly SourceTicket[], epics: readonly SourceEpic[]): PickerItem[] {
  const out: PickerItem[] = [];
  for (const e of epics) {
    out.push({
      id: "e:" + e.source + ":" + e.id,
      label: e.name,
      icon: "stop-ticket",
      group: "Epics",
      detail: [e.source_label || e.source, e.stories_total ? `${e.stories_total} tickets` : ""].filter(Boolean).join(" · "),
    });
  }
  for (const t of tickets) {
    out.push({
      id: "t:" + t.source + ":" + t.id,
      label: t.name,
      icon: "stop-ticket",
      group: "Tickets",
      detail: [t.slug ? t.slug.toUpperCase() : "", t.source_label || t.source].filter(Boolean).join(" · "),
    });
  }
  return out;
}

export function TicketStart() {
  const ref = useRef<HTMLButtonElement>(null);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState<{ tickets: SourceTicket[]; epics: SourceEpic[] } | null>(null);
  const read = async () => {
    setBusy(true);
    try {
      const got = await readTicketsAndEpics();
      if (!got.tickets.length && !got.epics.length) {
        toast("No tickets or epics to start from. Connect a ticket source in Settings first.");
        return;
      }
      setOpen(got);
    } finally {
      setBusy(false);
    }
  };
  const pick = async (id: string) => {
    if (!open) return;
    setOpen(null);
    const [kind, source, ...rest] = id.split(":");
    const key = rest.join(":");
    try {
      const page =
        kind === "e"
          ? await projectFromEpic(open.epics.find((e) => e.source === source && e.id === key)!)
          : await projectFromTicket(open.tickets.find((t) => t.source === source && t.id === key)!);
      openProjects({ id: page.id });
    } catch (e) {
      toast(errorWords(e, "Couldn't make that project."), { error: true });
    }
  };
  return (
    <>
      <button ref={ref} type="button" className={btnClass("secondary", "sm")} id="pj-from-ticket" disabled={busy} onClick={() => void read()}>
        <Icon name="stop-ticket" size={14} />
        {busy ? "Reading your tickets…" : "New project from a ticket or an epic"}
      </button>
      {open && (
        <PickerList
          label="A ticket or an epic"
          items={ticketItems(open.tickets, open.epics)}
          onPick={(id) => void pick(id)}
          onClose={() => setOpen(null)}
          anchor={{ ref }}
          searchPlaceholder="Find a ticket or an epic…"
          minWidth={340}
        />
      )}
    </>
  );
}
