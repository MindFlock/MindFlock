/** <TileHintLine title /> — the quiet line on a tile's status row while
 * what is typed in its terminal plainly belongs to another session
 * (tileHint.ts): "This looks like billing-export's work, on rig" with
 * [Move it there] and ×. It takes the status row's place for as long as it
 * shows, so it adds no height, covers nothing and never moves the terminal.
 * Its buttons take no key and no focus: a press leaves the keyboard in the
 * terminal (mousedown is not let through), and Tab never stops on them. */

import { useState, useSyncExternalStore } from "react";
import { Icon } from "../../icons";
import { errMsg } from "../../lib/format";
import { sentEntry } from "../../lib/tileSent";
import { toast } from "../../lib/toast";
import { Button } from "../ui/Button";
import { Confirm } from "../ui/Confirm";
import { AlreadyActed, moveSent } from "./sentMove";
import { dismissTileHint, moveFromBox, onTileHintChange, sentFit, tileHint, type TileHint } from "./tileHint";
import { tileLine } from "./fits";
import "./tileHint.css";

function useTileHint(title: string): TileHint | null {
  return useSyncExternalStore(onTileHintChange, () => tileHint(title), () => tileHint(title));
}

/** Keep the keyboard where it is: a press on the line never takes focus. */
const keepFocus = (e: React.MouseEvent) => e.preventDefault();

export function TileHintLine({ title }: { title: string }) {
  const hint = useTileHint(title);
  if (!hint) return null;
  const f = hint.fit;
  const full = tileLine(f) + (f.why ? ". " + f.why : "");
  return (
    <div className="tile-status tile-hint" role="status" data-no-drag onMouseDown={keepFocus}>
      <span className="tile-status-icon" aria-hidden="true">
        <Icon name="route" size={16} />
      </span>
      <span className="tile-hint-text" title={full}>
        <span className="tile-hint-long">This looks like </span>
        <b className="tile-hint-name">{f.name}</b>
        <span>'s work</span>
        {f.computer ? (
          <>
            <span className="tile-hint-sep">, on </span>
            <b className="tile-hint-computer">{f.computer}</b>
          </>
        ) : null}
      </span>
      <Button
        size="sm"
        variant="quiet"
        tabIndex={-1}
        className="tile-hint-move"
        title={"Move these words to " + f.name + (f.computer ? " on " + f.computer : "")}
        onMouseDown={keepFocus}
        onClick={(e) => {
          e.stopPropagation();
          void moveFromBox(title, hint);
        }}
      >
        Move it there
      </Button>
      <Button
        size="sm"
        variant="quiet"
        icon="x"
        tabIndex={-1}
        className="tile-hint-x"
        aria-label="Not this time"
        title="Not this time"
        onMouseDown={keepFocus}
        onClick={(e) => {
          e.stopPropagation();
          dismissTileHint(title);
        }}
      />
    </div>
  );
}

/** The hint or the sent line showing on `title`'s tile (the status row gives
 * way to it), redrawn when either changes. */
export function useTileLine(title: string): boolean {
  return useSyncExternalStore(
    onTileHintChange,
    () => !!tileHint(title) || !!sentFit(title),
    () => !!tileHint(title) || !!sentFit(title)
  );
}

/** "You sent it here. It looks like billing-export's work, on rig" — Enter
 * came before the hint. [Move it there] moves what was just sent (sentMove:
 * out of the queue if it never reached the agent, the agent told to
 * disregard it if it is on it, a question first if it already acted). */
export function SentFitLine({ title }: { title: string }) {
  const sf = useSyncExternalStore(onTileHintChange, () => sentFit(title), () => sentFit(title));
  const [offer, setOffer] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (!sf) return null;
  const f = sf.fit;
  const entry = sentEntry(title);
  const go = async (anyway = false) => {
    if (busy || !entry) return;
    setBusy(true);
    try {
      const moved = await moveSent(title, entry, { kind: "session", title: f.title }, anyway);
      setOffer(null);
      dismissTileHint(title);
      toast(moved.words);
    } catch (err) {
      if (err instanceof AlreadyActed) setOffer(err.message);
      else toast("Couldn't move it: " + errMsg(err), { error: true });
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
    <div className="tile-status tile-hint tile-sent-fit" role="status" data-no-drag onMouseDown={keepFocus}>
      <span className="tile-status-icon" aria-hidden="true">
        <Icon name="route" size={16} />
      </span>
      <span className="tile-hint-text" title={"You sent it here. " + tileLine(f) + (f.why ? ". " + f.why : "")}>
        <span className="tile-hint-long">You sent it here. It looks like </span>
        <b className="tile-hint-name">{f.name}</b>
        <span>'s work</span>
        {f.computer ? (
          <>
            <span className="tile-hint-sep">, on </span>
            <b className="tile-hint-computer">{f.computer}</b>
          </>
        ) : null}
      </span>
      {entry ? (
        <Button
          size="sm"
          variant="quiet"
          tabIndex={-1}
          className="tile-hint-move"
          disabled={busy}
          title={"Move what you just sent to " + f.name + (f.computer ? " on " + f.computer : "")}
          onMouseDown={keepFocus}
          onClick={(e) => {
            e.stopPropagation();
            void go();
          }}
        >
          Move it there
        </Button>
      ) : null}
      <Button
        size="sm"
        variant="quiet"
        icon="x"
        tabIndex={-1}
        className="tile-hint-x"
        aria-label="Not this time"
        title="Not this time"
        onMouseDown={keepFocus}
        onClick={(e) => {
          e.stopPropagation();
          dismissTileHint(title);
        }}
      />
    </div>
      {offer ? (
        <Confirm
          title={"Send it to " + f.name + " anyway?"}
          body={offer}
          verb="Send without undoing"
          busy={busy}
          onConfirm={() => void go(true)}
          onCancel={() => setOffer(null)}
        />
      ) : null}
    </>
  );
}

/** What the tile's status row shows while a hint or a sent line is up. */
export function TileLine({ title }: { title: string }) {
  return tileHint(title) ? <TileHintLine title={title} /> : <SentFitLine title={title} />;
}
