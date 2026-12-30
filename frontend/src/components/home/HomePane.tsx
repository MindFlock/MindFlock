/** Home: one pane for every computer (HOME-DESIGN.md, layout A). Read from
 * top to bottom it is the thread of everything typed in Home, the top box,
 * New and the phone, oldest first, opening at the newest; what needs you is
 * one line above it, pressed to step through. In the lazy chunk
 * (lazyPages.ts): the grid's Home pane and the phone draw it from there. */

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Icon } from "../../icons";
import { Button } from "../ui/Button";
import { clockWords } from "../../lib/tileState";
import { fetchEarlier, useHome } from "./useHome";
import { EntryView, type EntryProps } from "./HomeThread";
import { needsWords, needsYou, legRowTitle, type AnsweredHere, type HomeAgent, type HomeComputer, type HomeHost, type HomeLeg } from "./homeApi";
import { ConfirmBlock, LegActs, LegAnswer, ReplyActs, openHomeAgent, useAnsweredHere } from "./homeActs";
import { HomeField, PendingSends } from "./HomeField";
import { StartLine } from "../firstrun/StartLine";
import { onHomeAt, peekHomeAt, takeHomeAt } from "./homeOpen";
import "./home.css";

/** Every computer Home knows, the home computer first. */
export function homeComputers(host: HomeHost): HomeComputer[] {
  const list = host.computers.slice();
  if (!list.some((c) => c.name === host.computer)) {
    list.unshift({ name: host.computer, this_computer: host.this_computer, on: host.on, can_host: true });
  }
  return list.sort((a, b) => (a.name === host.computer ? -1 : b.name === host.computer ? 1 : 0));
}

/** Home's agent's state in words; when it waits on the person in its own
 * terminal (a question, or a screen of its own such as a sign-in), with
 * Open Home's agent beside it on the computer it runs on. */
export function AgentLine({ agent, here }: { agent: HomeAgent; here: boolean }) {
  const waits = agent.state === "asks";
  return (
    <div className={"home-agent" + (waits ? " is-waiting" : "")} role={waits ? "status" : undefined}>
      <span className="home-agent-line">{agent.line}</span>
      {waits && here ? (
        <Button size="sm" variant="secondary" className="home-agent-open" onClick={openHomeAgent}>
          Open Home's agent
        </Button>
      ) : null}
    </div>
  );
}

/** "Lives on mac-mini" and a dot per computer; a computer older than 1.0
 * shows its version (it sends and is sent to, but holds no Home). */
export function HomeTop({ host, agent }: { host: HomeHost; agent: HomeAgent }) {
  const all = homeComputers(host);
  return (
    <div className="home-top">
      <div className="home-comps">
        <span className={"home-comps-home" + (host.on ? "" : " is-off")}>
          Lives on {host.computer}
          {host.this_computer ? " (this one)" : ""}
          {host.on ? "" : " · off"}
        </span>
        <span className="home-comps-all">
          {all.map((c) => (
            <span
              key={c.name}
              className={"home-comp" + (c.on ? "" : " is-off")}
              title={c.name + (c.on ? "" : " is off") + (c.version ? " · MindFlock " + c.version : "")}
            >
              <span className="home-comp-dot" aria-hidden="true" />
              {c.name}
              {c.can_host === false && c.version ? <span className="home-comp-ver">{c.version}</span> : null}
            </span>
          ))}
        </span>
      </div>
      {agent.enabled ? <AgentLine agent={agent} here={host.this_computer} /> : null}
    </div>
  );
}

/** Home's computer is off, or Home moved: never a dead pane, never two
 * threads. What is above is the last copy; sends still go. */
export function OffBanner({ host }: { host: HomeHost }) {
  if (host.read_only && host.moved_to) {
    return (
      <div className="home-off" role="status">
        <Icon name="moon" size={14} />
        <div className="home-off-text">
          <b>Home moved to {host.moved_to}.</b> This is the copy from before the move; what you send goes to {host.moved_to}'s Home.
        </div>
      </div>
    );
  }
  if (host.on) return null;
  const here = host.computers.find((c) => c.this_computer)?.name || "this computer";
  return (
    <div className="home-off" role="status">
      <Icon name="moon" size={14} />
      <div className="home-off-text">
        <b>{host.computer} is off.</b> Home lives there, so above is its last copy
        {host.copy_at ? " (" + clockWords(host.copy_at) + ")" : ""}. What you send now goes straight from {here} to the session, and joins
        Home's thread when {host.computer} is back. Questions for Home's agent wait for it.
        {host.pending ? " " + host.pending + " sent from here wait to join." : ""}
      </div>
    </div>
  );
}

