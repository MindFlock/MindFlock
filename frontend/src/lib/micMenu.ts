/** The mic's options (right-click or Shift+click on the mic) as ui/Menu
 * rows (SPEC §4.7). TopBarMic draws them; kept here so they are read and
 * tested without the mic's engines. */

import type { MenuEntry } from "../components/ui/Menu";
import { REPLIES_CHOICES, type VoicePrefs } from "./voiceDesktop";
import { wakeSwitchLabel } from "./wakeWord";
import type { VoiceWords } from "./voiceWords";

/** "Read replies aloud" in the options' few words (the full wording is the
 * choice's sub-line here and Settings → Voice's label). */
export const REPLIES_SHORT: Record<VoicePrefs["replies"], string> = { off: "Off", mine: "Mine", all: "Everything" };

/** The mic's options as ui/Menu rows: Read replies aloud (Off / Mine /
 * Everything) and Push to talk (Click / Hold) as checked groups, the wake
 * switch, then Talk to MindFlock, Voice commands… and, while a line plays,
 * Stop talking. The choices stay open when picked (you may flip them more
 * than once); the rest close the menu. */
export function micMenuEntries(o: {
  prefs: VoicePrefs;
  hold: boolean;
  words: VoiceWords;
  wakeLine: string;
  talkKey: string;
  assistantOn: boolean;
  assistKey: string;
  speaking: boolean;
  setPrefs(patch: Partial<VoicePrefs>): void;
  setWake(on: boolean): void;
  toggleAssistant(): void;
  openCommands(): void;
  hush(): void;
}): MenuEntry[] {
  const out: MenuEntry[] = [{ kind: "group", label: "Read replies aloud" }];
  for (const c of REPLIES_CHOICES)
    out.push({
      id: "replies-" + c.value,
      label: REPLIES_SHORT[c.value],
      sub: c.value === "off" ? undefined : c.label,
      checked: o.prefs.replies === c.value,
      keepOpen: true,
      onSelect: () => o.setPrefs({ replies: c.value }),
    });
  out.push({ kind: "group", label: "Push to talk" + (o.talkKey ? " · " + o.talkKey : "") });
  out.push({ id: "ptt-toggle", label: "Click to talk", checked: !o.hold, keepOpen: true, onSelect: () => o.setPrefs({ ptt: "toggle" }) });
  out.push({ id: "ptt-hold", label: "Hold to talk", checked: o.hold, keepOpen: true, onSelect: () => o.setPrefs({ ptt: "hold" }) });
  out.push({ kind: "group" });
  out.push({
    id: "wake",
    label: wakeSwitchLabel(o.words),
    sub: o.wakeLine || undefined,
    checked: !!o.prefs.wake,
    keepOpen: true,
    onSelect: () => o.setWake(!o.prefs.wake),
  });
  out.push({ kind: "group" });
  // The voice assistant: MindFlock itself, not a session.
  out.push({
    id: "assistant",
    label: o.assistantOn ? "Stop talking to MindFlock" : "Talk to MindFlock",
    checked: o.assistantOn,
    shortcut: o.assistKey || undefined,
    onSelect: o.toggleAssistant,
  });
  out.push({ id: "commands", label: "Voice commands…", icon: "help", onSelect: o.openCommands });
  if (o.speaking) out.push({ id: "stop-talking", label: "Stop talking", icon: "stop", onSelect: o.hush });
  return out;
}
