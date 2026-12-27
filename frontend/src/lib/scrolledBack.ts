/**
 * A terminal scrolled back (backend core.scroll_back): the wheel put the
 * pane in tmux's scroll-back, where typing went nowhere and nothing said
 * why (judge 3, newcomer finding 7). The server tells the pane with
 * `{"type": "scroll", "back": true|false}`; the pane shows one line,
 * "Scrolled back · Back to live", until it is live again. Back to live sends
 * `{"type": "live"}` and gives the keyboard back to the terminal. Typing
 * needs no button: the server leaves the scroll-back before the keys land.
 */

export const SCROLLED_BACK = "Scrolled back";
export const BACK_TO_LIVE = "Back to live";

/** The scroll frame's answer, or null for any other frame. */
export function scrollFrame(frame: unknown): boolean | null {
  if (!frame || typeof frame !== "object") return null;
  const j = frame as { type?: unknown; back?: unknown };
  return j.type === "scroll" ? j.back === true : null;
}

/** The frame Back to live sends. */
export const LIVE_FRAME = JSON.stringify({ type: "live" });

/** Show (back) or remove (!back) the chip over a terminal's host. */
export function setScrolledBack(host: HTMLElement, back: boolean, toLive: () => void): void {
  let el = host.querySelector<HTMLElement>(":scope > .scrolled-back");
  if (!back) {
    el?.remove();
    return;
  }
  if (el) return;
  el = document.createElement("div");
  el.className = "scrolled-back";
  el.setAttribute("role", "status");
  const words = document.createElement("span");
  words.textContent = SCROLLED_BACK + " · ";
  const live = document.createElement("button");
  live.type = "button";
  live.className = "btn btn-ghost btn-sm scrolled-back-live";
  live.textContent = BACK_TO_LIVE;
  // The terminal keeps the keyboard: a press never moves focus to the chip.
  live.addEventListener("mousedown", (e) => e.preventDefault());
  live.addEventListener("click", (e) => {
    e.preventDefault();
    e.stopPropagation();
    toLive();
  });
  el.append(words, live);
  if (getComputedStyle(host).position === "static") host.style.position = "relative";
  host.appendChild(el);
}
