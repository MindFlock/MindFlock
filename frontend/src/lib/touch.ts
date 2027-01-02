/** A touch screen (a coarse pointer): where keyboard shortcuts mean nothing
 * and a double click is a double tap (the newcomer walk on the phone, P3/P5).
 * False where it cannot be told (tests, no matchMedia). */
export function isTouch(): boolean {
  try {
    return typeof window !== "undefined" && !!window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
  } catch {
    return false;
  }
}

/** A sentence without its parenthesised shortcuts on a touch screen:
 * "Or New (Alt+N) starts one." → "Or New starts one." (P5). */
export function withoutKeys(text: string, touch = isTouch()): string {
  return touch ? text.replace(/ \((?:Alt|Ctrl|Cmd|Shift|Option|⌘|⌥)\+[^)]*\)/g, "") : text;
}
