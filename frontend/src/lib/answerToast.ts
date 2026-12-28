import { EXTRA_WORDS } from "./buttonWords";

/** The one toast of an answer about `session` (SPEC §6.3): the press, the
 * server's reply and each step of what it really did (pushed, the PR
 * opened) carry this id, so ui/Toast updates one toast in place instead of
 * stacking one each. Its own module, not lib/toast: tests mock that one. */
export function answerToastId(session: string): string {
  return "answer:" + session;
}

/** The one action on the toast of an answer that cannot be taken back
 * (judge 7 newcomer 2b): words typed into an agent stay with it, so the
 * toast offers no Undo but what S does, "Tell it something…": the top box
 * opens addressed to that session. None for a card with no session (a
 * whole team run's). SPEC §6.2's Undo stays where the answer can really be
 * taken back (lib/deckSend undoKind "server" or "local"). */
export function tellItAction(session: string): { label: string; ariaLabel: string; onClick(): void } | undefined {
  if (!session) return undefined;
  return {
    label: EXTRA_WORDS.tellIt,
    ariaLabel: "Tell " + session + " something",
    onClick: () => void import("../components/omnibox/TopBox").then((m) => m.openTopBox("@" + session + " ")),
  };
}
