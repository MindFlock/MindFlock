/** The To-do window's "Left over" tab (one name for it everywhere: the tab,
 * its help, the docs) — one calm place for everything that is left over
 * ("List, one click", 2026-12-30; backend core/leftovers.py,
 * finished_tidy_driver.ready, kept_work, session_reap, branch_tidy).
 *
 * Grouped, each group with its count and, for folders, the total it frees:
 *  - Folders: closed sessions' folders that can lose nothing (Put away; one
 *    button for all, "Put away all that are safe · …"), folders kept for
 *    work nobody saved (one main button, the rest under More), and cleanups
 *    that failed (Try again);
 *  - Branches: expired pins kept because they hold the only copy of commits;
 *  - Programs still running: what a closed session left (End it);
 *  - Sessions still open: finished agent sessions (Close; "Close all with
 *    nothing to lose"). Closing is the session's own ✕: folder and branch
 *    stay, Recently closed reopens it.
 * Each row is one line of why and one button. Nothing here goes by itself
 * unless the person turned on automatic tidy (Settings › Experimental); the
 * server judges each press again and keeps what is no longer safe, with why. */

import { useEffect, useMemo, useState, type ReactNode } from "react";
import { displayName } from "../../state/store";
import { errMsg, humanSize, relTime } from "../../lib/format";
import { openSession } from "../../lib/quietSession";
import {
  ACTION_LABEL,
  KIND_LABEL,
  ageText,
  readyHead,
  removeAllLabel,
  removedLine,
  emptyAllBody,
  emptyAllLabel,
  emptyBody,
  seenOf,
  emptiedLine,
  heldLine,
  putBackLine,
  keptPinLine,
  dropPinBody,
  dropNoteBody,
  dropGroupBody,
  forgetBody,
  forgetAllBody,
  forgetTitle,
  reopenHere,
  startHere,
  START_HERE,
  strayBody,
  type StrayFolder,
  type HeldFolder,
  type KeptPin,
  type KeptNote,
  type LostFolder,
  FORGET_TITLE,
  resultLine,
  selectAllSafe,
  teardownHead,
  teardownLeft,
  toClose,
  keptHead,
  leftRunningLine,
  pinKeptLine,
  keptLeft,
  type FailedTeardown,
  type KeptWork,
  type LeftRunning,
  type Leftover,
  type ReadyFolder,
  TIDY_EMPTY,
  TIDY_INTRO,
} from "./tidyModel";
import {
  closeLeftovers,
  discardKeptWork,
  dismissTeardown,
  endLeftRunning,
  retryTeardown,
  putAwayKeptWork,
  removeReady,
  emptyHeld,
  putBackHeld,
  dropKeptPin,
  dropKeptNote,
  dropKeptGroup,
  trashStray,
  forgetLost,
  saveKeptWork,
  useLeftovers,
} from "./useLeftovers";
import { inUseOthers, othersText, reopenFromList } from "../../lib/sessionActions";
import { postInstance } from "../../lib/newBlock";
import { Confirm } from "../ui/Confirm";
import { btnClass } from "../ui/Button";
import { stateChipClass } from "../ui/StateChip";
import "./TidyView.css";

/** One group: its name, count and (folders) total, its one button, rows. */
function Group({
  id,
  name,
  count,
  noun,
  total = 0,
  act,
  children,
}: {
  id: string;
  name: string;
  count: number;
  /** What is counted, one and many ("folder", "folders"): "Put away · 30
   * folders", never a bare number a newcomer has to guess at. */
  noun?: [string, string];
  total?: number;
  act?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="tidy-failed tidy-group-calm" id={id} aria-label={name}>
      <h4 className="tidy-group-head">
        {name}
        <span className="muted">
          {" "}
          · {count}
          {noun ? " " + noun[count === 1 ? 0 : 1] : ""}
          {total ? " · " + humanSize(total) : ""}
        </span>
      </h4>
      {act && <div className="tidy-ready-all">{act}</div>}
      <ul className="tidy-rows">{children}</ul>
    </section>
  );
}

