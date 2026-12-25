/** Keys the platform's way (SPEC §5.1.1 "Keys follow the platform", OD-62):
 * on macOS every Ctrl is ⌘, every Alt ⌥ and every Shift ⇧, and the top box's
 * Ctrl+Space (the Mac's input-language switch) is ⌘K. The top box writes all
 * of its hints through `platformKey`.
 *
 * Until T-142's lib/platform.ts lands, the platform is read here: the desktop
 * shell says it (`window.mfshell.platform`), a browser tab is read from its
 * user agent. Pure apart from `onMac()`. */

/** True on macOS: the desktop shell's own word, else the browser's. */
export function onMac(): boolean {
  if (typeof window === "undefined") return false;
  const shell = (window as unknown as { mfshell?: { platform?: string } }).mfshell;
  if (shell?.platform) return shell.platform === "darwin";
  const nav = typeof navigator !== "undefined" ? navigator : null;
  if (!nav) return false;
  const uaData = (nav as unknown as { userAgentData?: { platform?: string } }).userAgentData;
  const p = uaData?.platform || nav.platform || "";
  // An iPad asking for the desktop site reports "MacIntel" with touch.
  return /mac/i.test(p) && !(nav.maxTouchPoints > 1);
}

const MAC_MOD: Record<string, string> = { ctrl: "⌘", cmd: "⌘", alt: "⌥", option: "⌥", shift: "⇧" };

/** A key hint ("Ctrl+Space", "Alt+P", "Shift+Enter", "Ctrl P") as this
 * platform writes it. On macOS "Ctrl+Space" (the top box's key) is "⌘K",
 * modifiers become ⌘ ⌥ ⇧ and join their key without a "+" ("⌘P", "⇧Enter");
 * elsewhere the hint comes back as given. */
export function platformKey(hint: string, mac: boolean): string {
  const h = String(hint || "").trim();
  if (!mac || !h) return h;
  if (/^ctrl[+ ]space$/i.test(h)) return "⌘K";
  const parts = h.split(/[+ ](?=.)/);
  if (parts.length < 2) return h;
  let out = "";
  for (const p of parts) {
    const m = MAC_MOD[p.toLowerCase()];
    out += m ?? p;
  }
  return out;
}

/** Every key hint inside a sentence ("Enter sends all · Shift+Enter new
 * line"), each written the platform's way. */
export function platformKeys(text: string, mac: boolean): string {
  if (!mac) return text;
  return text.replace(/\b(?:Ctrl|Alt|Shift)(?:\+(?:Ctrl|Alt|Shift))*\+[A-Za-z0-9,/?]+(?:\b|(?=\s|$))/g, (k) => platformKey(k, true));
}

/** The top box's own key, as its kbd chip shows it. */
export function topBoxKey(mac: boolean): string {
  return mac ? "⌘K" : "Ctrl Space";
}
