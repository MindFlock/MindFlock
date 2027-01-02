/** Not done yet, a page of the Needs you view beside Your list and Your
 * answers (wave 1.28 "really done"): every piece of work you started that
 * is not done, grouped by what it waits for, in this order:
 *
 *   Something's wrong · Waits for you · Checking it live ·
 *   Waiting for the deploy · Being built
 *
 * One line each, in fixed columns: the session's name · the server's `line`
 * as it is (the column one reads down the page; a deploy adds its quiet
 * "· 4 more minutes") · the task's first words, muted · how long · the one
 * action that fits (Send it back on failed work, Open card when it waits on
 * you, none on work on its way) · a ⋯ menu with the rest, by keyboard too.
 * The row's tooltip says why. A click on the name opens the session, or its
 * card. Read from GET /api/work-open (lib/workOpen), the list the phone's
 * home shows too.
 *
 * Nothing here colours a door: work that needs nothing from the person is
 * listed quietly. Old work (not merged, closed, over a week, among many:
 * the server's `old`) is one folded line under the groups, "12 older, not
 * merged", that opens in place, with Set them all aside and one Undo.
 * Empty: "Everything you started is done." */

import { useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import { useUi } from "../../state/store";
import { btnClass } from "../ui/Button";
import { Field } from "../ui/Field";
import { Menu, useMenuTrigger } from "../ui/Menu";
import { Icon } from "../../icons";
import { toast } from "../../lib/toast";
import { errMsg, sinceSpoken, sinceWords } from "../../lib/format";
import { openSession } from "../outbox/WaitingRow";
import {
  allDoneWords,
  groupWork,
  NOT_DONE,
  oldLine,
  oldWork,
  setAsideLine,
  setAsideMany,
  undoSetAsideMany,
  taskWords,
  useWorkOpen,
  sentBackWords,
  workAction,
  workName,
  type WorkAction,
  type WorkItem,
} from "../../lib/workOpen";
import "./NotDone.css";

export const NOT_DONE_LINE = "Everything you started that isn't live and checked yet.";

/** The row's one button: the action that fits its stage. Something's wrong
 * is sent back (filled); a card waiting on you opens; work on its way (the
 * deploy, the live check, being built) shows none. */
export type RowPrimary = { action: "send_back" | "open_card" | "reopen"; label: string; title: string } | null;

export function rowPrimary(item: Pick<WorkItem, "stage" | "actions" | "title">): RowPrimary {
  // Set aside: it comes back (judge 10, newcomer 5).
  if (item.stage === "done" && item.actions.includes("reopen")) return { action: "reopen", label: "Reopen", title: "Put it back on Not done yet" };
  if (item.stage === "failed" && (item.actions.includes("send_back") || item.actions.includes("wrong")))
    return { action: "send_back", label: "Send it back", title: "Give its session what the check saw, so it fixes it" };
  if (item.stage === "you" && item.title) return { action: "open_card", label: "Open card", title: "Open its card in Needs you" };
  return null;
}

/** The ⋯ menu's entries, in order: everything the row can do but its one
 * button. "It works" only on work that is live (never before the deploy). */
export const ROW_ACTIONS: ReadonlyArray<{ action: WorkAction | "note"; label: string; title: string }> = [
  { action: "check_now", label: "Check now", title: "Check it live now instead of waiting" },
  { action: "works", label: "It works", title: "You checked it yourself: the work is done" },
  { action: "wrong", label: "Something's wrong...", title: "Say what is wrong; your words go to its session (reopened if it was closed)" },
  { action: "note", label: "Send it back with a note...", title: "Add your own words to what the check saw" },
  { action: "keep_waiting", label: "Keep waiting", title: "Give the deploy or the check more time" },
  { action: "reopen", label: "Reopen", title: "Put it back on this list" },
  { action: "set_aside", label: "Set aside", title: "End it without a check (you can undo this)" },
  { action: "open", label: "Open session", title: "Open its session" },
];

const NOT_LIVE: ReadonlySet<string> = new Set(["deploy", "building"]);

/** The menu's entries for a row: the actions it allows, in ROW_ACTIONS
 * order, less the row's own button. Pure. */
export function rowMenu(item: Pick<WorkItem, "actions" | "stage" | "title">): Array<(typeof ROW_ACTIONS)[number]> {
  const primary = rowPrimary(item);
  const failed = primary?.action === "send_back";
  return ROW_ACTIONS.filter((a) => {
    if (a.action === primary?.action) return false;
    if (a.action === "note") return failed;
    if (a.action === "wrong") return !failed && item.actions.includes("wrong");
    if (a.action === "works" && NOT_LIVE.has(item.stage)) return false;
    if (a.action === "open") return !!item.title && primary?.action !== "open_card" && item.actions.includes("open");
    return item.actions.includes(a.action);
  });
}

/** What a failed action says, with the work's name: in the bell its row is
 * headed by it, never only "Didn't work" (judge 10, newcomer 11). Pure. */
export function failedWords(action: WorkAction | "note", name: string): string {
  const what: Partial<Record<WorkAction | "note", string>> = {
    works: "Couldn't mark " + name + " done",
    set_aside: "Couldn't set aside " + name,
    reopen: "Couldn't reopen " + name,
    check_now: "Couldn't check " + name + " live",
    keep_waiting: "Couldn't give " + name + " more time",
  };
  return what[action] || "Couldn't do that for " + name;
}

/** The deploy's quiet second half ("4 more minutes"), as the server says it. */
export function rowWait(item: Partial<Pick<WorkItem, "wait_text">>): string {
  return String(item.wait_text || "").trim();
}

/** The session a row opens: its title, with its computer when it runs on
 * another one ("mac-mini::api"). Pure. */
export function sessionRef(item: Pick<WorkItem, "title" | "device">): string {
  const t = item.title;
  if (!item.device || t.includes("::")) return t;
  return item.device + "::" + t;
}

/** What the row's click does: its card when one waits on you, else the
 * session (reopened first when it is closed and the server can). Pure. */
export function rowOpens(item: Pick<WorkItem, "stage" | "session_open" | "actions" | "title">): "card" | "session" | "reopen_session" | "none" {
  if (!item.title) return "none";
  if (item.stage === "you") return "card";
  if (item.session_open) return "session";
  return item.actions.includes("open") ? "reopen_session" : "none";
}

/** Where Needs you opens for a row's card: the work's own card by its id
 * when it has one (a closed session's card is no session's: by name it was
 * not found, and another card showed with "That one is no longer waiting on
 * you", judge 10, newcomer 4), else its session's card by name. Pure. */
export function cardTarget(item: Pick<WorkItem, "title" | "device" | "card_id">): string {
  return item.card_id || sessionRef(item);
}

async function openRow(item: WorkItem): Promise<void> {
  const how = rowOpens(item);
  if (how === "card") return useUi.getState().openDecisions({ target: cardTarget(item) });
  if (how === "reopen_session") await workAction(item.id, "open");
  if (how !== "none") openSession(sessionRef(item));
}

/** Send it back: what the check saw goes to its session; a note is the
 * person's own words on top, never required. Something's wrong (on work
 * that did not fail a check) needs the note: it is all the session gets. */
function NoteForm({ item, mode, onDone }: { item: WorkItem; mode: "send_back" | "wrong"; onDone(): void }) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const ref = useRef<HTMLInputElement | null>(null);
  useEffect(() => ref.current?.focus(), []);
  const needs = mode === "wrong";
  const send = async () => {
    if ((needs && !note.trim()) || busy) return;
    setBusy(true);
    try {
      await sendBack(item, mode, note);
      onDone();
    } catch (e) {
      toast("Couldn't send it to " + workName(item) + ": " + errMsg(e), { error: true });
      setBusy(false);
    }
  };
  const id = "nd-note-" + item.id;
  return (
    <form
      className="nd-wrong"
      onSubmit={(e) => {
        e.preventDefault();
        void send();
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") {
          e.stopPropagation();
          onDone();
        }
      }}
    >
      <span className="nd-wrong-label" id={id + "-l"}>
        {needs ? "What is wrong? Your words go to " + workName(item) + "." : "Your note goes to " + workName(item) + " with what the check saw. You can leave it empty."}
      </span>
      <Field
        inputRef={ref}
        className="nd-wrong-input"
        value={note}
        onChange={setNote}
        aria-labelledby={id + "-l"}
        placeholder={needs ? "The page shows an error after sign-in" : "Optional"}
        autoComplete="off"
      />
      <button type="submit" className={btnClass("primary", "sm")} disabled={(needs && !note.trim()) || busy}>
        {needs ? "Send" : "Send it back"}
      </button>
      <button type="button" className={btnClass("ghost", "sm")} onClick={onDone}>
        Cancel
      </button>
    </form>
  );
}

