/** Pictures and files in the top box (and its larger panel): paste, drop or
 * pick them (the paperclip); each shows as a chip at once, its code goes
 * into the words once it is in Shared files (components/hub/HubAttach
 * useHubComposer). What this adds for a box that sends:
 *
 *  - Enter (or a row clicked) while a file is still on its way waits for it
 *    — "Sending the picture…" — and then does what it was asked, with the
 *    code in the words. It never sends without it.
 *  - Only pictures, no words: nothing guesses where they go. The box asks
 *    (pick a place below, or add words); a place picked by hand sends them.
 *
 * The server keeps a code out of the router's split and gives the agent a
 * path that exists where it runs (core.route_codes, core.paste_paths). */

import { useRef, type RefObject } from "react";
import { useHubComposer, attachedRefs, type HubComposer } from "../hub/HubAttach";
import { retractToast, toast } from "../../lib/toast";

/** The toast's id while a send waits for its files. */
export const WAIT_TOAST = "top-box-files";
export const WAIT_WORDS = "Sending the picture…";
export const ALONE_WORDS = "Where should it go? Pick a place below, or add a few words.";

/** The words without their shared-file codes (and spaces). */
export function wordsOnly(text: string): string {
  let out = String(text || "");
  for (const ref of attachedRefs(out)) {
    const m = /^file(?:@([a-z0-9-]+))?:([a-z0-9]+)$/.exec(ref);
    // The server's alphabet (core.hub: no i, l, o, 0, 1): "file:line" is words.
    if (!m || !/^[a-hjkmnp-z2-9]{4,8}$/.test(m[2])) continue;
    const re = new RegExp("(?<![A-Za-z0-9_./:@-])(?:file|hub)" + (m[1] ? "@" + m[1] : "") + ":" + m[2] + "(?![A-Za-z0-9_])", "gi");
    out = out.replace(re, " ");
  }
  return out.trim();
}

/** Only codes, no words. */
export function codesOnly(text: string): boolean {
  return attachedRefs(text).length > 0 && !wordsOnly(text);
}

export interface TopBoxFiles {
  composer: HubComposer;
  /** Call before a send. True: a file is on its way — ``again`` runs once
   * it is in (after the box drew the new words); the caller stops now. */
  waitThen(again: () => void): boolean;
}

export function useTopBoxFiles(box: RefObject<HTMLTextAreaElement | null>, value: string, setValue: (v: string) => void): TopBoxFiles {
  const composer = useHubComposer({ box, value, setValue, takeBack: true });
  const waiting = useRef(false);
  const latest = useRef(composer);
  latest.current = composer;
  return {
    composer,
    waitThen(again) {
      if (!latest.current.busy) return false;
      if (waiting.current) return true; // one wait at a time; its send follows
      waiting.current = true;
      toast(WAIT_WORDS, { id: WAIT_TOAST });
      void latest.current
        .ready()
        .then(
          () =>
            // The box draws the words with their code first; then the send.
            new Promise<void>((done) => setTimeout(done, 0))
        )
        .then(() => {
          waiting.current = false;
          retractToast(WAIT_WORDS);
          again();
        });
      return true;
    },
  };
}

/** Enter again on ``el`` (the box's own key handling, with its state as it
 * is now). */
export function pressEnter(el: HTMLElement | null): void {
  el?.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
}
