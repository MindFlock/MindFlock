/** The Sky guide (round 12): the long-form tutorial behind the Sky's "?"
 * (SkyGuideButton, below) — opened only when asked for; there is no Sky tour
 * any more (SPEC §10.3).
 * Start here opens with the picture in one breath, what the Sky is for and
 * the test every stop passes (lib/onboarding — the same words as the
 * welcome card), in the words of docs/vocabulary.md. A
 * wide `Modal` (`#sky-guide`): a list of sections on the left, the chosen
 * section on the right, each with a small inline sketch drawn in
 * `currentColor` and the theme tokens (SkyGuide.css), so both themes work.
 *
 * Its open flag lives in a tiny store of its own (`useSkyGuide`), not the app
 * store, so anything can open it — the sky's ? (SkyGuideButton), the
 * palette's "Learn the Sky" — and the host only mounts `<SkyGuide />` (in
 * SkyView). Given `open` it is controlled instead (the tests, a future host).
 * No window.prompt/alert/confirm: the desktop app has none. */

import { useState, type KeyboardEvent, type ReactNode } from "react";
import { create } from "zustand";
import { Modal } from "../Modal";
import { SKY_LINE, STOP_TEST, VISION_BREATH } from "../../lib/onboarding";
import { FIX_ROUNDS } from "../../lib/verifyStop";
import "../onboarding/CoachTour.css";
import "./SkyGuide.css";

export const SKY_GUIDE_SECTIONS = [
  { id: "start", title: "Start here" },
  { id: "what", title: "What the Overview is for" },
  { id: "lines", title: "Routes, stops and wires" },
  { id: "stops", title: "Stops and saved routes" },
  { id: "bird", title: "The bird" },
  { id: "halt", title: "Halt points and Remove" },
  { id: "grounded", title: "Routes on their own, and handoffs" },
  { id: "select", title: "Selection" },
  { id: "keys", title: "Tools and the keyboard" },
  { id: "intake", title: "The Incoming work lane" },
  { id: "saved", title: "Where things are saved" },
] as const;

export type SkyGuideSection = (typeof SKY_GUIDE_SECTIONS)[number]["id"];

function sectionOf(id: string | undefined): SkyGuideSection {
  return SKY_GUIDE_SECTIONS.find((s) => s.id === id)?.id ?? SKY_GUIDE_SECTIONS[0].id;
}

interface SkyGuideState {
  /** The section showing, or null while the guide is shut. */
  section: SkyGuideSection | null;
  open(section?: string): void;
  close(): void;
}

export const useSkyGuide = create<SkyGuideState>((set) => ({
  section: null,
  open: (section) => set({ section: sectionOf(section) }),
  close: () => set({ section: null }),
}));

export const openSkyGuide = (section?: string) => useSkyGuide.getState().open(section);
export const closeSkyGuide = () => useSkyGuide.getState().close();

/** The Sky's "?": opens the guide, only when pressed. Keeps the
 * `data-tour="sky-guide"` hook (help places point at it). */
export function SkyGuideButton() {
  return (
    <span className="tour-btn-wrap" data-tour="sky-guide">
      <button type="button" className="tour-btn" aria-label="Learn the Overview" title="Learn the Overview: the guide" onClick={() => openSkyGuide()}>
        ?
      </button>
    </span>
  );
}

/** The keyboard table (Tools and the keyboard), exported for the test. */
export const SKY_GUIDE_KEYS: readonly (readonly [string, string])[] = [
  ["V", "Select tool: routes move by their bars, a drag on empty space selects"],
  ["H", "Pan tool: any drag pans the Overview, a click selects"],
  ["Space (held)", "Pan with the mouse, in either tool"],
  ["0", "Fit every route, titles still readable"],
  ["1", "Fit the focused route to the window"],
  ["+ / −", "Zoom in / out (Ctrl+wheel too)"],
  ["T", "Tidy: every route back in its place, every window minimised"],
  ["Arrows", "Pan (Shift: further); on a selected stop ← → move it"],
  ["Delete", "Remove the selected stop"],
  ["Esc", "Clear the selection, fold an open session, cancel a pick"],
  ["Ctrl+A", "Select every route"],
  ["Enter", "Open the focused route's session; on a stop, its dialog"],
  ["Ctrl+Y", "Switch between Terminals and the Overview"],
  ["Ctrl/Alt+N", "A new session on the Overview (double-click empty space does too)"],
];