/** Send a row back to its session. With the server's send_back the note is
 * optional; without it, the note form is the way (wrong needs words). */
async function sendBack(item: WorkItem, mode: "send_back" | "wrong", note: string): Promise<void> {
  const name = workName(item);
  const how = mode === "send_back" && item.actions.includes("send_back") ? "send_back" : "wrong";
  const said = sentBackWords(name, note, await workAction(item.id, how, note));
  toast(said.text, said.failed ? { error: true } : undefined);
}

function RowMenu({ item, entries, run }: { item: WorkItem; entries: ReturnType<typeof rowMenu>; run(a: WorkAction | "note"): void }) {
  const m = useMenuTrigger();
  const name = workName(item);
  if (!entries.length) return <span className="nd-more-gap" aria-hidden="true" />;
  return (
    <>
      <button type="button" {...m.triggerProps} className={btnClass("ghost", "sm") + " nd-more"} aria-label={"More for " + name} title="More">
        <Icon name="more" size={16} />
      </button>
      {m.open && (
        <Menu
          {...m.menuProps}
          label={"More for " + name}
          align="end"
          entries={entries.map((e) => ({ id: e.action, label: e.label, title: e.title, onSelect: () => run(e.action) }))}
        />
      )}
    </>
  );
}

export function NotDoneRow({ item, now }: { item: WorkItem; now: number }) {
  const [form, setForm] = useState<"send_back" | "wrong" | null>(null);
  const [busy, setBusy] = useState(false);
  const name = workName(item);
  const task = taskWords(item.task);
  const age = sinceWords(item.since, now);
  const opens = rowOpens(item);
  const primary = rowPrimary(item);
  const wait = rowWait(item);
  const run = async (a: WorkAction | "note") => {
    if (a === "note") return setForm("send_back");
    if (a === "wrong") return setForm("wrong");
    if (a === "open") return void openRow({ ...item, stage: item.stage === "you" ? "" : item.stage }).catch((e) => toast("Couldn't open " + name + ": " + errMsg(e), { error: true }));
    setBusy(true);
    try {
      await workAction(item.id, a);
      if (a === "set_aside")
        toast("Set aside: " + name, {
          icon: "st-waiting",
          action: { label: "Undo", onClick: () => void workAction(item.id, "reopen").catch((e) => toast("Couldn't bring back " + name + ": " + errMsg(e), { error: true })) },
        });
      // Never "... Not done yet" in its words: a toast reads "not done" as a
      // failure (lib/toast looksLikeError) and draws a warning.
      else if (a === "reopen") toast("Reopened: " + name);
      else if (a === "works") toast(name + " is done");
      else if (a === "check_now") toast("Checking " + name + " live now");
      else if (a === "keep_waiting") toast("Gave " + name + " more time");
    } catch (e) {
      toast(failedWords(a, name) + ": " + errMsg(e), { error: true });
    } finally {
      setBusy(false);
    }
  };
  const press = async () => {
    if (!primary) return;
    if (primary.action === "open_card") return void openRow(item).catch((e) => toast("Couldn't open " + name + "'s card: " + errMsg(e), { error: true }));
    if (primary.action === "reopen") return void run("reopen");
    // Without the server's send_back, a note is needed: ask for it.
    if (!item.actions.includes("send_back")) return setForm("wrong");
    setBusy(true);
    try {
      await sendBack(item, "send_back", "");
    } catch (e) {
      toast("Couldn't send it back to " + name + ": " + errMsg(e), { error: true });
    } finally {
      setBusy(false);
    }
  };
  return (
    <li className="nd-row" data-stage={item.stage} id={"nd-row-" + item.id} title={item.why || item.line}>
      {opens === "none" ? (
        <span className="nd-name">{name}</span>
      ) : (
        <button
          type="button"
          className="nd-name linklike"
          title={opens === "card" ? "Open its card in Needs you" : opens === "reopen_session" ? "Reopen " + name : "Open " + name}
          onClick={() => void openRow(item).catch((e) => toast("Couldn't open " + name + ": " + errMsg(e), { error: true }))}
        >
          {name}
        </button>
      )}
      <span className="nd-said">
        {item.line}
        {wait && <span className="nd-wait"> · {wait}</span>}
      </span>
      <span className="nd-task">{task}</span>
      <span className="nd-age" aria-label={age ? "for " + sinceSpoken(item.since, now) : undefined}>
        {age}
      </span>
      <span className="nd-act">
        {primary && (
          <button
            type="button"
            className={btnClass(primary.action === "send_back" ? "primary" : "secondary", "sm")}
            title={primary.title}
            aria-label={primary.label + ": " + name}
            disabled={busy}
            onClick={() => void press()}
          >
            {primary.label}
          </button>
        )}
      </span>
      <RowMenu item={item} entries={rowMenu(item)} run={(a) => void run(a)} />
      {form && <NoteForm item={item} mode={form} onDone={() => setForm(null)} />}
    </li>
  );
}

