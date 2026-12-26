/** Changed from default (SPEC §9.1, T-063): every setting not at its
 * default, by section, each with what it is now and what its default is.
 *
 *   Changed from default · 3
 *   ┌ Notifications                                   [Reset all]
 *   │ Quiet hours   This computer       Now: On · Default: Off   Open  Reset  ⋯
 *
 * Open lands on the row itself (its fold opened, tinted, focused). Reset
 * puts back exactly the default (lib/settingsWrite, through the entry's own
 * store) and offers Undo, which puts back the value it had; Reset all does
 * a section at once, one Undo for all of it. A secret is listed ("Set") but
 * never reset from here, and its value is never shown or copied; a value an
 * environment variable sets is listed, locked, with its chip. The count in
 * the title is the nav's count is the rows on the page: one list
 * (`changedSettings` over the one schema query, this browser's own values
 * included). */

import type { SettingDef, SettingsSchema } from "../../../lib/settingsSchema";
import { changedSettings } from "../../../lib/settingsSchema";
import { openSettingRow } from "../../../lib/settingsSearch";
import { canReset, writeSetting } from "../../../lib/settingsWrite";
import { toast } from "../../../lib/toast";
import { queryClient } from "../../../state/queries";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Row } from "../../ui/Row";
import type { SettingsScreen } from "../SettingsDialog";
import { SCHEMA_KEY } from "../SettingsNav";
import { optionLabel, valueWords } from "../SectionRows";
import { KeyMenu, rowChips } from "../kit/ScopeChip";
import { useSettings } from "../useSettings";

/** The page's title: "Changed from default · 3". */
export function changedTitle(n: number | null): string {
  return n === null ? "Changed from default" : "Changed from default · " + n;
}

/** A value in a few words: a choice by its words (a blank one is the app
 * choosing: "Automatic"), an empty list or map "None", a secret only as
 * set. */
export function said(def: SettingDef, value: unknown): string {
  if (def.secret) return valueWords(def, value);
  if (def.control === "select" && typeof value === "string") return value ? optionLabel(value) : "Automatic";
  if (Array.isArray(value) && !value.length) return "None";
  if (value && typeof value === "object" && !Object.keys(value as object).length) return "None";
  return valueWords(def, value);
}

/** "Now: 60 % · Default: 80 %": a row's second line. A secret says only
 * that it is set. */
export function nowLine(def: SettingDef): string {
  if (def.secret) return "Set · Default: not set";
  return "Now: " + said(def, def.value) + " · Default: " + said(def, def.default);
}

export interface ChangedGroup {
  section: string;
  label: string;
  rows: SettingDef[];
}

/** The changed settings by section, in the nav's order. Pure: the counts
 * of its groups add up to `changedSettings(schema).length`. */
export function changedGroups(schema: SettingsSchema): ChangedGroup[] {
  const list = changedSettings(schema);
  const out: ChangedGroup[] = [];
  for (const s of schema.sections) {
    const rows = list.filter((d) => d.section === s.id);
    if (rows.length) out.push({ section: s.id, label: s.label, rows });
  }
  const placed = new Set(out.map((g) => g.section));
  const rest = list.filter((d) => !placed.has(d.section));
  if (rest.length) out.push({ section: "", label: "Elsewhere", rows: rest });
  return out;
}

/** Write each of `defs` (null = its default), then read the page again. */
async function writeAll(defs: Array<[SettingDef, unknown]>, reload: () => Promise<void> | void): Promise<number> {
  let failed = 0;
  for (const [d, v] of defs) {
    try {
      await writeSetting(d, v);
    } catch {
      failed++;
    }
  }
  await queryClient.invalidateQueries({ queryKey: SCHEMA_KEY });
  await reload();
  return failed;
}

/** Reset `defs` to their defaults, with one Undo that puts each back. */
export async function resetWithUndo(defs: SettingDef[], what: string, reload: () => Promise<void> | void): Promise<void> {
  const todo = defs.filter(canReset);
  if (!todo.length) return;
  const before: Array<[SettingDef, unknown]> = todo.map((d) => [d, d.value]);
  const failed = await writeAll(
    todo.map((d) => [d, null]),
    reload,
  );
  if (failed) {
    toast(failed === todo.length ? "Couldn't reset " + what : "Couldn't reset " + failed + " of them", { error: true });
    return;
  }
  toast(what + (todo.length === 1 ? " is back to its default" : " are back to their defaults"), {
    action: {
      label: "Undo",
      onClick: () => {
        void writeAll(before, reload).then((n) => {
          if (n) toast("Couldn't put " + what + " back", { error: true });
        });
      },
    },
  });
}

function ChangedRow({ schema, def, open, reload }: { schema: SettingsSchema; def: SettingDef; open?: () => void; reload(): Promise<void> | void }) {
  const chips = rowChips(schema, def, { list: true });
  return (
    <Row id={"changed-" + def.id} label={def.label} help={nowLine(def)} chips={chips.length ? chips : undefined}>
      {open ? (
        <Button size="sm" variant="quiet" data-changed-open={def.id} onClick={open}>
          Open
        </Button>
      ) : null}
      {canReset(def) ? (
        <Button size="sm" variant="quiet" data-changed-reset={def.id} onClick={() => void resetWithUndo([def], def.label, reload)}>
          Reset
        </Button>
      ) : null}
      <KeyMenu id={def.id} />
    </Row>
  );
}

export function ChangedScreen({
  schema,
  sections,
}: {
  schema: SettingsSchema;
  /** The live sections: a row in one of them has Open. */
  sections: readonly { id: string }[];
}) {
  const s = useSettings();
  const reload = () => s.reload();
  const groups = changedGroups(schema);
  if (!groups.length)
    return (
      <Card title="Settings">
        <Row label="Everything is at its default." />
      </Card>
    );
  return (
    <>
      {groups.map((g) => {
        const live = sections.some((x) => x.id === g.section);
        const resettable = g.rows.filter(canReset);
        return (
          <Card
            key={g.section || "elsewhere"}
            id={"changed-section-" + (g.section || "elsewhere")}
            title={g.label}
            sub={g.rows.length === 1 ? "1 setting" : g.rows.length + " settings"}
            action={
              resettable.length > 1 ? (
                <Button size="sm" variant="quiet" data-changed-reset-all={g.section} onClick={() => void resetWithUndo(resettable, resettable.length + " settings in " + g.label, reload)}>
                  Reset all
                </Button>
              ) : undefined
            }
          >
            {g.rows.map((d) => (
              <ChangedRow
                key={d.id}
                schema={schema}
                def={d}
                reload={reload}
                open={live ? () => openSettingRow(g.section as SettingsScreen, d.id) : undefined}
              />
            ))}
          </Card>
        );
      })}
    </>
  );
}
