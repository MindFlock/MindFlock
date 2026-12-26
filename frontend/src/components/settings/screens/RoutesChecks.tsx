/** Settings › Routes & checks (SPEC §9.3, T-071): how far work goes by
 * itself, and how it is checked. Making or changing a route is the Routes
 * page's (the card at the top opens it); here are the defaults.
 *
 *   Defaults  Default route for new sessions (the one New picks for you;
 *             a project's own page can pick another) · Ask me before it
 *             ships (where New's toggle starts) · Default route for batches
 *             · PR review route · Tell the agent when shipping halts
 *   Verify    the registry's Verify defaults (repos, environments, the wait
 *             after a deploy), the per-repo ones on each project's page.
 *
 * Every row's id is its registry id. */

import type { ReactNode } from "react";
import { openRoutesView } from "../../../lib/viewMode";
import type { SettingDef } from "../../../lib/settingsSchema";
import { useFlightPlans } from "../../../state/queries";
import { useUi } from "../../../state/store";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Picker } from "../../ui/Picker";
import { Row } from "../../ui/Row";
import { cardDefs, RegistryCard, type SurfaceDoor } from "../SectionRows";
import type { ScreenProps } from "../SettingsDialog";
import { useSettingsSchema } from "../SettingsNav";
import { useSettings } from "../useSettings";
import { ROUTE_ROWS } from "./Workspace";

const SECTION = "routes";

/** "" in `repository.default_route`: New starts on Just the agent. */
export const JUST_THE_AGENT = "Just the agent";

/** The route New picks for one new session (`repository.default_route`):
 * Just the agent, or a saved route (the four built-in shipping routes are
 * saved routes too). A stored route no longer saved stays visible and says
 * so, rather than silently reading as Just the agent. */
export function DefaultRouteRow({ id = "repository.default_route" }: { id?: string }) {
  const s = useSettings();
  const plans = useFlightPlans().data;
  const stored = String(s.get("repository", "default_route") ?? "").trim();
  const match = (plans || []).find((p) => p.id === stored || p.name === stored);
  const value = stored === "none" ? "" : match ? match.id : stored;
  const items = [{ id: "", label: JUST_THE_AGENT }, ...(plans || []).map((p) => ({ id: p.id, label: p.name || p.id }))];
  if (value && !match && plans) items.push({ id: value, label: value + " (no longer saved)" });
  return (
    <Row setting="repository.default_route" id={id} label="Default route for new sessions" help="The route New picks for you; a project's page can pick its own" default={JUST_THE_AGENT}>
      <span data-group="repository" data-field="default_route">
        <Picker
          value={value}
          items={items}
          placeholder={JUST_THE_AGENT}
          onChange={(v) => void s.saveField("repository", "default_route", v)}
        />
      </span>
    </Row>
  );
}

/** The rows of Defaults that keep a control of their own, by registry id. */
export const ROUTE_DEFAULT_ROWS: Readonly<Record<string, () => ReactNode>> = {
  ...ROUTE_ROWS,
  "repository.default_route": () => <DefaultRouteRow />,
};

/** The order Defaults draws its rows in (SPEC §9.3); any other row of the
 * card follows. */
const DEFAULTS_ORDER = [
  "repository.default_route",
  "repository.ship_ask_first",
  "flights.pr_review_plan",
  "repository.fasttrack_failure_notes",
  "repository.fasttrack_depth",
];

function ordered(defs: SettingDef[]): SettingDef[] {
  const at = (d: SettingDef) => {
    const i = DEFAULTS_ORDER.indexOf(d.id);
    return i < 0 ? DEFAULTS_ORDER.length : i;
  };
  return [...defs].sort((a, b) => at(a) - at(b));
}

export function RoutesChecks(_p: ScreenProps) {
  const q = useSettingsSchema(true);
  const schema = q.data;
  const openRoutes = () => {
    useUi.getState().closeDialog();
    openRoutesView();
  };
  const head = (
    <Card title="Routes" sub="Make or change a route on the Routes page">
      <Row id="door-routes" label="Make or change a route" help="Each route's steps, its checks and when it runs">
        <Button size="sm" data-door="routes" onClick={openRoutes}>
          Open Routes
        </Button>
      </Row>
    </Card>
  );
  if (!schema)
    return (
      <>
        {head}
        {q.isError ? (
          <p className="set-hint" role="alert">
            Couldn't read these settings.{" "}
            <button type="button" className="linklike" onClick={() => void q.refetch()}>
              Read them again
            </button>
          </p>
        ) : (
          <p className="set-hint" role="status">
            Reading settings…
          </p>
        )}
      </>
    );
  const incoming: SurfaceDoor = { label: "Edit in Incoming ›", open: () => useUi.getState().openDialogFor("intake") };
  const door = (d: SettingDef) => (d.editor_surface === "incoming" ? incoming : d.editor_surface === "routes" ? { label: "Open Routes", open: openRoutes } : undefined);
  const custom = (defs: SettingDef[]) =>
    Object.fromEntries(defs.filter((d) => ROUTE_DEFAULT_ROWS[d.id] && !d.set_by_env).map((d) => [d.id, ROUTE_DEFAULT_ROWS[d.id]]));
  const defaults = ordered(cardDefs(schema, SECTION, "Defaults"));
  const verify = cardDefs(schema, SECTION, "Verify");
  return (
    <>
      {head}
      <RegistryCard title="Defaults" defs={defaults} door={door} custom={custom(defaults)} />
      <RegistryCard title="Verify" sub="A project's own Verify settings are on its page" defs={verify} door={door} custom={custom(verify)} />
    </>
  );
}