export function TidyView({ onLeave, target = "", nonce = 0 }: { onLeave(): void; target?: string; nonce?: number }) {
  const q = useLeftovers();
  const items = useMemo(() => q.data?.items ?? [], [q.data]);
  const teardowns = useMemo(() => q.data?.teardowns ?? [], [q.data]);
  const kept = useMemo(() => q.data?.kept_work ?? [], [q.data]);
  const left = useMemo(() => q.data?.left_running ?? [], [q.data]);
  const pins = useMemo(() => q.data?.pins_kept ?? [], [q.data]);
  const ready = q.data?.ready;
  const readyItems = useMemo(() => ready?.items ?? [], [ready]);
  const judging = !!ready?.judging && !ready?.items;
  const held = q.data?.held;
  const heldItems = useMemo(() => held?.items ?? [], [held]);
  const keptPins = useMemo(() => held?.kept_pins ?? [], [held]);
  const keptNotes = useMemo(() => held?.kept_notes ?? [], [held]);
  const lost = useMemo(() => held?.lost ?? [], [held]);
  const strays = useMemo(() => held?.strays ?? [], [held]);
  const [emptyAsk, setEmptyAsk] = useState<string>("");
  // A Move to Trash refused while programs work in the folder (judge 17):
  // named, with "Move anyway" or Cancel.
  const [trashAnyway, setTrashAnyway] = useState<{ ids: string[] | "all"; key: string; title: string; others: string[] } | null>(null);
  // Forget it / Forget all ask first, saying what it costs (judge 15, X2).
  const [forgetAsk, setForgetAsk] = useState<string>("");
  const [busy, setBusy] = useState("");
  const [result, setResult] = useState("");
  // After Put back of a deleted session's folder: the one next step, a new
  // session there on its branch (the existing start, working in place).
  const [startAt, setStartAt] = useState<{ path: string; title: string } | null>(null);
  // ...or, when its Recently closed row is still there, Reopen: the session,
  // its folder and its agent (the cleanup story, T2-1).
  const [reopenAt, setReopenAt] = useState<{ id: string; title: string } | null>(null);
  const names = useMemo(() => new Map(readyItems.map((i) => [i.id, displayName(i.title)])), [readyItems]);

  // A session picked on the rail (Decisions, lib/decisionsPick): its row is
  // marked and scrolled into view.
  const picked = target && items.some((i) => i.title === target) ? target : "";
  useEffect(() => {
    if (!picked) return;
    requestAnimationFrame(() =>
      [...document.querySelectorAll<HTMLElement>("#tidy-view [data-leftover]")]
        .find((el) => el.dataset.leftover === picked)
        ?.scrollIntoView({ block: "nearest" })
    );
  }, [picked, nonce]);

  const remove = async (ids: string[], key: string) => {
    if (busy || !ids.length) return;
    setBusy(key);
    setResult("");
    setStartAt(null);
    setReopenAt(null);
    try {
      setResult(removedLine(await removeReady(ids), (id) => names.get(id) || id));
    } catch (e) {
      setResult("Couldn’t remove: " + errMsg(e));
    } finally {
      setBusy("");
    }
  };

  const heldName = (id: string) => {
    const h = heldItems.find((i) => i.id === id);
    return h ? displayName(h.title || h.path.split("/").pop() || id) : id;
  };

  const putBack = async (ids: string[], key: string) => {
    if (busy || !ids.length) return;
    setBusy(key);
    setResult("");
    setStartAt(null);
    setReopenAt(null);
    try {
      const r = await putBackHeld(ids);
      setResult(putBackLine(r, heldName));
      setStartAt(startHere(r));
      setReopenAt(reopenHere(r));
    } catch (e) {
      setResult("Couldn’t put it back: " + errMsg(e));
    } finally {
      setBusy("");
    }
  };

  const empty = async (ids: string[] | "all", key: string, anyway = false) => {
    if (busy) return;
    setEmptyAsk("");
    setTrashAnyway(null);
    setBusy(key);
    setResult("");
    setStartAt(null);
    setReopenAt(null);
    try {
      setResult(emptiedLine(await emptyHeld(ids, seenOf(heldItems), anyway), heldName));
    } catch (e) {
      const others = inUseOthers(e);
      const n = ids === "all" ? heldItems.length : ids.length;
      const title = n === 1 ? "Move " + heldName(ids === "all" ? heldItems[0]?.id ?? "" : ids[0]) + " to the Trash?" : "Move " + n + " folders to the Trash?";
      if (others) setTrashAnyway({ ids, key, title, others });
      else setResult("Couldn’t move to the Trash: " + errMsg(e));
    } finally {
      setBusy("");
    }
  };

  const close = async (titles: string[], key: string) => {
    if (busy || !titles.length) return;
    setBusy(key);
    setResult("");
    setStartAt(null);
    setReopenAt(null);
    try {
      setResult(resultLine(await closeLeftovers(titles)));
    } catch (err) {
      setResult("Couldn’t close: " + errMsg(err));
    } finally {
      setBusy("");
    }
  };

  // Forget it / Forget all (judge 14): its dialog says what it costs first
  // (judge 15, X2): a folder that still exists stops being a git checkout;
  // its commits and what was staged are kept. ``seen`` is each row's name.
  const forget = async (ids: string[] | "all", rows: LostFolder[], key: string) => {
    if (busy) return;
    setForgetAsk("");
    setStartAt(null);
    setReopenAt(null);
    setBusy(key);
    try {
      const r = await forgetLost(ids, Object.fromEntries(rows.map((f) => [f.id, f.name])));
      const kept = Object.keys(r.kept).length;
      setResult(
        (r.forgot.length === 1 ? "Forgot 1 folder" : `Forgot ${r.forgot.length} folders`) +
          "; its commits are under Commits kept." +
          (kept ? ` ${kept} stayed: ${Object.values(r.kept)[0]}.` : "")
      );
    } catch (e) {
      setResult("Couldn’t forget it: " + errMsg(e));
    } finally {
      setBusy("");
    }
  };

  const open = (title: string) => {
    openSession(title);
    onLeave();
  };

  const reopenThere = async () => {
    if (busy || !reopenAt) return;
    setBusy("reopen");
    try {
      const inst = await reopenFromList(reopenAt);
      if (!inst) return;
      setReopenAt(null);
      open(inst.title || reopenAt.title);
    } finally {
      setBusy("");
    }
  };

  const startThere = async () => {
    if (busy || !startAt) return;
    setBusy("start");
    try {
      const title = await postInstance({ title: startAt.title, repo_path: startAt.path, in_place: true }, "");
      setStartAt(null);
      open(title);
    } catch (e) {
      setResult("Couldn’t start a session there: " + errMsg(e));
    } finally {
      setBusy("");
    }
  };

  // The result line, with Reopen or Start a session here when it offers one.
  const resultBox = result ? (
    <p className="tidy-reason" role="status" id="tidy-result" aria-live="polite">
      {result}
      {reopenAt && (
        <>
          {" "}
          <button type="button" className={btnClass("primary", "sm")} id="tidy-reopen" disabled={!!busy} onClick={reopenThere}>
            {busy === "reopen" ? "Reopening…" : "Reopen"}
          </button>
        </>
      )}
      {startAt && (
        <>
          {" "}
          <button type="button" className={btnClass("quiet", "sm")} id="tidy-start-here" disabled={!!busy} onClick={startThere}>
            {busy === "start" ? "Starting…" : START_HERE}
          </button>
        </>
      )}
    </p>
  ) : null;

  const folders = readyItems.length + kept.length + teardowns.length;
  const safeSessions = toClose(items, selectAllSafe(items, false));
  const anything =
    folders ||
    heldItems.length ||
    keptPins.length ||
    keptNotes.length ||
    lost.length ||
    strays.length ||
    pins.length ||
    left.length ||
    items.length ||
    judging;

  return (
    <div className="tidy-body" id="tidy-view">
      {q.isLoading ? (
        <p className="tidy-empty muted">Loading…</p>
      ) : q.error ? (
        <p className="tidy-empty muted">Couldn’t load the list: {errMsg(q.error)}</p>
      ) : !anything ? (
        <>
          {/* The last folder put back or moved to the Trash empties the list:
              what was done stays said above the empty line. */}
          {resultBox}
          <p className="tidy-empty todo-empty-line muted" id="tidy-empty">
            {TIDY_EMPTY}
          </p>
        </>
      ) : (
        <>
          <div className="tidy-head">
            <p className="tidy-intro muted">{TIDY_INTRO}</p>
          </div>
          {resultBox}
          {(folders > 0 || judging) && (
            <Group
              id="tidy-folders"
              name="Folders"
              count={folders}
              noun={["folder", "folders"]}
              total={ready?.bytes ?? 0}
              act={
                readyItems.length > 0 ? (
                  <button
                    type="button"
                    className={btnClass("primary", "sm")}
                    id="tidy-remove-all"
                    disabled={!!busy}
                    title={readyHead(readyItems.length, ready?.bytes ?? 0) + ". Each is checked again first; one no longer safe stays, with why"}
                    onClick={() => void remove(readyItems.map((i) => i.id), "*")}
                  >
                    {busy === "*" ? "Putting away…" : removeAllLabel(ready?.bytes ?? 0)}
                  </button>
                ) : judging ? (
                  <span className="muted">Measuring closed sessions’ folders…</span>
                ) : null
              }
            >
              {readyItems.map((it) => (
                <li key={"r" + it.id}>
                  <ReadyRow it={it} busy={busy} onRemove={() => void remove([it.id], it.id)} />
                </li>
              ))}
              {kept.map((k) => (
                <li key={"k" + k.id}>
                  <KeptRow k={k} onOpen={onLeave} />
                </li>
              ))}
              {teardowns.map((t) => (
                <li key={"t" + t.id}>
                  <TeardownRow t={t} />
                </li>
              ))}
            </Group>
          )}
          {heldItems.length > 0 && (
            <Group
              id="tidy-held"
              name="Put away"
              count={heldItems.length}
              noun={["folder", "folders"]}
              total={held?.bytes ?? 0}
              act={
                // One folder has its own Move to Trash under More: "all" of
                // one is a word too many, and the page's first button.
                heldItems.length > 1 && (
                <button
                  type="button"
                  className={btnClass("secondary", "sm")}
                  id="tidy-empty-all"
                  disabled={!!busy || !heldItems.some((h) => h.trash !== false)}
                  title="Ask before moving every folder put away to your Trash"
                  onClick={() => setEmptyAsk("*")}
                >
                  {busy === "*empty" ? "Moving…" : emptyAllLabel(held?.bytes ?? 0)}
                </button>
                )
              }
            >
              {trashAnyway && (
                <li>
                  <Confirm
                    inline
                    title={trashAnyway.title}
                    body={othersText(trashAnyway.others)}
                    verb="Move anyway"
                    onConfirm={() => void empty(trashAnyway.ids, trashAnyway.key, true)}
                    onCancel={() => setTrashAnyway(null)}
                  />
                </li>
              )}
              {emptyAsk === "*" && (
                <li>
                  <Confirm
                    inline
                    title={"Move " + (heldItems.length === 1 ? "1 folder" : heldItems.length + " folders") + " to the Trash?"}
                    body={emptyAllBody(heldItems)}
                    verb="Move to Trash"
                    onConfirm={() => void empty("all", "*empty")}
                    onCancel={() => setEmptyAsk("")}
                  />
                </li>
              )}
              {heldItems.map((h) => (
                <li key={"h" + h.id}>
                  <HeldRow
                    h={h}
                    busy={busy}
                    asking={emptyAsk === h.id}
                    onPutBack={() => void putBack([h.id], h.id)}
                    onAsk={() => setEmptyAsk(h.id)}
                    onEmpty={() => void empty([h.id], "e" + h.id)}
                    onCancel={() => setEmptyAsk("")}
                  />
                </li>
              ))}
            </Group>
          )}
          {lost.length > 0 && (
            <Group
              id="tidy-lost"
              name="No longer in the Trash"
              count={lost.length}
              act={
                lost.length > 1 ? (
                  <button
                    type="button"
                    className={btnClass("secondary", "sm")}
                    id="tidy-forget-all"
                    disabled={!!busy}
                    title={FORGET_TITLE}
                    onClick={() => setForgetAsk("*")}
                  >
                    {busy === "*forget" ? "Forgetting…" : "Forget all"}
                  </button>
                ) : undefined
              }
            >
              {forgetAsk === "*" && (
                <li>
                  <Confirm
                    inline
                    title={"Forget " + lost.length + " folders?"}
                    body={forgetAllBody(lost)}
                    verb="Forget all"
                    onConfirm={() => void forget("all", lost, "*forget")}
                    onCancel={() => setForgetAsk("")}
                  />
                </li>
              )}
              {lost.map((f) => (
                <li key={"l" + f.id}>
                  <LostRow
                    f={f}
                    busy={busy}
                    asking={forgetAsk === f.id}
                    onAsk={() => setForgetAsk(f.id)}
                    onCancel={() => setForgetAsk("")}
                    onForget={() => void forget([f.id], lost, "f" + f.id)}
                  />
                </li>
              ))}
            </Group>
          )}
          {strays.length > 0 && (
            <Group id="tidy-strays" name="Without a record" count={strays.length}>
              {strays.map((f) => (
                <li key={"s" + f.id}>
                  <StrayRow f={f} />
                </li>
              ))}
            </Group>
          )}
          {keptPins.length + keptNotes.length > 0 && (
            <Group id="tidy-kept-pins" name="Commits kept" count={keptPins.length + keptNotes.length}>
              {keptPins.map((p) => (
                <li key={p.repo + p.ref}>
                  {p.group ? <KeptGroupRow p={p} /> : <KeptPinRow p={p} />}
                </li>
              ))}
              {keptNotes.map((n) => (
                <li key={n.admin}>
                  <KeptNoteRow n={n} />
                </li>
              ))}
            </Group>
          )}
          {pins.length > 0 && (
            <Group id="tidy-branches" name="Branches" count={pins.length}>
              {pins.map((p) => (
                <li key={p.repo + p.ref}>
                  <div className="tidy-row tidy-failed-row" data-pin={p.ref}>
                    <span className="tidy-tick tidy-tick-none" aria-hidden="true" />
                    <div className="tidy-main">
                      <div className="tidy-reason">{pinKeptLine(p)}</div>
                    </div>
                  </div>
                </li>
              ))}
            </Group>
          )}
          {left.length > 0 && (
            <Group id="tidy-left" name="Programs still running" count={left.length}>
              {left.map((r) => (
                <li key={"p" + r.pid}>
                  <LeftRow r={r} />
                </li>
              ))}
            </Group>
          )}
          {items.length > 0 && (
            <Group
              id="tidy-sessions"
              name="Sessions still open"
              count={items.length}
              act={
                safeSessions.length > 0 ? (
                  <button
                    type="button"
                    className={btnClass("secondary", "sm")}
                    id="tidy-close"
                    disabled={!!busy}
                    title="Closes each finished session with nothing to lose: folder and branch stay; reopen any from Recently closed"
                    onClick={() => void close(safeSessions, "*close")}
                  >
                    {busy === "*close" ? "Closing…" : "Close all with nothing to lose"}
                  </button>
                ) : null
              }
            >
              {items.map((it) => (
                <li key={it.title}>
                  <TidyRow
                    it={it}
                    picked={picked === it.title}
                    busy={busy}
                    onClose={() => void close([it.title], it.title)}
                    onOpen={() => open(it.title)}
                  />
                </li>
              ))}
            </Group>
          )}
        </>
      )}
    </div>
  );
}

