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

type PlaceChoice = {
  /** The other computer's key, or "" for this one. */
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
