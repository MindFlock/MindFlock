/** A settings row's chips and its ⋯ (SPEC §9.1 "Row grammar", T-063).
 *
 * The chips, in this order:
 *   This computer · This browser · All computers
 *               where the value lives — on a section's page only when it
 *               differs from the section's norm (a synced row on a synced
 *               section carries none); on every row of a list that mixes
 *               sections (search results, Changed from default)
 *   Project: X  the value is this project's own (a project's page)
 *   changed     not at its default (not on Changed from default: every row
 *               there is), and never beside a Project chip
 *   Set by environment
 *               an environment variable sets it: shown, locked
 *
 * ⋯ on every row with a registry key holds "Copy key": the key
 * (`group.field`, what `mindflock settings` takes), never a value; a
 * secret's key too, its value never.
 *
 * {@link rowExtras} is what Settings hands every ui/Row (RowExtrasContext):
 * a row whose id, or `setting`, is a registry key gets both without its
 * screen doing anything. */

import type { ReactNode } from "react";
import { copyText } from "../../../lib/clipboard";
import { scopeChip, type SettingDef, type SettingsSchema } from "../../../lib/settingsSchema";
import { toast } from "../../../lib/toast";
import { OverflowMenu } from "../../OverflowMenu";
import type { RowExtras } from "../../ui/Row";
import "./kit.css";

export const CHANGED_CHIP = "changed";
/** On a row an environment variable rules, shown locked with the reason as
 * its line ("Set by environment" read twice, judge 2). */
export const ENV_CHIP = "Locked";
export const PROJECT_CHIP = "Project: ";

export interface ChipOpts {
  /** A list that mixes sections: the scope chip on every row, no "changed". */
  list?: boolean;
  /** The project whose own value the row shows ("acme-api"). */
  project?: string;
}

/** A row's chips, in SPEC order. Pure. */
export function rowChips(schema: SettingsSchema, def: SettingDef, opts: ChipOpts = {}): string[] {
  const out: string[] = [];
  const scope = scopeChip(schema, def, !!opts.list);
  if (scope) out.push(scope);
  if (opts.project) out.push(PROJECT_CHIP + opts.project);
  else if (!opts.list && def.changed === true && !def.set_by_env) out.push(CHANGED_CHIP);
  if (def.set_by_env) out.push(ENV_CHIP);
  return out;
}

/** "Copied group.field": the toast after Copy key. */
export function copiedWords(key: string): string {
  return "Copied " + key;
}

/** Copy a setting's key, and say so. Only ever the key. */
export async function copyKey(key: string): Promise<void> {
  const ok = await copyText(key);
  toast(ok ? copiedWords(key) : "Couldn't copy the key");
}

/** A row's ⋯: Copy key. */
export function KeyMenu({ id }: { id: string }) {
  return (
    <span className="set-row-more" data-key-menu={id}>
      <OverflowMenu label="More for this setting" items={[{ key: "copy-key", label: "Copy key", onSelect: () => void copyKey(id) }]} />
    </span>
  );
}

/** Settings' chips and ⋯ for every ui/Row whose key the registry knows. A
 * row's own chips stay first; a chip it already has is not drawn twice, and
 * a row with a Project chip gets no "changed". */
export function rowExtras(schema: SettingsSchema): RowExtras {
  const byId = new Map(schema.settings.map((d) => [d.id, d]));
  return (key: string, own?: (string | ReactNode)[]) => {
    const def = byId.get(key);
    if (!def) return null;
    const mine = (own || []).filter((c): c is string => typeof c === "string");
    const project = mine.find((c) => c.startsWith(PROJECT_CHIP));
    const chips = rowChips(schema, def, { project: project ? project.slice(PROJECT_CHIP.length) : undefined }).filter(
      (c) => !mine.includes(c),
    );
    return { chips, menu: <KeyMenu id={key} /> };
  };
}