/** A closed session's folder that can lose nothing: its size, why, Remove. */
function ReadyRow({ it, busy, onRemove }: { it: ReadyFolder; busy: string; onRemove(): void }) {
  return (
    <div className="tidy-row tidy-failed-row" data-ready={it.id}>
      <span className="tidy-tick tidy-tick-none" aria-hidden="true" />
      <div className="tidy-main">
        <div className="tidy-top">
          <span className="tidy-title">{displayName(it.title)}</span>
          <span className="tidy-age muted">{humanSize(it.bytes)}</span>
        </div>
        <div className="tidy-reason">{it.why}</div>
      </div>
      <div className="tidy-acts">
        <button
          type="button"
          className={btnClass("secondary", "sm") + " tidy-remove"}
          disabled={!!busy}
          title={"Move the folder of " + displayName(it.title) + " (" + humanSize(it.bytes) + ") to Put away. Put back or Reopen brings it back"}
          onClick={onRemove}
        >
          {busy === it.id ? "Putting away…" : "Put away"}
        </button>
      </div>
    </div>
  );
}

/** A folder in the holding folder: where it was, its size, who moved it;
 * Put back (the main button) and Move to Trash under More, asked first
 * (not offered when no Trash is on its disk: the row says where it is). */
function HeldRow({
  h,
  busy,
  asking,
  onPutBack,
  onAsk,
  onEmpty,
  onCancel,
}: {
  h: HeldFolder;
  busy: string;
  asking: boolean;
  onPutBack(): void;
  onAsk(): void;
  onEmpty(): void;
  onCancel(): void;
}) {
  const [more, setMore] = useState(false);
  const name = displayName(h.title || h.path.split("/").pop() || h.id);
  return (
    <div className="tidy-row tidy-failed-row" data-held={h.id}>
      <span className="tidy-tick tidy-tick-none" aria-hidden="true" />
      <div className="tidy-main">
        <div className="tidy-top">
          <span className="tidy-title">{name}</span>
          <span className="tidy-age muted" title={h.at ? "Put away " + new Date(h.at * 1000).toLocaleString() : undefined}>
            {humanSize(h.bytes)}
            {h.at ? " · " + relTime(h.at) : ""}
          </span>
        </div>
        <div className="tidy-reason">{heldLine(h)}</div>
        {more && h.trash !== false && (
          <div className="tidy-more">
            <button
              type="button"
              className={btnClass("quiet", "sm")}
              disabled={!!busy}
              title={"Ask before moving " + name + " to your Trash"}
              onClick={onAsk}
            >
              Move to Trash
            </button>
          </div>
        )}
        {asking && (
          <Confirm
            inline
            title={"Move " + name + " to the Trash?"}
            body={emptyBody(h)}
            verb="Move to Trash"
            onConfirm={onEmpty}
            onCancel={onCancel}
          />
        )}
      </div>
      <div className="tidy-acts">
        <button
          type="button"
          className={btnClass("quiet", "sm") + " tidy-more-toggle"}
          aria-expanded={more}
          title="More"
          onClick={() => setMore((m) => !m)}
        >
          More
        </button>
        <button
          type="button"
          className={btnClass("secondary", "sm") + " tidy-put-back"}
          disabled={!!busy}
          title={"Put it back at " + h.path + ", exactly as it was"}
          onClick={onPutBack}
        >
          {busy === h.id ? "Putting back…" : "Put back"}
        </button>
      </div>
    </div>
  );
}

