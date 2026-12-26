/** The one toast of an answer about `session` (SPEC §6.3): the press, the
 * server's reply and each step of what it really did (pushed, the PR
 * opened) carry this id, so ui/Toast updates one toast in place instead of
 * stacking one each. Its own module, not lib/toast: tests mock that one. */
export function answerToastId(session: string): string {
  return "answer:" + session;
}
