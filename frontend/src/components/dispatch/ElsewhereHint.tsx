/** <ElsewhereHint text here onSendThere /> — the quiet line under a session's
 * message box when the words plainly belong to another session (elsewhere.ts).
 * "Send it there instead" hands the words to the caller, which sends them to
 * that session; × closes the line for this text. Nothing here ever stops a
 * send. */

import { useEffect, useState } from "react";
import { windowName } from "../../lib/windowName";
import { Button } from "../ui/Button";
import "./elsewhere.css";
import { HINT_WAIT_MS, dismissElsewhere, fetchElsewhere, isDismissed, type ElsewhereHint as Hint } from "./elsewhere";

/** The hint for what is typed, after a pause; null while typing on. The
 * answer is kept with the words it was asked for, so a keystroke hides it
 * without a setState: nothing is set inside the effect itself (a setState
 * there on every keystroke ran React past its update limit and lost typed
 * letters, seen in the preview). */
export function useElsewhere(here: string, text: string): [Hint | null, () => void] {
  const [got, setGot] = useState<{ here: string; text: string; hint: Hint | null } | null>(null);
  const [, bump] = useState(0);
  useEffect(() => {
    let live = true;
    const id = setTimeout(() => {
      void fetchElsewhere(here, text).then((hint) => {
        if (live) setGot({ here, text, hint });
      });
    }, HINT_WAIT_MS);
    return () => {
      live = false;
      clearTimeout(id);
    };
  }, [here, text]);
  const close = () => {
    dismissElsewhere(here, text);
    bump((n) => n + 1);
  };
  const hint = got && got.here === here && got.text === text ? got.hint : null;
  return [hint && !isDismissed(here, text) ? hint : null, close];
}

export function ElsewhereHint({ here, text, onSendThere }: { here: string; text: string; onSendThere(title: string): void }) {
  const [hint, close] = useElsewhere(here, text);
  if (!hint) return null;
  const name = windowName(hint.title);
  return (
    <div className="elsewhere-hint" role="status" data-no-drag>
      <span className="elsewhere-hint-text">This looks like {name}'s work.</span>
      <Button size="sm" variant="quiet" onClick={() => onSendThere(hint.title)}>
        Send it there instead
      </Button>
      <Button size="sm" variant="quiet" aria-label="Not this time" title="Not this time" onClick={close}>
        ×
      </Button>
    </div>
  );
}