/** A folder MindFlock moved to the Trash and no longer sees there: its
 * words, and Forget it, whose dialog says what it costs (judge 15, X2). */
function LostRow({
  f,
  busy,
  asking,
  onAsk,
  onCancel,
  onForget,
}: {
  f: LostFolder;
  busy: string;
  asking: boolean;
  onAsk(): void;
  onCancel(): void;
  onForget(): void;
}) {
  return (
    <div className="tidy-row tidy-failed-row" data-lost={f.id}>
      <span className="tidy-tick tidy-tick-none" aria-hidden="true" />
      <div className="tidy-main">
        <div className="tidy-reason">{f.words}.</div>
        {asking && (
          <Confirm inline title={forgetTitle(f)} body={forgetBody(f)} verb="Forget it" onConfirm={onForget} onCancel={onCancel} />
        )}
      </div>
      <div className="tidy-acts">
        <button type="button" className={btnClass("quiet", "sm")} disabled={!!busy} title={FORGET_TITLE} onClick={onAsk}>
          {busy === "f" + f.id ? "Forgetting…" : "Forget it"}
        </button>
      </div>
    </div>
  );
}

/** A folder in the holding folder with no record (judge 15, X2): Move to
 * Trash, asked first, is its only button. */
function StrayRow({ f }: { f: StrayFolder }) {
  const [asking, setAsking] = useState(false);
  const [moving, setMoving] = useState(false);
  const [err, setErr] = useState("");
  const [others, setOthers] = useState<string[] | null>(null);
  const go = async (anyway = false) => {
    setAsking(false);
    setOthers(null);
    setMoving(true);
    setErr("");
    try {
      await trashStray(f.id, f.name, anyway);
    } catch (e) {
      const inUse = inUseOthers(e);
      if (inUse) setOthers(inUse);
      else setErr("Couldn’t move it: " + errMsg(e));
      setMoving(false);
    }
  };
  return (
    <div className="tidy-row tidy-failed-row" data-stray={f.id}>
      <span className="tidy-tick tidy-tick-none" aria-hidden="true" />
      <div className="tidy-main">
        <div className="tidy-reason">
          {f.words}. {f.bytes ? humanSize(f.bytes) + "." : ""}
        </div>
        {err && (
          <div className="tidy-reason tidy-failed-err" role="alert">
            {err}
          </div>
        )}
        {asking && (
          <Confirm inline title={"Move " + f.name + " to the Trash?"} body={strayBody(f)} verb="Move to Trash" onConfirm={() => void go()} onCancel={() => setAsking(false)} />
        )}
        {others && (
          <Confirm inline title={"Move " + f.name + " to the Trash?"} body={othersText(others)} verb="Move anyway" onConfirm={() => void go(true)} onCancel={() => setOthers(null)} />
        )}
      </div>
      <div className="tidy-acts">
        <button type="button" className={btnClass("quiet", "sm")} disabled={moving} title="Ask before moving it to your Trash" onClick={() => setAsking(true)}>
          {moving ? "Moving…" : "Move to Trash"}
        </button>
      </div>
    </div>
  );
}

