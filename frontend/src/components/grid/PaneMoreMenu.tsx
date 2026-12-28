/** The tile head's ⋯ (SPEC §5.4): a ui/Menu with the session head (agent
 * logo · name · "branch · agent"), its rows built by lib/paneHeader
 * `tileMenuEntries` from the session's one menu model (lib/sessionMenu) —
 * Rename… · Open in its own window · Route ▸ · Git ▸ · History · Copy history
 * · Cost · Memory · Account ▸ · Move to ▸ · Keep open · Hide · Reset ·
 * Workers ▸ · More ▸ · and, red behind a hairline, Close session….
 *
 * Close session… and every row that asks first (Delete…, Stop the route…)
 * open a ui/Confirm here, never act at once.
 *
 * The rows are built when it opens, so they read the session as it is then.
 * The menu itself is portalled to <body> by ui/Menu (placement.ts): inside a
 * pane, `container-type` makes the pane the containing block of a fixed
 * child, which once let the pane below paint over a menu. React still
 * bubbles its presses through this component, so they stop here rather than
 * reach the pane's own mousedown (focus, drag). */

import { useState, type ReactNode } from "react";
import { Menu, useMenuTrigger, type MenuEntry, type MenuHead } from "../ui/Menu";
import { Tooltip } from "../ui/Tooltip";
import { Confirm } from "../ui/Confirm";
import { Icon } from "../../icons";
import { errorPop } from "../../lib/errorPop";
import { refusedDelete } from "../../lib/sessionActions";

/** What a row that asks first hands the menu. */
export interface MenuAsk {
  /** The row's own words ("Delete…", "Stop the route…"). */
  label: string;
  /** The line that says what happens and what is kept. */
  question: string;
  /** The Confirm's own question and verb, when the label + name would read
   * wrong ("Stop the route on api-auth?", "Stop the route"). */
  title?: string;
  verb?: string;
  run(): unknown;
}

export interface MenuAsker {
  onClose(): void;
  onConfirm(item: MenuAsk): void;
}

type Asking = { kind: "close" } | ({ kind: "item" } & MenuAsk);

export function PaneMoreMenu({
  build,
  head,
  name,
  closeBody,
  onCloseSession,
  btnRef,
}: {
  /** The rows, built at open (lib/paneHeader tileMenuEntries). */
  build: (ask: MenuAsker) => MenuEntry[];
  head: MenuHead;
  /** The session's name, for the Confirm's question ("Close api-auth?"). */
  name: string;
  /** What closing keeps, and how to undo it. */
  closeBody: ReactNode;
  onCloseSession(): void;
  /** Also handed to the fast-track and Workers pickers as their anchor while
   * their own head buttons are in ⋯. */
  btnRef?: (el: HTMLButtonElement | null) => void;
}) {
  const m = useMenuTrigger<HTMLButtonElement>();
  const [asking, setAsking] = useState<Asking | null>(null);
  const ask: MenuAsker = {
    onClose: () => setAsking({ kind: "close" }),
    onConfirm: (item) => setAsking({ kind: "item", ...item }),
  };
  const verbOf = (label: string) => label.replace(/…$/, "").trim();

  return (
    <span className="pane-more-wrap" onMouseDown={(e) => e.stopPropagation()}>
      <Tooltip label="More">
        <button
          {...m.triggerProps}
          ref={(el) => {
            m.triggerProps.ref.current = el;
            btnRef?.(el);
          }}
          type="button"
          className={"act pane-more" + (m.open ? " open" : "")}
          aria-label="Session menu"
          data-tip="More"
          onClick={(e) => {
            e.stopPropagation();
            m.triggerProps.onClick();
          }}
        >
          <Icon name="more" size={14} />
        </button>
      </Tooltip>
      {m.open && <Menu {...m.menuProps} label="Session" head={head} entries={build(ask)} align="end" pinFrom="close" />}
      {asking?.kind === "close" && (
        <Confirm
          title={"Close " + name + "?"}
          body={closeBody}
          verb="Close session"
          destructive
          onCancel={() => setAsking(null)}
          onConfirm={() => {
            setAsking(null);
            onCloseSession();
          }}
        />
      )}
      {asking?.kind === "item" && (
        <Confirm
          title={asking.title || verbOf(asking.label) + " " + name + "?"}
          body={asking.question}
          verb={asking.verb || verbOf(asking.label)}
          destructive
          onCancel={() => setAsking(null)}
          onConfirm={() => {
            const run = asking.run;
            setAsking(null);
            // A Delete the server refused (another session works in the
            // folder) says who holds it, as the sidebar's menu does.
            void Promise.resolve(run()).then((res) => {
              const refused = refusedDelete(name, res);
              if (refused) errorPop(...refused);
            });
          }}
        />
      )}
    </span>
  );
}
