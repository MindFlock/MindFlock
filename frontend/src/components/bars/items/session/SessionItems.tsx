/** The focused session's items at the bottom bar's left (SPEC §5.5;
 * sessionItemModel): `⑂ feat/x · PR #318 ✓` (the branch menu), `⋯ Ship it
 * 2/5` (the Route tab), `⌁ :5173` (opens it in the browser; several ports, a
 * menu of them). Views with no session in sight draw none of them; a narrow
 * window folds them to the branch alone (FOLD.sessionFacts).
 *
 * The ports come from `GET /api/ports` (one scan of the fleet, reused 30 s),
 * polled only while the window is seen (state/bars useBarQuery); a row's own
 * `listening` stands in until it answers. */

import { api } from "../../../../api/client";
import type { Instance } from "../../../../api/types";
import { Icon } from "../../../../icons";
import { useInstances } from "../../../../state/queries";
import { useBarQuery } from "../../../../state/bars";
import { copyText } from "../../../../lib/clipboard";
import { toast } from "../../../../lib/toast";
import { ideSession } from "../../../../lib/sessionActions";
import { portHref, portTitle } from "../../../../lib/sessionPorts";
import { openFlightTab } from "../../../flights/FlightStrip";
import type { MenuEntry } from "../../../ui/Menu";
import { BarButton } from "../../BarItem";
import { FOLD, registerBarItem, sessionInSight, type BarItemProps } from "../../registry";
import {
  branchTitle,
  branchUrl,
  portsText,
  prFacts,
  routeItemText,
  sessionPorts,
  type FleetPorts,
} from "./sessionItemModel";

export const BRANCH_ITEM_ID = "bottom.branch";
export const ROUTE_ITEM_ID = "bottom.route";
export const PORTS_ITEM_ID = "bottom.ports";

/** How often the ports item asks (the server keeps a reading 30 s). */
export const PORTS_EVERY_MS = 30_000;

function useFocusedRow(session: string | null): Instance | undefined {
  const rows = useInstances().data;
  return session ? rows?.find((r) => r.title === session) : undefined;
}

const pageHost = () => (typeof location !== "undefined" ? location.hostname : "");

function openUrl(url: string) {
  if (url) window.open(url, "_blank", "noopener,noreferrer");
}

async function copy(text: string, what: string) {
  toast((await copyText(text)) ? what + " copied" : "Couldn't copy " + what.toLowerCase());
}

/** The branch menu (SPEC §5.5): Copy branch name · Open in your editor ·
 * Open on GitHub · Open the PR · View checks · Copy link. */
export function branchMenu(inst: Pick<Instance, "title" | "branch" | "pr_url" | "pr_merged" | "merge_state" | "peer_share">): MenuEntry[] {
  const pr = prFacts(inst);
  const onGitHub = branchUrl(inst.branch, inst.merge_state?.url || inst.pr_url);
  const noPr = "no PR yet";
  return [
    { id: "copy-branch", label: "Copy branch name", icon: "copy", onSelect: () => void copy(inst.branch, "Branch name") },
    {
      id: "editor",
      label: "Open in your editor",
      icon: "external",
      disabled: inst.peer_share ? "a shared folder" : undefined,
      onSelect: () => void ideSession(inst.title),
    },
    { id: "github", label: "Open on GitHub", icon: "external", disabled: onGitHub ? undefined : noPr, onSelect: () => openUrl(onGitHub) },
    { kind: "group" },
    { id: "pr", label: "Open the PR", icon: "pr", disabled: pr ? undefined : noPr, onSelect: () => pr && openUrl(pr.url) },
    { id: "checks", label: "View checks", icon: "ci", disabled: pr ? undefined : noPr, onSelect: () => pr && openUrl(pr.url + "/checks") },
    {
      id: "copy-link",
      label: "Copy link",
      icon: "copy",
      disabled: pr || onGitHub ? undefined : noPr,
      onSelect: () => void copy(pr ? pr.url : onGitHub, "Link"),
    },
  ];
}

export function BranchItem({ ctx, folded }: BarItemProps) {
  const inst = useFocusedRow(ctx.session);
  if (!inst || !inst.branch || inst.general) return null;
  const pr = folded ? null : prFacts(inst);
  return (
    <BarButton label={branchTitle(inst.branch, prFacts(inst))} icon="branch" mono menu={branchMenu(inst)} menuLabel="Branch">
      {inst.branch}
      {pr && (
        <>
          {" · PR #" + pr.number}
          {pr.checks && <Icon name={pr.checks.icon} size={12} label={pr.checks.word} />}
        </>
      )}
    </BarButton>
  );
}

export function RouteItem({ ctx }: BarItemProps) {
  const inst = useFocusedRow(ctx.session);
  const text = routeItemText(inst?.flight);
  if (!inst || !text) return null;
  return (
    <BarButton label={"Route · open the Route tab"} icon="route" onClick={() => openFlightTab(inst.title)}>
      {text}
    </BarButton>
  );
}

export function PortsItem({ ctx }: BarItemProps) {
  const inst = useFocusedRow(ctx.session);
  const own = !!inst && !inst.device;
  const fleet = useBarQuery<FleetPorts>(["ports"], () => api<FleetPorts>("/api/ports"), PORTS_EVERY_MS, own).data;
  if (!inst) return null;
  const ports = sessionPorts(inst, fleet);
  if (!ports.length) return null;
  const host = pageHost();
  if (ports.length === 1) {
    const p = ports[0];
    return (
      <BarButton label={portTitle(p, host)} icon="port" mono onClick={() => openUrl(portHref(p, host))}>
        {portsText(ports)}
      </BarButton>
    );
  }
  const menu: MenuEntry[] = [
    { kind: "group", label: "Open in the browser" },
    ...ports.map((p) => ({
      id: "open-" + p.port,
      label: ":" + p.port,
      detail: p.proc || undefined,
      icon: "external" as const,
      onSelect: () => openUrl(portHref(p, host)),
    })),
    { kind: "group" },
    {
      id: "copy",
      label: "Copy the addresses",
      icon: "copy" as const,
      onSelect: () => void copy(ports.map((p) => portHref(p, host)).join("\n"), "Addresses"),
    },
  ];
  return (
    <BarButton label={ports.length + " ports this session listens on"} icon="port" mono menu={menu} menuLabel="Ports">
      {portsText(ports)}
    </BarButton>
  );
}

registerBarItem({
  id: BRANCH_ITEM_ID,
  bar: "bottom",
  zone: "left",
  order: 10,
  label: "Branch",
  optional: true,
  render: BranchItem,
  visibleWhen: sessionInSight,
  foldAs: { step: FOLD.sessionFacts, to: "short" },
});

registerBarItem({
  id: ROUTE_ITEM_ID,
  bar: "bottom",
  zone: "left",
  order: 20,
  label: "Route",
  optional: true,
  render: RouteItem,
  visibleWhen: sessionInSight,
  foldAs: { step: FOLD.sessionFacts, to: "hide" },
});

registerBarItem({
  id: PORTS_ITEM_ID,
  bar: "bottom",
  zone: "left",
  order: 30,
  label: "Ports",
  optional: true,
  render: PortsItem,
  visibleWhen: sessionInSight,
  foldAs: { step: FOLD.sessionFacts, to: "hide" },
});