/** What needs you, as ONE line: "2 need you", pressed to step to the next
 * one in the thread (never a stack of rows over it). */
export function NeedsLine({ count, onStep }: { count: number; onStep: () => void }) {
  if (!count) return null;
  return (
    <button type="button" className="home-needs" onClick={onStep} title="Show the next one that needs you">
      <span className="home-needs-dot" aria-hidden="true" />
      {needsWords(count, true)}
      <span className="home-muted">· show</span>
    </button>
  );
}

/** The first day: what Home is, in three lines. */
export function FirstDay() {
  return (
    <div className="home-first">
      <h2>Say what you want done</h2>
      <p>
        Type it below. Home finds the session that already has it, on any of your computers, or starts one. What you typed stays here, with
        where it went and what came of it, so you never need to remember which session has it.
      </p>
      <StartLine />
    </div>
  );
}

/** How many entries are drawn at a time. */
export const SHOWN_STEP = 80;

export interface HomePaneProps extends Pick<EntryProps, "legActs" | "legAnswer" | "confirm" | "replyActs"> {
  /** The field under the thread. */
  field?: ReactNode;
  /** Drawn after the last entry: sends on their way. */
  after?: ReactNode;
  /** Questions answered here a moment ago: they no longer count. */
  answered?: AnsweredHere;
  /** The thread folded to one line (New session chosen): the field and its
   * cards take the room. `onUnfold` brings it back. */
  folded?: boolean;
  onUnfold?: () => void;
}

/** The thread folded while New session is chosen, until one press or
 * Escape brings it back. Pure. */
export function foldState(newOn: boolean, opened: boolean): boolean {
  return newOn && !opened;
}

/** A leg's question, or "Answered" once it was answered here. */
function answerFor(answered: AnsweredHere) {
  return (leg: HomeLeg) => (answered(legRowTitle(leg)) ? <div className="home-muted">Answered.</div> : <LegAnswer leg={leg} />);
}

/** `large`: open over the grid, where Escape closes Home (HomeOverView) — it
 * does not first bring back a thread folded for New session: one key, one
 * meaning, typed words or not. In the tile Escape brings the thread back. */