/** Every pin one held record left, one row (judge 15, X4): its words, one
 * Drop (the dialog names the count and the newest commit), and its single
 * rows on Show. */
function KeptGroupRow({ p }: { p: KeptPin }) {
  const [open, setOpen] = useState(false);
  const [asking, setAsking] = useState(false);
  const [dropping, setDropping] = useState(false);
  const [err, setErr] = useState("");
  const unsure = p.only < 0;
  const drop = async () => {
    setAsking(false);
    setDropping(true);
    setErr("");
    try {
      await dropKeptGroup(p.group || "", p.only);
    } catch (e) {
      setErr("Couldn’t drop them: " + errMsg(e));
      setDropping(false);
    }
  };
  const n = p.only > 0 ? p.only : p.count ?? 0;
  return (
    <div className="tidy-row tidy-failed-row" data-kept-group={p.group}>
      <span className="tidy-tick tidy-tick-none" aria-hidden="true" />
      <div className="tidy-main">
        <div className="tidy-reason">{p.words}.</div>
        {err && (
          <div className="tidy-reason tidy-failed-err" role="alert">
            {err}
          </div>
        )}
        {asking && (
          <Confirm
            inline
            title={"Drop " + (n === 1 ? "1 commit" : n + " commits") + "?"}
            body={dropGroupBody(p)}
            verb="Drop"
            destructive={p.only > 0}
            onConfirm={() => void drop()}
            onCancel={() => setAsking(false)}
          />
        )}
        {open && (
          <ul className="tidy-group-members">
            {(p.members ?? []).map((m) => (
              <li key={m.ref}>
                <KeptPinRow p={m} />
              </li>
            ))}
          </ul>
        )}
      </div>
      <div className="tidy-acts">
        <button type="button" className={btnClass("quiet", "sm")} aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          {open ? "Hide" : "Show " + (p.count ?? (p.members ?? []).length)}
        </button>
        <button
          type="button"
          className={btnClass("quiet", "sm")}
          disabled={dropping || unsure}
          title={unsure ? "MindFlock can’t tell what only these pins hold, so they can’t be dropped here" : "Ask before dropping them"}
          onClick={() => setAsking(true)}
        >
          {dropping ? "Dropping…" : "Drop"}
        </button>
      </div>
    </div>
  );
}

