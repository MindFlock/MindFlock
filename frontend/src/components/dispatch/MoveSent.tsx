/** "Move it…" on a tile's "You sent: …" line (wave 1.28): pick a session,
 * New session or Keep it as an idea; the words go there (moveSent). It
 * stays on the session after the line has gone (lib/tileSent MOVE_KEEP_MS):
 * a wrong place is often seen only once the agent answered. When the first
 * agent already acted, say so plainly and offer to send without undoing
 * (ui/Confirm). */

import { useEffect, useState, useSyncExternalStore } from "react";
import type { IconName } from "../../icons";
import { useInstances } from "../../state/queries";
import { errMsg } from "../../lib/format";
import { onSentChange, sentEntry } from "../../lib/tileSent";
import { toast } from "../../lib/toast";
import { windowName } from "../../lib/windowName";
import { Button } from "../ui/Button";
import { Confirm } from "../ui/Confirm";
import { Menu, useMenuTrigger, type MenuEntry } from "../ui/Menu";
import { useDispatch } from "./dispatchStore";
import { AlreadyActed, KEEP_AS_IDEA, likelyHome, moveSent, type MoveTo } from "./sentMove";

/** Sessions offered, at most (the most recently active first). */
const OFFERED = 8;

/** What `title` was last sent (lib/tileSent), redrawn when it changes. */
function useSent(title: string) {
  return useSyncExternalStore(onSentChange, () => sentEntry(title), () => sentEntry(title));
}

export function MoveSent({ title }: { title: string }) {
  const entry = useSent(title);
  const m = useMenuTrigger();
  const { data: instances } = useInstances();
  const [offer, setOffer] = useState<{ to: MoveTo; words: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [best, setBest] = useState("");
  const words = entry?.text || "";
  useEffect(() => {
    // Asked once the menu opens: the likeliest session leads the list.
    if (!m.open || !words) return;
    let live = true;
    void likelyHome(title, words).then((t) => {
      if (live) setBest(t);
    });
    return () => {
      live = false;
    };
  }, [m.open, title, words]);
  if (!entry) return null;

  const go = async (to: MoveTo, anyway = false) => {
    if (busy) return;
    setBusy(true);
    try {
      const moved = await moveSent(title, entry, to, anyway);
      setOffer(null);
      toast(moved.words);
      // A Dispatch piece moved: its trail shows the new place.
      if (entry.from) void useDispatch.getState().load();
    } catch (err) {
      if (err instanceof AlreadyActed) setOffer({ to: err.to, words: err.message });
      else toast("Couldn't move it: " + errMsg(err));
    } finally {
      setBusy(false);
    }
  };

  const others = (instances || [])
    .filter((i) => i.title && i.title !== title && !i.device && !String(i.title).includes("::"))
    .sort((a, b) => (a.title === best ? -1 : b.title === best ? 1 : Number(b.activity_since || 0) - Number(a.activity_since || 0)))
    .slice(0, OFFERED);
  const entries: MenuEntry[] = [
    ...(others.length ? [{ kind: "group" as const, label: "Sessions" }] : []),
    ...others.map((i) => ({
      id: "s:" + i.title,
      label: windowName(i.title),
      icon: "terminal" as IconName,
      onSelect: () => void go({ kind: "session", title: i.title }),
    })),
    { kind: "group" as const },
    { id: "new", label: "New session", icon: "plus" as IconName, onSelect: () => void go({ kind: "new" }) },
    { id: "idea", label: KEEP_AS_IDEA, icon: "idea" as IconName, onSelect: () => void go({ kind: "idea" }) },
  ];
  const where = offer ? (offer.to.kind === "session" ? windowName(offer.to.title) : "a new session") : "";
  const ask = offer?.to.kind === "idea" ? "Keep it as an idea anyway?" : "Send it to " + where + " anyway?";
  return (
    <>
      <Button size="sm" variant="quiet" className="tile-move-sent" disabled={busy} title="Sent to the wrong session? Move the words elsewhere" {...m.triggerProps}>
        Move it…
      </Button>
      {m.open ? <Menu {...m.menuProps} label="Move it to" side="bottom" align="end" entries={entries} /> : null}
      {offer ? (
        <Confirm
          title={ask}
          body={offer.words}
          verb="Send without undoing"
          busy={busy}
          onConfirm={() => void go(offer.to, true)}
          onCancel={() => setOffer(null)}
        />
      ) : null}
    </>
  );
}
