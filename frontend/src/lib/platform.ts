/** The platform the app runs on, and keys written its way (SPEC §5.1.1,
 * OD-62).
 *
 * The window frame: the desktop shell says its platform
 * (`window.mfshell.platform`: win32 | linux | darwin, electron/preload.js).
 * On Windows and Linux the app draws – □ ✕ at the upper bar's right end
 * (components/WindowControls.tsx); on macOS the system draws the traffic
 * lights and the bar keeps their 76 px free (lib/shell.ts
 * `hasNativeWindowControls`); a browser has no `mfshell` and draws no window
 * buttons at all.
 *
 * Keys: on macOS every Ctrl is ⌘, every Alt ⌥ and every Shift ⇧, and the top
 * box's Ctrl+Space (the Mac's input-language switch) is ⌘K. ui/Tooltip,
 * ui/Kbd and ui/Menu write every hint through `shownKey`, so a caller writes
 * "Ctrl+B" once and a Mac reads "⌘B". A browser tab on a Mac writes them the
 * Mac way too (its keys are the Mac's), read from the user agent there. */

export type ShellPlatform = "win32" | "linux" | "darwin";

type Bridge = { platform?: string };
type WinCtlBridge = { minimize?: () => void; toggleMaximize?: () => void; close?: () => void };

function bridge(): Bridge | undefined {
  if (typeof window === "undefined") return undefined;
  return (window as unknown as { mfshell?: Bridge }).mfshell;
}

/** The desktop shell's platform, or null in a browser (and for a platform
 * this app has no frame for). */
export function shellPlatform(): ShellPlatform | null {
  const p = bridge()?.platform;
  return p === "win32" || p === "linux" || p === "darwin" ? p : null;
}

/** True when the app draws the window's – □ ✕ itself: the desktop shell on
 * Windows or Linux, with the window bridge to press them through. */
export function drawsWindowButtons(): boolean {
  const p = shellPlatform();
  if (p !== "win32" && p !== "linux") return false;
  const w = (window as unknown as { winctl?: WinCtlBridge }).winctl;
  return typeof w?.close === "function";
}

/** True on macOS: the desktop shell's own word, else the browser's. */
export function onMac(): boolean {
  if (typeof window === "undefined") return false;
  const shell = bridge();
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
  // A key may end the sentence or sit in brackets: "(Ctrl+/)" is a key too.
  return text.replace(/\b(?:Ctrl|Alt|Shift)(?:\+(?:Ctrl|Alt|Shift))*\+[A-Za-z0-9,/?]+(?:\b|(?=[\s)\].;:!]|$))/g, (k) => platformKey(k, true));
}

/** A key chip's or tooltip's hint as this platform shows it: a single key
 * ("Ctrl+B") or a sequence ("Ctrl+K G", "Ctrl+P / Ctrl+Space"), each key
 * written the platform's way. What ui/Tooltip, ui/Kbd and ui/Menu call. */
export function shownKey(hint: string, mac: boolean = onMac()): string {
  const h = String(hint || "").trim();
  if (!mac || !h) return hint;
  if (/^ctrl[+ ]space$/i.test(h)) return "⌘K";
  const out: string[] = [];
  // Modifier words written apart ("Ctrl P") join the key after them.
  let mods = "";
  for (const t of h.split(/\s+/)) {
    const m = MAC_MOD[t.toLowerCase()];
    if (m) {
      mods += m;
      continue;
    }
    out.push(mods + (t.length > 1 && t.includes("+") ? platformKey(t, true) : t));
    mods = "";
  }
  if (mods) out.push(mods);
  return out.join(" ");
}

/** The top box's own key, as its kbd chip shows it. */
export function topBoxKey(mac: boolean): string {
  return mac ? "⌘K" : "Ctrl Space";
}
