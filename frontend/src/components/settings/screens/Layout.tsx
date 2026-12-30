/** Appearance › Layout (SPEC §9.3, §5.1; T-070): where the layout is set,
 * in one place. Three cards, then T-162's Optional items
 * (AppearanceLayout.tsx), all drawn by Appearance.tsx:
 *
 *   Sidebar    the Customize window's Sidebar page, here: which bars sit
 *              around the session list and in what order, the finder, and
 *              Needs you first (customize/SidebarBarsPicker; prefs
 *              hidden_bars · bar_order, unchanged)
 *   Tile head  its Pane header page with the live preview (customize/
 *              PaneHeaderPicker; prefs pane_header, unchanged)
 *   Bars       the optional items of the bars, the same list and the same
 *              tick as each bar's right-click "Show in the bar" (`ui.bars`,
 *              state/bars.ts). The items T-162's Optional items card holds
 *              (off until turned on) are left to that card, so no setting has
 *              two switches on one page.
 *
 * Each of the first two keeps its "Reset to default" with Undo (customize/
 * CustomizeDialog resetLayout). Every "Customize…" in the app (the sidebar
 * footer, the palette, a bar's right-click, a registry row) lands here, on
 * its card (customize/openLayout). */

import { useMemo, useSyncExternalStore } from "react";
import { useUi } from "../../../state/store";
import { toast } from "../../../lib/toast";
import { isItemShown, setBarItemShown, useBarsPref } from "../../../state/bars";
import { BAR_LABEL, BAR_NAMES, barItems, subscribeBarItems, type BarItemSpec, type BarName } from "../../bars/registry";
import { BRANCH_ITEM_ID, PORTS_ITEM_ID, ROUTE_ITEM_ID } from "../../bars/items/session/SessionItems";
import { FLEET_ITEM_ID } from "../../bars/items/fleet/FleetItem";
import { COMPUTER_ITEM_ID } from "../../bars/items/computer/ComputerItem";
import { USAGE_ITEM_ID } from "../../bars/items/usage/UsageItem";
import { resetLayout } from "../../customize/CustomizeDialog";
import { SidebarBarsPicker } from "../../customize/SidebarBarsPicker";
import { PaneHeaderPicker } from "../../customize/PaneHeaderPicker";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Row } from "../../ui/Row";
import { Switch } from "../../ui/Switch";
import { savedAt } from "../rows";
import { OPTIONAL_ITEMS } from "./AppearanceLayout";

/** One line on what each bar item is (≤ 80 characters); an item not named
 * here says which bar it is in. */
const BAR_ITEM_HELP: Readonly<Record<string, string>> = {
  "upper.mic": "The mic inside the top box: speak instead of typing",
  "upper.help": "The ? button and its Help menu",
  [BRANCH_ITEM_ID]: "The focused session's branch and pull request",
  [ROUTE_ITEM_ID]: "The focused session's route and how far along it is",
  [PORTS_ITEM_ID]: "The ports the focused session listens on",
  [FLEET_ITEM_ID]: "How many sessions are working, and how many wait",
  [COMPUTER_ITEM_ID]: "The computer you work on, and what is wrong there",
  [USAGE_ITEM_ID]: "Each agent's 5-hour usage",
};

/** The help line of an item's row in the Bars card. */
export function barItemHelp(it: Pick<BarItemSpec, "id" | "bar">): string {
  const where = "In " + BAR_LABEL[it.bar];
  const what = BAR_ITEM_HELP[it.id];
  return what ? what + " · " + where.toLowerCase() : where;
}

/** The ids the Optional items card already switches. */
const OPTIONAL_CARD_IDS: ReadonlySet<string> = new Set(OPTIONAL_ITEMS.filter((x) => x.kind === "bar").map((x) => x.id));

/** The Bars card's rows, bar by bar in the order they sit on screen: every
 * optional item of every bar (the right-click's list), less the ones the
 * Optional items card holds. Pure, for the test. */