// --- The sketches ----------------------------------------------------------
// Small parts so each sketch stays short: a box, a line's bar, the bird.

function Box({ x, y, w = 44, h = 26, cls = "" }: { x: number; y: number; w?: number; h?: number; cls?: string }) {
  return <rect className={"sg-box " + cls} x={x} y={y} width={w} height={h} rx={5} />;
}

function Bar({ x, y, w }: { x: number; y: number; w: number }) {
  return <rect className="sg-bar" x={x} y={y} width={w} height={8} rx={3} />;
}

function BirdMark({ x, y }: { x: number; y: number }) {
  return <path className="sg-bird" d={`M${x - 8} ${y} Q${x - 4} ${y - 6} ${x} ${y} Q${x + 4} ${y - 6} ${x + 8} ${y}`} />;
}

/** A line: its bar, then a row of boxes from `x`; the first is the session. */
function Line({ x, y, n = 4, cls = [] as string[] }: { x: number; y: number; n?: number; cls?: string[] }) {
  return (
    <g>
      <Bar x={x} y={y} w={n * 54 - 10} />
      {Array.from({ length: n }, (_, k) => (
        <g key={k}>
          {k > 0 && <line className="sg-link" x1={x + k * 54 - 10} y1={y + 27} x2={x + k * 54} y2={y + 27} />}
          <Box x={x + k * 54} y={y + 14} cls={k === 0 ? "sg-session" : cls[k] || ""} />
        </g>
      ))}
    </g>
  );
}

function Sketch({ label, children, h = 110 }: { label: string; children: ReactNode; h?: number }) {
  return (
    <svg className="sg-sketch" viewBox={`0 0 320 ${h}`} role="img" aria-label={label}>
      {children}
    </svg>
  );
}

