/** "billing-export is on this: you asked about the CSV header there 20 min
 * ago" [Continue there] — above New's Start, when what you type continues
 * work a session already has (wave 1.36; dispatch/fits `want: "new"`).
 *
 * Only when the router is sure. A "likely" says nothing, unless the project
 * has exactly one other session and it is that one: then a muted line, with
 * the same button. Start stays exactly as it is, one press, never blocked:
 * this line only adds a way. A closed session says Reopen; an asleep one is
 * woken by the words. */

import { useEffect, useState } from "react";
import type { Instance } from "../../../api/types";
import { api } from "../../../api/client";
import { errMsg } from "../../../lib/format";
import { selectSession } from "../../../lib/sessionActions";
import { noteSent } from "../../../lib/tileSent";
import { toast } from "../../../lib/toast";
import { Button } from "../../ui/Button";
import { fetchFits, learnRouter, type Fit } from "../../dispatch/fits";

/** The pause in typing before asking. */
export const CONTINUE_WAIT_MS = 600;
/** Shortest text worth asking about. */
export const CONTINUE_MIN_CHARS = 12;

/** Which fit to offer, and how loudly: "sure", "muted" (likely, and the
 * project's only other session), or null. Pure. */
export function offerFor(fits: readonly Fit[], rows: readonly Partial<Instance>[], repoPath: string): { fit: Fit; tone: "sure" | "muted" } | null {
  const top = fits[0];
  if (!top) return null;
  if (top.sure === "yes") return { fit: top, tone: "sure" };
  const repo = String(repoPath || "").replace(/\/+$/, "");
  if (!repo) return null;
  const mine = rows.filter((r) => r.title && !r.device && String(r.path || "").replace(/\/+$/, "") === repo);
  return mine.length === 1 && mine[0].title === top.title ? { fit: top, tone: "muted" } : null;
}

/** The words of the line: "billing-export is on this, on rig: <why>". */
export function continueWords(f: Pick<Fit, "name" | "computer" | "why">): string {
  const why = f.why ? f.why.charAt(0).toLowerCase() + f.why.slice(1) : "";
  return f.name + " is on this" + (f.computer ? ", on " + f.computer : "") + (why ? ": " + why : "");
}

/** Send `text` to the session `fit` names: reopened if closed, woken if
 * asleep, queued if busy. The title it landed in. */
export async function continueThere(fit: Fit, text: string): Promise<string> {
  if (fit.state === "closed") {
    const b = await api<{ title?: string }>("/api/instances/" + encodeURIComponent(fit.title) + "/revive-send", { method: "POST", json: { text } });
    return String(b?.title || fit.title);
  }
  await api("/api/router/send", { method: "POST", json: { text, target: fit.title, how: "continue", reason: fit.why.slice(0, 200) } });
  return fit.title;
}

/** The offer on screen now (one New at a time), so a Start pressed past it
 * can tell the router: "start new anyway". */
let shown: { text: string; title: string } | null = null;

/** Start was pressed with these words: if Continue there was offering a
 * session for them, the router learns they were not that session's. Once. */
export function noteStartedAnyway(text: string): void {
  const t = String(text || "").trim();
  if (!shown || !t || shown.text !== t) return;
  const away = shown.title;
  shown = null;
  learnRouter({ text: t, away });
}

/** The offer New shows now (null: none). */
export function setShownOffer(o: { text: string; title: string } | null): void {
  shown = o;
}

export function ContinueThere({
  text,
  repoPath,
  rows,
  onDone,
}: {
  text: string;
  repoPath: string;
  rows: readonly Partial<Instance>[];
  /** The words went: close New. */
  onDone(): void;
}) {
  const [got, setGot] = useState<{ text: string; fits: Fit[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const t = String(text || "").trim();
  useEffect(() => {
    if (t.length < CONTINUE_MIN_CHARS) return;
    let live = true;
    const id = setTimeout(() => {
      void fetchFits({ text: t, want: "new", ...(repoPath ? { repo: repoPath } : {}) }, rows).then((r) => {
        if (live) setGot({ text: t, fits: r.fits });
      });
    }, CONTINUE_WAIT_MS);
    return () => {
      live = false;
      clearTimeout(id);
    };
    // rows: read when asked, not a reason to ask again.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [t, repoPath]);
  // The answer is kept with the words it was for: a keystroke hides it.
  const offer = got && got.text === t ? offerFor(got.fits, rows, repoPath) : null;
  const offered = offer ? offer.fit.title : "";
  useEffect(() => {
    if (!offered) return;
    setShownOffer({ text: t, title: offered });
    return () => {
      if (shown && shown.text === t && shown.title === offered) setShownOffer(null);
    };
  }, [t, offered]);
  if (!offer) return null;
  const f = offer.fit;
  const verb = f.state === "closed" ? "Reopen" : "Continue there";
  const go = async () => {
    if (busy) return;
    setBusy(true);
    try {
      setShownOffer(null);
      const landed = await continueThere(f, t);
      noteSent(landed, t);
      toast((f.state === "closed" ? "Reopened " : "Sent to ") + f.name + (f.computer ? " on " + f.computer : ""));
      onDone();
      selectSession(landed, { open: true });
    } catch (err) {
      toast("Couldn't send it to " + f.name + ": " + errMsg(err), { error: true });
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className={"nf-continue" + (offer.tone === "muted" ? " nf-continue-muted" : "")} role="status">
      <span className="nf-continue-text">{continueWords(f)}</span>
      <Button
        size="sm"
        variant={offer.tone === "sure" ? "secondary" : "quiet"}
        disabled={busy}
        title={verb + ": the words go to " + f.name + " instead of a new session"}
        onClick={() => void go()}
      >
        {verb}
      </Button>
    </div>
  );
}
