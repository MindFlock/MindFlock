/**
 * Where the top box puts new work its words put nowhere in particular: this
 * computer ("", the default) or another of yours, set by the box's place
 * picker (PlacePicker.tsx). The preview (POST /api/dispatch/preview) and
 * Enter (POST /api/dispatch) send it as `computer`; it goes back to this
 * computer when the text is sent or the box is emptied. Words that say a
 * computer ("on ml-rig") still win, line by line (docs/web-ui.md "On another
 * computer").
 */
import { create } from "zustand";
import type { Piece } from "./thoughts";

/** The picker's "This computer", picked by the person. */
export const HERE_CHOICE = "here";

type PlaceChoice = {
  /** What the person picked: a computer's key, HERE_CHOICE, or "" (not
   * picked: the words decide). */
  computer: string;
  set: (computer: string) => void;
  reset: () => void;
};

export const usePlaceChoice = create<PlaceChoice>((set) => ({
  computer: "",
  set: (computer) => set({ computer }),
  reset: () => set({ computer: "" }),
}));

/** The picker's choice as a request field: `{computer}` or nothing. */
export function choiceField(): { computer?: string } {
  const c = usePlaceChoice.getState().computer;
  return c ? { computer: c } : {};
}

/** The computer part of a place's name for a person: "trainer" for
 * "ml-rig::trainer". */
export function bareTitle(title: string): string {
  const t = String(title || "");
  const at = t.indexOf("::");
  return at >= 0 ? t.slice(at + 2) : t;
}

/** Where a server place runs, as words after its name: "ML-Rig-2023",
 * "this computer" (only when there are others: the server marks it
 * `here`), or "" when nothing needs saying. */
export function computerOf(raw: { title?: unknown; device?: unknown; device_label?: unknown; here?: unknown } | null | undefined): string {
  if (!raw) return "";
  const label = typeof raw.device_label === "string" ? raw.device_label : "";
  const device = typeof raw.device === "string" ? raw.device : "";
  const title = typeof raw.title === "string" ? raw.title : "";
  if (label || device) return label || device;
  if (title.includes("::")) return title.slice(0, title.indexOf("::"));
  return raw.here === true ? "this computer" : "";
}

/** What the place picker says, or null when it has nothing to decide.
 *
 * Hidden while the server's lines are not in, and when no line starts new
 * work (every one goes to a session that already exists). Picked: the pick.
 * Not picked: where the new lines go: the computer the words said ("mac-mini",
 * `why` "from your words"), else this computer; lines that disagree read
 * "Where each line says". `key` is the computer shown (HERE_CHOICE for this
 * one, "" for "each line"). Offline the lines never came (`failed`): it
 * shows, as This computer or the pick. */
export function pickerView(
  pieces: readonly Piece[] | null,
  failed: boolean,
  choice: string,
  others: readonly { device: string; host?: string }[]
): { key: string; label: string; why: string } | null {
  const nameOf = (key: string) => {
    if (key === HERE_CHOICE) return "This computer";
    const d = others.find((o) => o.device === key);
    return d ? d.host || d.device : key;
  };
  if (!pieces) return failed ? { key: choice || HERE_CHOICE, label: nameOf(choice || HERE_CHOICE), why: "" } : null;
  const fresh = pieces.filter((p) => p.to?.kind === "new" || (!p.to && p.choices.some((c) => c.kind === "new")));
  if (!fresh.length) return null;
  if (choice) return { key: choice, label: nameOf(choice), why: "" };
  const said = new Map<string, { label: string; words: boolean }>();
  for (const p of fresh) {
    const w = p.where && !p.where.here ? p.where : null;
    if (w) said.set(w.key, { label: w.label, words: true });
    else if (p.to) said.set(HERE_CHOICE, { label: "This computer", words: false });
  }
  if (!said.size) return { key: HERE_CHOICE, label: "This computer", why: "" };
  if (said.size > 1) return { key: "", label: "Where each line says", why: "" };
  const [[key, one]] = [...said];
  return { key, label: one.label, why: one.words ? "from your words" : "" };
}