/** A pin a Put back kept: why MindFlock still holds a commit, and Drop
 * (asked first, naming what goes). */
function KeptPinRow({ p }: { p: KeptPin }) {
  const [asking, setAsking] = useState(false);
  const [dropping, setDropping] = useState(false);
  const [err, setErr] = useState("");
  const unsure = p.only < 0;
  const drop = async () => {
    setAsking(false);
    setDropping(true);
    setErr("");
    try {
      await dropKeptPin(p.ref, p.only);
    } catch (e) {
      setErr("Couldn’t drop it: " + errMsg(e));
      setDropping(false);
    }
  };
  return (
    <div className="tidy-row tidy-failed-row" data-kept-pin={p.ref}>
      <span className="tidy-tick tidy-tick-none" aria-hidden="true" />
      <div className="tidy-main">
        <div className="tidy-reason">{keptPinLine(p)}</div>
        {err && (
          <div className="tidy-reason tidy-failed-err" role="alert">
            {err}
          </div>
        )}
        {asking && (
          <Confirm
            inline
            title="Drop this commit?"
            body={dropPinBody(p)}
            verb="Drop"
            destructive={p.only > 0}
            onConfirm={() => void drop()}
            onCancel={() => setAsking(false)}
          />
        )}
      </div>
      <div className="tidy-acts">
        <button
          type="button"
          className={btnClass("quiet", "sm")}
          disabled={dropping || unsure}
          title={unsure ? "MindFlock can’t tell what only this pin holds, so it can’t be dropped here" : "Ask before dropping"}
          onClick={() => setAsking(true)}
        >
          {dropping ? "Dropping…" : "Drop"}
        </button>
      </div>
    </div>
  );
}

/** git's note of a worktree that went to the Trash, kept for its
 * submodules' history (judge 13): Drop asks first, naming it. */
function KeptNoteRow({ n }: { n: KeptNote }) {
  const [asking, setAsking] = useState(false);
  const [dropping, setDropping] = useState(false);
  const [err, setErr] = useState("");
  const drop = async () => {
    setAsking(false);
    setDropping(true);
    setErr("");
    try {
      await dropKeptNote(n.admin, n.name);
    } catch (e) {
      setErr("Couldn’t drop it: " + errMsg(e));
      setDropping(false);
    }
  };
  return (
    <div className="tidy-row tidy-failed-row" data-kept-note={n.admin}>
      <span className="tidy-tick tidy-tick-none" aria-hidden="true" />
      <div className="tidy-main">
        <div className="tidy-reason">{n.words}.</div>
        {err && (
          <div className="tidy-reason tidy-failed-err" role="alert">
            {err}
          </div>
        )}
        {asking && (
          <Confirm
            inline
            title={`Drop the history of ${n.name}'s submodules?`}
            body={dropNoteBody(n)}
            verb="Drop"
            destructive
            onConfirm={() => void drop()}
            onCancel={() => setAsking(false)}
          />
        )}
      </div>
      <div className="tidy-acts">
        <button
          type="button"
          className={btnClass("quiet", "sm")}
          disabled={dropping}
          title="Ask before dropping"
          onClick={() => setAsking(true)}
        >
          {dropping ? "Dropping…" : "Drop"}
        </button>
      </div>
    </div>
  );
}