export function HomePane({ large = false }: { large?: boolean } = {}) {
  const { data, isError } = useHome();
  const answered = useAnsweredHere();
  const [newOn, setNewOn] = useState(false);
  const [opened, setOpened] = useState(false);
  const folded = foldState(newOn, opened);
  if (data === undefined) {
    return <div className="home">{isError ? <div className="home-note">Home can't be read right now. It tries again by itself.</div> : null}</div>;
  }
  if (data === null) {
    return (
      <div className="home">
        <div className="home-note">This MindFlock has no Home yet: it comes with the next update.</div>
      </div>
    );
  }
  return (
    <HomeView
      page={data}
      answered={answered}
      folded={folded}
      onUnfold={() => setOpened(true)}
      field={
        <HomeField
          agent={data.agent}
          computers={data.host.computers}
          onMode={(m) => {
            setNewOn(m === "new");
            setOpened(false);
          }}
          onEscape={() => (folded && !large ? (setOpened(true), true) : false)}
        />
      }
      after={<PendingSends />}
      legActs={(leg, entry) => <LegActs entry={entry} leg={leg} />}
      legAnswer={answerFor(answered)}
      confirm={(entry) => <ConfirmBlock entry={entry} />}
      replyActs={(entry) => <ReplyActs entry={entry} here={data.host.this_computer} />}
    />
  );
}

export function HomeView({
  page,
  field,
  after,
  answered,
  folded = false,
  onUnfold,
  ...entryHooks
}: HomePaneProps & { page: NonNullable<ReturnType<typeof useHome>["data"]> }) {
  const { entries, host, agent, more } = page;
  // Read on another computer while Home's is off: an open answer says so.
  const homeOff = !host.this_computer && host.on === false;
  const waiting = useMemo(() => entries.filter((e) => needsYou(e, answered)).map((e) => e.id), [entries, answered]);
  // "goes in 4 s" counts down here: the server sends seconds_left once.
  const counting = entries.some((e) => e.legs.some((l) => l.state === "waiting"));
  const [, tick] = useState(0);
  useEffect(() => {
    if (!counting) return;
    const t = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, [counting]);
  const [current, setCurrent] = useState<string | null>(null);
  const scroller = useRef<HTMLDivElement | null>(null);
  const [earlier, setEarlier] = useState<"" | "busy" | "failed">("");

  // Step to the next one that needs you, newest first, round again.
  const step = useCallback(() => {
    if (!waiting.length) return;
    const order = waiting.slice().reverse();
    const at = current ? order.indexOf(current) : -1;
    const next = order[(at + 1) % order.length];
    setCurrent(next);
    const el = scroller.current?.querySelector<HTMLElement>('[data-id="' + CSS.escape(next) + '"]');
    el?.scrollIntoView({ block: "center" });
    // A part not sure where it goes: the keyboard on its first place, so 1
    // to 4 pick at once.
    el?.querySelector<HTMLButtonElement>("button.home-held-row")?.focus({ preventScroll: true });
  }, [waiting, current]);
  useEffect(() => {
    if (current && !waiting.includes(current)) setCurrent(null);
  }, [waiting, current]);

  // Opened at one entry (homeOpen's openHomeAt: Incoming's "Answer in
  // Home"): to the middle once the thread has it, the keyboard on its
  // interview's first answer.
  const [at, setAt] = useState<string | null>(() => peekHomeAt());
  useEffect(() => onHomeAt(() => setAt(peekHomeAt())), []);
  useEffect(() => {
    if (!at || !entries.some((e) => e.id === at)) return;
    takeHomeAt();
    setAt(null);
    setCurrent(at);
    const el = scroller.current?.querySelector<HTMLElement>('[data-id="' + CSS.escape(at) + '"]');
    el?.scrollIntoView({ block: "center" });
    el?.querySelector<HTMLElement>(".home-start :is(textarea, input, button)")?.focus({ preventScroll: true });
  }, [at, entries]);

  // Copies kept while home was off sit after the last copy, under the banner.
  const kept = entries.filter((e) => e.kept === "waiting");
  const all = kept.length ? entries.filter((e) => e.kept !== "waiting") : entries;
  // The newest SHOWN_STEP open at once (300 would miss the 200 ms bar);
  // Earlier shows the next ones already read, then asks the server.
  const [shown, setShown] = useState(SHOWN_STEP);
  const thread = all.length > shown ? all.slice(-shown) : all;
  const hidden = all.length - thread.length;

  const loadEarlier = () => {
    if (hidden > 0) {
      setShown((n) => n + SHOWN_STEP);
      return;
    }
    if (!entries.length) return;
    setEarlier("busy");
    fetchEarlier(entries[0].id).then(
      () => setEarlier(""),
      () => setEarlier("failed")
    );
  };

  // Folded, the needs line is the one line: pressed, the thread comes back
  // on the one that needs you.
  const unfoldTo = () => {
    onUnfold?.();
    requestAnimationFrame(step);
  };

  return (
    <div className={"home" + (folded ? " is-folded" : "")} aria-label="Home">
      <HomeTop host={host} agent={agent} />
      <NeedsLine count={waiting.length} onStep={folded ? unfoldTo : step} />
      {folded && !waiting.length && entries.length ? (
        <button type="button" className="home-fold" onClick={onUnfold} title="Escape">
          Your thread · show
        </button>
      ) : null}
      {/* column-reverse: opens at the newest without a scroll on load. */}
      <div className="home-scroll" ref={scroller} hidden={folded}>
        <div className="home-thread">
          {more || hidden > 0 ? (
            <div className="home-earlier">
              <Button size="sm" variant="quiet" disabled={earlier === "busy"} onClick={loadEarlier}>
                {earlier === "failed" ? "Couldn't load, try again" : "Earlier"}
              </Button>
            </div>
          ) : null}
          {entries.length === 0 ? <FirstDay /> : null}
          {thread.map((e) => (
            <EntryView key={e.id} entry={e} current={e.id === current} needs={waiting.includes(e.id)} homeOff={homeOff} {...entryHooks} />
          ))}
          {!host.on || host.read_only ? <OffBanner host={host} /> : null}
          {kept.map((e) => (
            <EntryView key={e.id} entry={e} current={e.id === current} needs={waiting.includes(e.id)} homeOff={homeOff} {...entryHooks} />
          ))}
          {after}
        </div>
      </div>
      {field}
    </div>
  );
}