/** The page's left edge in line with the title (#dc-title, after the
 * header's back button): measured, and again when the window resizes. */
function useTitleEdge(ref: RefObject<HTMLElement | null>): void {
  useLayoutEffect(() => {
    const page = ref.current;
    if (!page || typeof window === "undefined") return;
    const fit = () => {
      const title = document.getElementById("dc-title");
      if (!title) return;
      const left = title.getBoundingClientRect().left - page.getBoundingClientRect().left;
      if (left > 0) page.style.setProperty("--nd-edge", Math.round(left) + "px");
    };
    fit();
    const ro = typeof ResizeObserver !== "undefined" ? new ResizeObserver(fit) : null;
    ro?.observe(page);
    return () => ro?.disconnect();
  });
}

/** The folded old work: one line that opens in place; Set them all aside
 * is one call and one Undo. */
export function OldFold({ items, now }: { items: WorkItem[]; now: number }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  if (!items.length) return null;
  const all = async () => {
    setBusy(true);
    try {
      const r = await setAsideMany(items.map((i) => i.id));
      const refused = Object.keys(r.refused).length;
      const said = r.done.length === 1 ? "Set aside 1 older piece of work" : "Set aside " + r.done.length + " older pieces of work";
      toast(said + (refused ? " (" + refused + " couldn't be)" : ""), {
        action: r.undo ? { label: "Undo", onClick: () => void undoSetAsideMany(r).catch((e) => toast("Couldn't undo: " + errMsg(e), { error: true })) } : undefined,
      });
    } catch (e) {
      toast("Couldn't set them aside: " + errMsg(e), { error: true });
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="nd-group nd-old" data-stage="old" aria-label={oldLine(items.length)}>
      <div className="nd-old-head">
        <button type="button" className="linklike nd-old-toggle" id="nd-old-toggle" aria-expanded={open} aria-controls="nd-old-list" onClick={() => setOpen(!open)}>
          <Icon name={open ? "chev-d" : "chev-r"} size={14} />
          {oldLine(items.length)}
        </button>
        {open && (
          <button type="button" className={btnClass("ghost", "sm")} id="nd-old-all" disabled={busy} onClick={() => void all()}>
            Set them all aside
          </button>
        )}
      </div>
      {open && (
        <ul className="nd-list" id="nd-old-list">
          {items.map((i) => (
            <NotDoneRow key={i.id} item={i} now={now} />
          ))}
        </ul>
      )}
    </section>
  );
}

/** Set aside work, kept its days: one quiet line at the end, "Set aside
 * (3)", that opens in place; each row has Reopen (judge 10, newcomer 5:
 * once the Undo was gone nothing listed it). */
export function SetAsideFold({ items, now }: { items: WorkItem[]; now: number }) {
  const [open, setOpen] = useState(false);
  if (!items.length) return null;
  return (
    <section className="nd-group nd-old nd-aside" data-stage="set_aside" aria-label={setAsideLine(items.length)}>
      <div className="nd-old-head">
        <button type="button" className="linklike nd-old-toggle" id="nd-aside-toggle" aria-expanded={open} aria-controls="nd-aside-list" onClick={() => setOpen(!open)}>
          <Icon name={open ? "chev-d" : "chev-r"} size={14} />
          {setAsideLine(items.length)}
        </button>
      </div>
      {open && (
        <ul className="nd-list" id="nd-aside-list">
          {items.map((i) => (
            <NotDoneRow key={i.id} item={i} now={now} />
          ))}
        </ul>
      )}
    </section>
  );
}

/** The page. */
export function NotDoneYet() {
  const q = useWorkOpen();
  const ref = useRef<HTMLElement | null>(null);
  useTitleEdge(ref);
  const now = Date.now();
  if (!q.loaded && !q.error) return null;
  if (q.error)
    return (
      <section className="nd-page" id="not-done" aria-label={NOT_DONE} ref={ref}>
        <p className="nd-note">Couldn't read the list of open work. It comes back when MindFlock answers.</p>
      </section>
    );
  const groups = groupWork(q.data.items);
  const old = oldWork(q.data.items);
  const aside = q.data.set_aside || [];
  if (!groups.length && !old.length)
    return (
      <section className="nd-page" id="not-done" aria-label={NOT_DONE} ref={ref}>
        <div className="nd-empty" id="nd-empty">
          <Icon name="st-landed" size={24} />
          <p>{allDoneWords(aside.length)}</p>
        </div>
        <SetAsideFold items={aside} now={now} />
      </section>
    );
  return (
    <section className="nd-page" id="not-done" aria-label={NOT_DONE} ref={ref}>
      <p className="nd-note">{NOT_DONE_LINE}</p>
      {groups.map((g) => (
        <section key={g.stage} className="nd-group" data-stage={g.stage} aria-labelledby={"nd-h-" + g.stage}>
          <h2 className="nd-group-head" id={"nd-h-" + g.stage}>
            {g.title} <span className="nd-n">{g.items.length}</span>
          </h2>
          <ul className="nd-list">
            {g.items.map((i) => (
              <NotDoneRow key={i.id} item={i} now={now} />
            ))}
          </ul>
        </section>
      ))}
      <OldFold items={old} now={now} />
      <SetAsideFold items={aside} now={now} />
    </section>
  );
}
