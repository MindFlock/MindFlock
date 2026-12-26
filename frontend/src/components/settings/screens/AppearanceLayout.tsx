/** Appearance › Layout › Optional items (SPEC §12.0 rule 4, §12.2 S27 · S28
 * · T2 · T12 · T13 · T16; OD-80; T-162): the display items the owner removed,
 * back only as switches that start OFF, so "nothing missing" does not undo
 * the calm.
 *
 *   Show the state word on rows   ui.row_items "state-word"  (SidebarRow)
 *   Show running time             ui.row_items "running-time" (SidebarRow)
 *   Version in the bar            ui.bars upper.version
 *   Memory and CPU when calm      ui.bars bottom.memcpu
 *   Scheduled button in the bar   ui.bars upper.scheduled
 *   Ideas button in the bar       ui.bars upper.ideas
 *
 * The four bar items are optional bar items with `defaultShown: false`
 * (bars/items/optional/OptionalBarItems.tsx): this card and the bar's own
 * right-click "Show in the bar" write the same tick. */

import { useBarsPref, isItemShown, setBarItemShown } from "../../../state/bars";
import { barItem } from "../../bars/registry";
import { useRowItem, type RowItemId } from "../../../lib/experiments";
import { setRowItem } from "../../../lib/experimentsSync";
import { IDEAS_ITEM_ID, MEMCPU_ITEM_ID, SCHEDULED_ITEM_ID, VERSION_ITEM_ID } from "../../bars/items/optional/OptionalBarItems";
import { Card } from "../../ui/Card";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";
import { savedAt } from "../rows";

/** One optional item: what it is (≤ 6 words) and one line of help (≤ 80
 * characters). `row` items are the sidebar's, `bar` items the bars'. */
export type OptionalItem =
  | { kind: "row"; id: RowItemId; label: string; help: string }
  | { kind: "bar"; id: string; label: string; help: string };

export const OPTIONAL_ITEMS: readonly OptionalItem[] = [
  { kind: "row", id: "state-word", label: "Show the state word on rows", help: "“Asks you” or “Failed” in words, beside the icon" },
  { kind: "row", id: "running-time", label: "Show running time", help: "How long each session has been going, on its row" },
  { kind: "bar", id: VERSION_ITEM_ID, label: "Version in the bar", help: "The version beside the logo. Help always shows it" },
  { kind: "bar", id: MEMCPU_ITEM_ID, label: "Memory and CPU when calm", help: "Their numbers in the bottom bar, not only when this computer runs short" },
  { kind: "bar", id: SCHEDULED_ITEM_ID, label: "Scheduled button in the bar", help: "One click to Incoming › Scheduled, with how many runs failed" },
  { kind: "bar", id: IDEAS_ITEM_ID, label: "Ideas button in the bar", help: "One click to your ideas, from the upper bar" },
];

/** One item's row; `id` is its deep-link id, written out where the rows
 * are placed (search and help land on it). */
function OptionalRow({ id, item }: { id: string; item: string }) {
  const it = OPTIONAL_ITEMS.find((x) => x.id === item)!;
  return it.kind === "row" ? <RowItemRow id={id} it={it} /> : <BarItemRow id={id} it={it} />;
}

function RowItemRow({ id, it }: { id: string; it: Extract<OptionalItem, { kind: "row" }> }) {
  const on = useRowItem(it.id);
  return (
    <Row id={id} label={it.label} help={it.help}>
      <Switch checked={on} onChange={(v) => void setRowItem(it.id, v).then((ok) => ok && savedAt(id))} />
    </Row>
  );
}

function BarItemRow({ id, it }: { id: string; it: Extract<OptionalItem, { kind: "bar" }> }) {
  const pref = useBarsPref();
  const spec = barItem(it.id);
  const shown = spec ? isItemShown(spec, pref) : false;
  return (
    <Row id={id} label={it.label} help={it.help}>
      <Switch
        checked={shown}
        onChange={(v) => {
          void setBarItemShown(it.id, v).then(() => savedAt(id));
        }}
      />
    </Row>
  );
}

/** The card, under Layout's Customize rows. */
export function OptionalItemsCard() {
  return (
    <Card title="Optional items" sub="Off until you turn them on" setting="ui.row_items">
      <OptionalRow id="appearance-layout-state-word" item="state-word" />
      <OptionalRow id="appearance-layout-running-time" item="running-time" />
      <OptionalRow id="appearance-layout-upper-version" item={VERSION_ITEM_ID} />
      <OptionalRow id="appearance-layout-bottom-memcpu" item={MEMCPU_ITEM_ID} />
      <OptionalRow id="appearance-layout-upper-scheduled" item={SCHEDULED_ITEM_ID} />
      <OptionalRow id="appearance-layout-upper-ideas" item={IDEAS_ITEM_ID} />
    </Card>
  );
}