const SKETCHES: Record<SkyGuideSection, ReactNode> = {
  start: (
    <Sketch label="A route: the agent first, two stops joined by wires and a + after them; a stop dragged up from the shelf onto it">
      <Line x={20} y={12} n={3} />
      <rect className="sg-box sg-dash" x={182} y={26} width={26} height={26} rx={5} />
      <text className="sg-text" x={190} y={44}>+</text>
      <BirdMark x={74} y={22} />
      <rect className="sg-chip" x={196} y={82} width={70} height={20} rx={10} />
      <text className="sg-text" x={210} y={96}>Verify</text>
      <path className="sg-arrow" d="M220 82 L200 58 M200 66 L200 58 L208 60" />
      <text className="sg-text" x={20} y={74}>agent → stops → merged</text>
    </Sketch>
  ),
  what: (
    <Sketch label="Panes on the left, the same sessions as routes on the right">
      <rect className="sg-pane" x={8} y={14} width={60} height={38} rx={4} />
      <rect className="sg-pane" x={74} y={14} width={60} height={38} rx={4} />
      <rect className="sg-pane" x={8} y={58} width={126} height={38} rx={4} />
      <path className="sg-arrow" d="M144 55 H170 M164 49 L170 55 L164 61" />
      <Line x={180} y={12} n={2} />
      <Line x={180} y={58} n={2} />
    </Sketch>
  ),
  lines: (
    <Sketch label="A session's outline: its bar on top, the agent first inside, then its stops joined by wires, and a + to add one">
      <rect className="sg-box" x={4} y={8} width={260} height={96} rx={10} />
      <Line x={12} y={30} n={4} />
      <text className="sg-text" x={12} y={22}>name · branch · state · More</text>
      <text className="sg-text" x={12} y={92}>agent</text>
      <text className="sg-text" x={70} y={92}>stops →</text>
      <rect className="sg-box sg-dash" x={228} y={44} width={26} height={26} rx={5} />
      <text className="sg-text" x={236} y={62}>+</text>
    </Sketch>
  ),
  stops: (
    <Sketch label="A saved route on the Overview: one group holding three stops, and its chip on the shelf with a dot per stop">
      <Box x={12} y={24} w={150} h={56} cls="sg-group" />
      <text className="sg-text" x={20} y={38}>Ticket to merge · 2 of 3</text>
      <Box x={20} y={46} w={40} h={24} cls="sg-done" />
      <Box x={66} y={46} w={40} h={24} cls="sg-here" />
      <Box x={112} y={46} w={40} h={24} />
      <rect className="sg-chip" x={196} y={40} width={112} height={26} rx={13} />
      <text className="sg-text" x={208} y={57}>Ticket to merge</text>
      <circle className="sg-dot" cx={290} cy={53} r={2} />
      <circle className="sg-dot" cx={296} cy={53} r={2} />
      <circle className="sg-dot" cx={302} cy={53} r={2} />
    </Sketch>
  ),
  bird: (
    <Sketch label="A route of stops with the bird on the third; a dashed arrow drags it back to the second">
      <Line x={20} y={40} n={5} cls={["", "sg-done", "sg-here"]} />
      <BirdMark x={150} y={46} />
      <path className="sg-arrow sg-dash" d="M146 36 Q120 14 96 36 M98 28 L96 36 L104 36" />
      <text className="sg-text" x={20} y={100}>click: pause / carry on · drag: jump</text>
    </Sketch>
  ),
  halt: (
    <Sketch label="The bird on a stop, and a halt point two stops on wearing a pause badge">
      <Line x={20} y={34} n={5} cls={["", "sg-done", "sg-here"]} />
      <BirdMark x={150} y={40} />
      <rect className="sg-halt" x={236} y={44} width={14} height={14} rx={3} />
      <path className="sg-halt-ink" d="M241 48 V54 M245 48 V54" />
      <text className="sg-text" x={20} y={96}>pause — here, now · halt point — when it arrives</text>
    </Sketch>
  ),
  grounded: (
    <Sketch label="A route with no session: an empty socket on its first stop, its stops, and the Session chip dropped on it">
      <Bar x={20} y={30} w={206} />
      <rect className="sg-box sg-dash" x={20} y={44} width={64} height={26} rx={5} />
      <text className="sg-text" x={26} y={61}>socket</text>
      <Box x={94} y={44} />
      <Box x={148} y={44} />
      <rect className="sg-chip" x={60} y={84} width={70} height={20} rx={10} />
      <text className="sg-text" x={70} y={98}>Session</text>
      <path className="sg-arrow" d="M70 84 L56 74 M56 80 L56 74 L62 74" />
    </Sketch>
  ),
  select: (
    <Sketch label="A dashed marquee drawn over the stops of two routes">
      <Line x={20} y={10} n={4} />
      <Line x={20} y={58} n={4} />
      <rect className="sg-marquee" x={64} y={18} width={118} height={84} rx={2} />
      <path className="sg-arrow" d="M182 102 l10 6 M182 102 l3 -10" />
    </Sketch>
  ),
  keys: (
    <Sketch label="The tool toggle: Select (V) and Pan (H)" h={80}>
      <rect className="sg-toggle" x={60} y={20} width={200} height={34} rx={17} />
      <rect className="sg-toggle-on" x={63} y={23} width={97} height={28} rx={14} />
      <text className="sg-text sg-strong" x={84} y={42}>Select (V)</text>
      <text className="sg-text" x={180} y={42}>Pan (H)</text>
      <text className="sg-text" x={98} y={74}>hold Space: pan in either</text>
    </Sketch>
  ),
  intake: (
    <Sketch label="The Incoming work lane folded to a row of sources, and expanded to show each waiting item with Run">
      <Bar x={12} y={12} w={120} />
      <Box x={12} y={26} w={56} cls="sg-group" />
      <Box x={76} y={26} w={56} cls="sg-group" />
      <text className="sg-text" x={12} y={72}>folded</text>
      <Bar x={168} y={12} w={140} />
      <Box x={168} y={26} w={140} h={70} cls="sg-group" />
      <rect className="sg-row" x={176} y={36} width={124} height={14} rx={3} />
      <rect className="sg-row" x={176} y={56} width={124} height={14} rx={3} />
      <rect className="sg-fly" x={276} y={38} width={20} height={10} rx={3} />
      <rect className="sg-fly" x={276} y={58} width={20} height={10} rx={3} />
      <text className="sg-text" x={168} y={108}>expanded</text>
    </Sketch>
  ),
  saved: (
    <Sketch label="Three places: this browser for the layout, every computer for saved routes, this machine for running routes">
      <rect className="sg-pane" x={16} y={24} width={70} height={46} rx={4} />
      <text className="sg-text" x={22} y={88}>layout: here</text>
      <path className="sg-cloud" d="M136 64 a14 14 0 0 1 4 -27 a18 18 0 0 1 34 -2 a13 13 0 0 1 6 29 Z" />
      <text className="sg-text" x={118} y={88}>saved routes: synced</text>
      <rect className="sg-pane" x={238} y={30} width={60} height={34} rx={4} />
      <line className="sg-link" x1={238} y1={52} x2={298} y2={52} />
      <text className="sg-text" x={226} y={88}>running: this machine</text>
    </Sketch>
  ),
};