export function barsCardItems(byBar: (bar: BarName) => readonly BarItemSpec[] = barItems): BarItemSpec[] {
  return BAR_NAMES.flatMap((bar) => byBar(bar).filter((it) => it.optional && !OPTIONAL_CARD_IDS.has(it.id)));
}

/** A bar item's row id: `appearance-layout-bar-bottom-ports`. */
export function barRowId(id: string): string {
  return "appearance-layout-bar-" + id.replace(/[^a-z0-9]+/gi, "-");
}

function ResetButton({ page }: { page: "sidebar" | "pane" }) {
  const paneCustomized = useUi((s) => s.paneHeader !== null);
  const barsCustomized = useUi((s) => s.barsExplicit || s.barOrder.length > 0 || !s.showFilter);
  const can = page === "pane" ? paneCustomized : barsCustomized;
  return (
    <Button
      size="sm"
      variant="quiet"
      id={"layout-reset-" + page}
      disabled={!can}
      title={can ? "Back to what a fresh install shows" : "Already the default"}
      onClick={() => {
        const undo = resetLayout(page);
        toast(page === "pane" ? "Tile head reset to default" : "Sidebar reset to default", {
          action: { label: "Undo", ariaLabel: "Undo the reset", onClick: undo },
        });
      }}
    >
      Reset to default
    </Button>
  );
}

function BarItemRow({ it }: { it: BarItemSpec }) {
  const pref = useBarsPref();
  const id = barRowId(it.id);
  return (
    <Row id={id} label={it.label} help={barItemHelp(it)}>
      <Switch checked={isItemShown(it, pref)} onChange={(v) => void setBarItemShown(it.id, v).then(() => savedAt(id))} />
    </Row>
  );
}

/** The rows' ids in one string: a stable snapshot of a list rebuilt on read. */
const barsKey = () =>
  barsCardItems()
    .map((i) => i.id)
    .join("|");

/** The registry's items, live: an item registered later shows up. */
function useAllBarItems(): BarItemSpec[] {
  const key = useSyncExternalStore(subscribeBarItems, barsKey, barsKey);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  return useMemo(() => barsCardItems(), [key]);
}

/** Bars (SPEC §5.1 "All three bars"): a switch per optional item. The bars
 * themselves cannot be hidden, and the top box can narrow but not hide. */
export function BarsCard() {
  const items = useAllBarItems();
  const open = items.slice(0, 6);
  const rest = items.slice(6);
  return (
    <Card
      id="appearance-layout-bars"
      setting="ui.bars"
      title="Bars"
      sub="What the bars show. Right-click a bar for the same list"
      more={
        rest.length
          ? {
              summary: rest.map((it) => it.label).join(", "),
              count: rest.length,
              children: rest.map((it) => <BarItemRow key={it.id} it={it} />),
            }
          : undefined
      }
    >
      {open.length ? (
        open.map((it) => <BarItemRow key={it.id} it={it} />)
      ) : (
        <Row label="Nothing to choose" help="Every item in the bars is always shown" />
      )}
    </Card>
  );
}

/** Sidebar, Tile head and Bars, in that order. */
export function LayoutCards() {
  return (
    <>
      <Card
        id="appearance-layout-sidebar"
        setting="prefs.hidden_bars"
        title="Sidebar"
        sub="Which bars sit around your session list, and in what order"
        action={<ResetButton page="sidebar" />}
      >
        <div className="lay-editor" data-setting="prefs.bar_order">
          <SidebarBarsPicker />
        </div>
      </Card>
      <Card
        id="appearance-layout-tile"
        setting="prefs.pane_header"
        title="Tile head"
        sub="The tabs and buttons along the top of a session tile. The rest stay in its More menu"
        action={<ResetButton page="pane" />}
      >
        <div className="lay-editor">
          <PaneHeaderPicker />
        </div>
      </Card>
      <BarsCard />
    </>
  );
}