/** A program a closed session left running (it serves a port, or the
 * Shell tab started it): said with its port, and End it — the person's
 * press, for that very process only. */
function LeftRow({ r }: { r: LeftRunning }) {
  const [ending, setEnding] = useState(false);
  const [err, setErr] = useState("");
  const end = async () => {
    if (ending || r.start == null) return;
    setEnding(true);
    setErr("");
    try {
      await endLeftRunning(r.pid, r.start);
    } catch (e) {
      setErr("Couldn’t end it: " + errMsg(e));
      setEnding(false);
    }
  };
  return (
    <div className="tidy-row tidy-failed-row" data-left={r.pid}>
      <span className="tidy-tick tidy-tick-none" aria-hidden="true" />
      <div className="tidy-main">
        <div className="tidy-reason">{leftRunningLine(r, displayName(r.title))}</div>
        {err && (
          <div className="tidy-reason tidy-failed-err" role="alert">
            {err}
          </div>
        )}
      </div>
      {r.start != null && (
        <div className="tidy-acts">
          <button
            type="button"
            className={btnClass("secondary", "sm") + " tidy-end"}
            disabled={ending}
            title={"End " + (r.command || "this program") + " (pid " + r.pid + ")"}
            onClick={() => void end()}
          >
            {ending ? "Ending…" : "End it"}
          </button>
        </div>
      )}
    </div>
  );
}

/** A closed or deleted session whose cleaning up failed: what is still
 * there, Try again, and Dismiss for one dealt with by hand. */
function TeardownRow({ t }: { t: FailedTeardown }) {
  const [state, setState] = useState<"" | "trying" | "dismissing">("");
  const [err, setErr] = useState("");
  const act = async (what: "trying" | "dismissing") => {
    if (state) return;
    setState(what);
    setErr("");
    try {
      await (what === "trying" ? retryTeardown(t.id) : dismissTeardown(t.id));
    } catch (e) {
      setErr((what === "trying" ? "Couldn’t try again: " : "Couldn’t dismiss it: ") + errMsg(e));
      setState("");
      return;
    }
    // Trying again answers at once and works behind the answer: the row
    // leaves when it is done, or comes back able to be tried once more.
    if (what === "trying") setTimeout(() => setState(""), 5000);
  };
  return (
    <div className="tidy-row tidy-failed-row" data-teardown={t.id}>
      <span className="tidy-tick tidy-tick-none" aria-hidden="true" />
      <div className="tidy-main">
        <div className="tidy-top">
          <span className="tidy-title">{teardownHead(t, displayName(t.title))}</span>
        </div>
        <div className="tidy-reason">{teardownLeft(t)}</div>
        {err && (
          <div className="tidy-reason tidy-failed-err" role="alert">
            {err}
          </div>
        )}
      </div>
      <div className="tidy-acts">
        <button
          type="button"
          className={btnClass("secondary", "sm")}
          disabled={!!state}
          title="Stop listing it. Nothing more is removed"
          onClick={() => void act("dismissing")}
        >
          Dismiss
        </button>
        <button
          type="button"
          className={btnClass("primary", "sm") + " tidy-retry"}
          disabled={!!state}
          title="Finish cleaning up after this session"
          onClick={() => void act("trying")}
        >
          {state === "trying" ? "Trying…" : "Try again"}
        </button>
      </div>
    </div>
  );
}

/** A closed session whose folder the tidy kept: said once, with its one
 * reason and one button — Put it away (its work kept by MindFlock; Open
 * brings the folder back as it was), Open for one put away already, or
 * Delete for kept copies and folders of untracked files (asked first).
 * More shows the rest: Open, Save it to its branch, Throw it away (asked
 * first). Nothing here deletes: the folder moves whole to Put away, where
 * Move to Trash sends it to the person's own Trash. */