// --- The words -------------------------------------------------------------

function Keys() {
  return (
    <table className="sky-guide-keys">
      <thead>
        <tr>
          <th scope="col">Key</th>
          <th scope="col">What it does</th>
        </tr>
      </thead>
      <tbody>
        {SKY_GUIDE_KEYS.map(([k, what]) => (
          <tr key={k}>
            <td>
              <kbd>{k}</kbd>
            </td>
            <td>{what}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

const WORDS: Record<SkyGuideSection, ReactNode> = {
  start: (
    <>
      <p className="sky-guide-breath">
        <b>{VISION_BREATH[0]}</b> {VISION_BREATH.slice(1).join(" ")}
      </p>
      <p>
        The Overview is {SKY_LINE.charAt(0).toLowerCase() + SKY_LINE.slice(1)} The test for every stop: <b>{STOP_TEST.charAt(0).toLowerCase() + STOP_TEST.slice(1)}</b>
      </p>
      <ol className="sky-guide-start">
        <li><b>Each session has a route.</b> Its agent comes first; the stops after it run left to right, along the wires, once the agent's turn ends.</li>
        <li><b>+ adds a stop.</b> Click the <b>+</b> after the last stop, or drag <b>Agent</b>, <b>Wait for me</b>, <b>Ship</b>, <b>Verify</b>, <b>Wait</b> or <b>Loop</b> up from the shelf. Double-click empty space for a new session.</li>
        <li><b>Wire it.</b> Drag from a stop's round port onto another stop to move it there. Double-click a stop to edit it.</li>
        <li><b>The bird shows where the work is.</b> <b>Run</b> (or your next prompt) sets the route going and the bird moves along it. A <b>Wait for me</b> stop holds the route and shows under <b>Needs you</b> on the bell: press <b>Done</b> and it carries on.</li>
        <li><b>Help.</b> The Overview's <b>?</b> opens this guide; the <kbd>?</kbd> key lists every shortcut.</li>
      </ol>
    </>
  ),
  what: (
    <>
      <p>The Overview is the main area's second view, for seeing where all the work is. Every session shows as its route — the same sessions as Terminals, with the same selection and the same open tabs; only the drawing changes. Terminals is for inside the work: talking to the agents.</p>
      <p>Switch with <b>Terminals · Overview</b> on the top bar, or <kbd>Ctrl+Y</kbd>. The chips on the Overview's toolbar choose which routes show, and the find field jumps to one by name.</p>
    </>
  ),
  lines: (
    <>
      <p>Each session draws as a soft outline in its own colour round its <b>route</b>. The outline's <b>bar</b> carries the session's name, its branch, its state and a <b>More</b> menu (open it here, open it in Terminals, show only this route, add a stop, close the session); a double-click on the bar renames it.</p>
      <p>Inside, the first stop is the session's <b>agent</b> ("Claude", "Codex"…): what it is doing now, its state and the bird. A click opens its real terminal in its place (a double-click on its top folds it back); a right-click offers <b>Open terminal</b>, <b>Send a prompt…</b> and <b>Stop</b>, then the session's own menu. Its out port starts the route: its <b>stops</b> follow, free-floating, joined by <b>wires</b>. A <b>worker</b> — a session this session started — is a small outline of its own under its parent's agent: its own agent, its state, and its own route when it runs one; click its agent to open it in place.</p>
      <p>Drag a session by its bar (or its agent) to put it anywhere — it stays there. Drag a single stop to move just that stop: order is the wires, never where a stop sits. <b>Tidy</b> (<kbd>T</kbd>) puts every route back in its place and minimises every open window; the More menu's <b>Tidy</b> does one.</p>
      <p>Every stop has an <b>in port</b> (the square on its left) and an <b>out port</b> (the circle on its right). Drag from an out port: onto a later stop of the same route to move that stop right after this one, onto an earlier one (or itself) to loop back to it, onto another route to give it these stops, or onto empty space to pick a new stop there. The <b>+</b> after the last stop does the same — or just click it. Grab a wire by a stop's in port and pull it onto empty space to split that stop and the ones after it off into a route of their own.</p>
    </>
  ),
  stops: (
    <>
      <p>A <b>stop</b> moves the work, checks the work, or asks you: <b>Agent</b> gives the session's agent a prompt and waits for its turn to settle, <b>Wait for me</b> holds the route until you press Done (it shows under <b>Needs you</b> meanwhile), <b>Ship</b> commits, pushes, opens or merges the PR, <b>Verify</b> has the session's own agent check its work — it comes up with its steps, runs them and shows evidence for each, and the route waits on you for what only a person can confirm, <b>Wait</b> waits a while or until a time of day, <b>Loop</b> sends the route back to an earlier stop, a number of times, every so often. <b>All stops…</b> on the shelf lists the rest, each with what it does.</p>
      <p>Open a stop and its form reads back what the route will do there, in one sentence, as you change it; each option says what it does, its default and its range. <b>If it fails</b> picks what a failure does: <b>Halt</b> stops the route there, red, for you to Run it again or Skip; <b>Let the agent fix it</b> hands the failure to the agent and runs the stop again (up to {FIX_ROUNDS} rounds, then it halts); <b>Skip</b> goes on as if the stop was not there; <b>Ask me</b> waits on you, showing the failure.</p>
      <p>A <b>saved route</b> is a named route kept on the shelf — <i>Ticket to merge</i>, say — that you drag on whole. On the Overview it arrives as a <b>group</b>: one stop with its stops inside, run one by one, reading <i>2 of 3</i> while it does. Double-click it to see and change each of its stops.</p>
      <p>To change a saved route, right-click its chip on the shelf (or open its More menu in <b>All stops…</b>) and pick <b>Edit in Routes</b>: it opens in the route editor on Routes › Saved, where you change its stops (routes already running keep their own copy). The same menu renames, resets or deletes it, or picks what starts it.</p>
    </>
  ),
  bird: (
    <>
      <p>The bird stands on the stop the work is at: bobbing while the session works, gold when the route needs you (the bell lists it under <b>Needs you</b>).</p>
      <p><b>Click</b> the bird to pause the route where it is; click it again on a paused route to carry on. On a halted route — a stop failed, red — a click retries the stop.</p>
      <p><b>Drag</b> the bird onto another stop of the same route to jump there — the stops you can land on light up, and dropping it anywhere else puts it back. Jumping back re-arms the halt points after the stop you land on.</p>
    </>
  ),
  halt: (
    <>
      <p><b>Pause</b> (on the current stop, or a click on the bird) pauses the route where it is. <b>Add halt point</b> on a stop ahead makes it a halt point: the route pauses when it reaches that stop, before doing it, and the stop wears a pause badge; <b>Remove halt point</b> takes it off. <b>Carry on</b> goes on from a pause.</p>
      <p>A <b>halted</b> route is different: a stop failed and its <b>If it fails</b> said Halt. It turns red and waits for <b>Run it again</b>, <b>Skip</b> or <b>Ask agent to fix</b> (the <b>Let the agent fix it</b> failure handling, run once by hand). A route that ended — finished, stopped, or left halted — offers <b>Run again</b> in its More menu: from where it stopped, or from another stop. An agent that went <b>Offline</b> shows a red <b>Offline</b> chip and a <b>Restart</b> button beside it: press Restart to relaunch the agent where it left off.</p>
      <p><b>Remove</b> (🗑, the menu, or <kbd>Delete</kbd>) takes a stop off at once, with <b>Undo</b> in the toast. Removing the stop the route is on asks first, then stops its work and pauses the route right before the next stop; Carry on goes into it. A finished route's stop asks too: removing it clears the whole finished route.</p>
    </>
  ),
  grounded: (
    <>
      <p>Drop a stop or a saved route on empty space and it waits there as a route of its own, with <b>no session</b>: no outline and no agent, just its stops and an empty socket on the first one — <i>wire a session's out port here to run it</i>. Nothing runs until it has a session.</p>
      <p>Give it one by wiring an agent's out port (or its +) to that socket, by dragging the route into a session's outline, by dropping the shelf's <b>Session</b> chip on it (a new session is made and the stops run there), or with its More menu → <b>Run on a session…</b>. The same menu offers <b>Save as a route…</b> and <b>Remove</b>.</p>
      <p>One route can <b>start another</b>: hold <kbd>Shift</kbd> while you drop a wire from a stop onto a route with no session, and a <b>Start a route</b> stop goes in there. The other route then shows a trigger stop — <i>When &lt;route&gt; reaches &lt;stop&gt;</i> — and a dashed wire in the first session's colour; when the first route gets there, the other one takes off on a new session (or the one its dialog names), and the wire follows it there.</p>
    </>
  ),
  select: (
    <>
      <p>Drag across empty space to draw a marquee — everything it touches is selected, routes and stops both (in the Pan tool, Shift+drag). <kbd>Ctrl+A</kbd> selects every route; <kbd>Esc</kbd> clears.</p>
      <p>The selection bar then offers: drag any selected route's bar and they all move; <b>Remove…</b> (it asks first: a session's route closes its session, a route with no session goes); and for stops of one route, <b>Group into a stop</b> and <b>Save as a route…</b>.</p>
    </>
  ),
  keys: (
    <>
      <p>The toolbar's toggle picks how a drag behaves. <b>Select</b> (<kbd>V</kbd>): routes move by their bars and a drag on empty space selects. <b>Pan</b> (<kbd>H</kbd>): nothing moves by dragging — any drag pans, a click focuses a route or selects a stop. Hold <kbd>Space</kbd> to pan in either; the wheel and the middle button pan too.</p>
      <Keys />
    </>
  ),
  intake: (
    <>
      <p>The Incoming work lane, top left, holds work arriving by itself that hasn't started yet: one card per source — tickets, pull requests, issues — with the items in it. Each source says which route its items take.</p>
      <p>Folded it is a row of sources; expand it (the arrow on its head, or double-click the head) to see every item with its <b>Run</b> button. Run starts a session on that item, and its route appears in the Overview.</p>
      <p>Drag the lane by its head like a route; Tidy puts it back.</p>
    </>
  ),
  saved: (
    <>
      <p><b>The layout</b> — where each route sits, its sizes, the Incoming work lane's spot, the tool — is kept per computer, in this browser.</p>
      <p><b>Saved routes</b> live on the server and are synced across your computers, like templates.</p>
      <p><b>Running routes</b> — the stops a session is running and where the bird is — stay on the machine that runs them, never synced.</p>
    </>
  ),
};

export interface SkyGuideProps {
  open: boolean;
  onClose(): void;
  section?: string;
  /** Default true; the tests render it in place. */
  portal?: boolean;
}

/** The guide. With no props it renders itself from `useSkyGuide`. */
export function SkyGuide(p: Partial<SkyGuideProps>) {
  const stored = useSkyGuide((s) => s.section);
  const controlled = p.open !== undefined;
  const open = controlled ? !!p.open : stored !== null;
  const start = controlled ? p.section : (stored ?? undefined);
  const onClose = controlled ? (p.onClose ?? closeSkyGuide) : closeSkyGuide;
  if (!open) return null;
  // Keyed by the asked-for section: asking again while open follows it.
  return <SkyGuideBody key={start ?? ""} start={sectionOf(start)} onClose={onClose} portal={p.portal !== false} />;
}

function SkyGuideBody({ start, onClose, portal }: { start: SkyGuideSection; onClose(): void; portal: boolean }) {
  const [at, setAt] = useState<SkyGuideSection>(start);
  const title = SKY_GUIDE_SECTIONS.find((s) => s.id === at)!.title;
  const k = SKY_GUIDE_SECTIONS.findIndex((s) => s.id === at);
  const onNavKey = (e: KeyboardEvent<HTMLElement>) => {
    const d = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
    if (!d) return;
    e.preventDefault();
    const next = SKY_GUIDE_SECTIONS[(k + d + SKY_GUIDE_SECTIONS.length) % SKY_GUIDE_SECTIONS.length];
    setAt(next.id);
    (e.currentTarget.querySelector(`[data-section="${next.id}"]`) as HTMLElement | null)?.focus();
  };
  return (
    <Modal id="sky-guide" className="sky-guide-modal" onClose={onClose} portal={portal} role="dialog" aria-modal="true" aria-labelledby="sky-guide-title">
      <div className="sky-guide">
        <header className="sky-guide-head">
          <h2 id="sky-guide-title">Learn the Overview</h2>
          <button type="button" className="fl-icon-btn sky-guide-x" aria-label="Close the guide" title="Close (Esc)" onClick={onClose}>
            ×
          </button>
        </header>
        <div className="sky-guide-body">
          <nav className="sky-guide-nav" aria-label="Sections" onKeyDown={onNavKey}>
            {SKY_GUIDE_SECTIONS.map((s, n) => (
              <button
                key={s.id}
                type="button"
                data-section={s.id}
                className={"fl-stopmenu-item sky-guide-nav-item" + (s.id === at ? " on" : "")}
                aria-current={s.id === at ? "true" : undefined}
                onClick={() => setAt(s.id)}
              >
                <span className="sky-guide-n">{n + 1}</span>
                {s.title}
              </button>
            ))}
          </nav>
          <section className="sky-guide-page" aria-labelledby="sky-guide-page-title" data-section={at}>
            <h3 id="sky-guide-page-title">{title}</h3>
            <div className="sky-guide-sketch">{SKETCHES[at]}</div>
            <div className="sky-guide-words">{WORDS[at]}</div>
            <div className="sky-guide-foot">
              <button type="button" className="test-btn" disabled={k === 0} onClick={() => setAt(SKY_GUIDE_SECTIONS[k - 1].id)}>
                Back
              </button>
              <span className="muted">
                {k + 1} of {SKY_GUIDE_SECTIONS.length}
              </span>
              {k < SKY_GUIDE_SECTIONS.length - 1 ? (
                <button type="button" className="btn-primary" onClick={() => setAt(SKY_GUIDE_SECTIONS[k + 1].id)}>
                  Next: {SKY_GUIDE_SECTIONS[k + 1].title}
                </button>
              ) : (
                <button type="button" className="btn-primary" onClick={onClose}>
                  Done
                </button>
              )}
            </div>
          </section>
        </div>
      </div>
    </Modal>
  );
}