function KeptRow({ k, onOpen }: { k: KeptWork; onOpen(): void }) {
  const [state, setState] = useState<"" | "saving" | "asking" | "discarding" | "putting">("");
  const [msg, setMsg] = useState("");
  const [more, setMore] = useState(false);
  const dirty = k.changed + k.untracked > 0;
  const gone = k.ignored || k.copy; // Delete, not Throw away: nothing is saved first
  const run = async (what: "saving" | "discarding" | "putting") => {
    setState(what);
    setMsg("");
    try {
      if (what === "saving") {
        await saveKeptWork(k.id);
        setMsg("Saved to " + (k.branch || "its branch") + ". Its folder can go like any finished one.");
      } else if (what === "putting") {
        await putAwayKeptWork(k.id);
        setMsg("Put away, as it was. Open or Put back brings it back.");
      } else {
        await discardKeptWork(k.id);
        setMsg("Moved to Put away, as it was. Move to Trash there sends it to your Trash.");
      }
    } catch (e) {
      const verb = what === "saving" ? "save it" : what === "putting" ? "put it away" : "throw it away";
      setMsg("Couldn’t " + verb + ": " + errMsg(e));
    } finally {
      setState("");
    }
  };
  const reopen = () => {
    void reopenFromList({ id: k.id, title: k.title });
    onOpen();
  };
  // The one button: what frees the folder and keeps everything, else what
  // the row is for.
  const main = gone
    ? { label: "Delete", title: "Ask before deleting", run: () => setState("asking") }
    : k.saved
    ? { label: "Open", title: "Reopen it: its work is laid back as it was", run: reopen }
    : {
        label: state === "putting" ? "Putting away…" : "Put it away",
        title: "The folder moves whole to Put away, its work with it; Open or Put back brings it back as it was",
        run: () => void run("putting"),
      };
  return (
    <div className="tidy-row tidy-failed-row" data-kept={k.id}>
      <span className="tidy-tick tidy-tick-none" aria-hidden="true" />
      <div className="tidy-main">
        <div className="tidy-top">
          <span className="tidy-title">{keptHead(displayName(k.title))}</span>
        </div>
        <div className="tidy-reason">{keptLeft(k)}</div>
        {msg && (
          <div className="tidy-reason" role="status">
            {msg}
          </div>
        )}
        {more && (
          <div className="tidy-more">
            {!k.copy && !k.saved && <button
              type="button"
              className={btnClass("quiet", "sm")}
              disabled={!!state}
              title="Reopen the session to look at it"
              onClick={reopen}
            >
              Open
            </button>}
            {dirty && !k.saved && !k.ignored && (
              <button
                type="button"
                className={btnClass("quiet", "sm")}
                disabled={!!state}
                title="One commit on its own branch, never pushed"
                onClick={() => void run("saving")}
              >
                {state === "saving" ? "Saving…" : "Save it to its branch"}
              </button>
            )}
            {dirty && !k.saved && !gone && (
              <button
                type="button"
                className={btnClass("quiet", "sm")}
                disabled={!!state}
                title="Ask before throwing the changes away"
                onClick={() => setState("asking")}
              >
                Throw it away
              </button>
            )}
          </div>
        )}
        {state === "asking" && (
          <Confirm
            inline
            title={(k.copy ? "Delete the kept copies " : k.ignored ? "Delete the folder of " : "Throw away the work in ") + displayName(k.title) + "?"}
            body={
              (k.copy ? "They move" : "The folder moves whole") +
              " to Put away below, every file as it is. Move to Trash there sends it to your Trash."
            }
            verb={gone ? "Delete it" : "Throw it away"}
            destructive
            onConfirm={() => void run("discarding")}
            onCancel={() => setState("")}
          />
        )}
      </div>
      <div className="tidy-acts">
        {!gone && (dirty || k.saved) && (
          <button
            type="button"
            className={btnClass("quiet", "sm") + " tidy-more-toggle"}
            aria-expanded={more}
            title="More ways out"
            onClick={() => setMore((m) => !m)}
          >
            More
          </button>
        )}
        <button
          type="button"
          className={btnClass("secondary", "sm")}
          disabled={!!state}
          title={main.title}
          onClick={main.run}
        >
          {main.label}
        </button>
      </div>
    </div>
  );
}

/** A finished session still open: why it is still open, its branch, and
 * one button — Close (nothing to lose), Close, keep branch (unmerged
 * commits), or Open (uncommitted changes or a job running: never closed
 * from here). */
function TidyRow({
  it,
  picked = false,
  busy,
  onClose,
  onOpen,
}: {
  it: Leftover;
  /** The session picked on the rail: marked. */
  picked?: boolean;
  busy: string;
  onClose(): void;
  onOpen(): void;
}) {
  const closes = it.action !== "open";
  return (
    <div
      className={"tidy-row tidy-" + it.action + (picked ? " is-picked" : "")}
      data-leftover={it.title}
      aria-current={picked ? "true" : undefined}
    >
      <span className="tidy-tick tidy-tick-none" aria-hidden="true" />
      <div className="tidy-main">
        <div className="tidy-top">
          <span className="tidy-title">{displayName(it.title)}</span>
          <span className={stateChipClass("quiet") + " tidy-chip tidy-chip-" + it.kind}>{KIND_LABEL[it.kind]}</span>
          <span className="tidy-age muted" title={it.asleep ? "Asleep" : "Idle"}>
            quiet {ageText(it.age_s)}
          </span>
        </div>
        <div className="tidy-reason">
          {it.reason}
          {it.branch && (
            <>
              {" "}
              <code className="tidy-branch">{it.branch}</code>
            </>
          )}
        </div>
      </div>
      <div className="tidy-acts">
        {closes ? (
          <button
            type="button"
            className={btnClass("secondary", "sm") + " tidy-close-one"}
            disabled={!!busy}
            title={ACTION_LABEL[it.action] + ": folder and branch stay; reopen it from Recently closed"}
            onClick={onClose}
          >
            {busy === it.title ? "Closing…" : it.action === "close_keep_branch" ? "Close, keep branch" : "Close"}
          </button>
        ) : (
          <button type="button" className={btnClass("secondary", "sm") + " tidy-open"} onClick={onOpen} title={"Open " + displayName(it.title)}>
            Open
          </button>
        )}
      </div>
    </div>
  );
}
