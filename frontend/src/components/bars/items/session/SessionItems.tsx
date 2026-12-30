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
import { ideSession, rebaseRemoteAndPush } from "../../../../lib/sessionActions";
import { errMsg } from "../../../../lib/format";
import { fixChecks, resolveComments, setPrWatch, type PrChecksDoc } from "../../../../lib/prChecks";
import { useQuery, useQueryClient } from "@tanstack/react-query";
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
  ticketItem,
  type FleetPorts,
} from "./sessionItemModel";

export const BRANCH_ITEM_ID = "bottom.branch";
export const ROUTE_ITEM_ID = "bottom.route";
export const PORTS_ITEM_ID = "bottom.ports";
export const TICKET_ITEM_ID = "bottom.ticket";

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

/** "3 behind": commits on origin/<branch> this session doesn't have yet
 * (SPEC §12.2 P3; 0.24 said "↓3 behind" on the tile head). "" when none. */
export function behindText(behind: number | null | undefined): string {
  const n = Number(behind) || 0;
  return n > 0 ? n + " behind" : "";
}

/** What the branch menu knows beyond the row: the PR's checks as the pane's
 * checks strip last read them (`pr-checks`, shared cache), for Resolve
 * comments and Watch the PR. */
export interface BranchMenuExtra {
  doc?: PrChecksDoc | null;
  /** After a PR action, so the checks strip and this menu read again. */
  onChanged?: (doc?: PrChecksDoc) => void;
}

/** The branch menu (SPEC §5.5): Copy branch name · Open in your editor ·
 * Open on GitHub · Sync (only when it is behind, P3) · Open the PR · View
 * checks · Fix checks · Resolve comments · Watch the PR (P19: the 0.24 checks
 * strip's three, each only when it applies) · Copy link. */
export function branchMenu(
  inst: Pick<Instance, "title" | "branch" | "pr_url" | "pr_merged" | "merge_state" | "peer_share" | "behind">,
  extra: BranchMenuExtra = {},
): MenuEntry[] {
  const pr = prFacts(inst);
  const onGitHub = branchUrl(inst.branch, inst.merge_state?.url || inst.pr_url);
  const noPr = "no PR yet";
  const behind = behindText(inst.behind);
  const title = inst.title;
  const doc = extra.doc;
  const live = !!pr && !inst.pr_merged && !inst.peer_share;
  const failed = live && (inst.merge_state?.checks === "failed" || (doc?.checks || []).some((c) => c.state === "failed"));
  const unresolved = live ? doc?.comments?.unresolved || 0 : 0;
  const watching = !!doc?.watch && doc.watch.mode !== "off";
  const said = (what: string, n: number, one: string, held?: boolean) =>
    toast(what + ": " + n + " " + one + (n === 1 ? "" : "s") + (held ? " queued, its queue is paused" : " sent when its turn ends"));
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
    ...(behind && !inst.peer_share
      ? [
          {
            id: "sync",
            label: "Sync",
            icon: "push" as const,
            detail: behind,
            sub: "Puts its commits on top of origin/" + inst.branch + ", then pushes. Never a force-push",
            onSelect: () => void rebaseRemoteAndPush(title, "origin"),
          },
        ]
      : []),
    { kind: "group" },
    { id: "pr", label: "Open the PR", icon: "pr", disabled: pr ? undefined : noPr, onSelect: () => pr && openUrl(pr.url) },
    { id: "checks", label: "View checks", icon: "ci", disabled: pr ? undefined : noPr, onSelect: () => pr && openUrl(pr.url + "/checks") },
    ...(failed
      ? [
          {
            id: "fix-checks",
            label: "Fix checks",
            sub: "The agent gets the failed checks and the end of each log, delivered when its turn ends",
            onSelect: () =>
              void fixChecks(title)
                .then((r) => said("Fix checks", r.checks, "failed check", r.held))
                .catch((err) => toast("Fix checks: " + errMsg(err))),
          },
        ]
      : []),
    ...(unresolved > 0
      ? [
          {
            id: "resolve-comments",
            label: "Resolve comments",
            detail: unresolved + (unresolved === 1 ? " thread" : " threads"),
            onSelect: () =>
              void resolveComments(title)
                .then((r) => said("Resolve comments", r.threads, "thread", r.held))
                .catch((err) => toast("Resolve comments: " + errMsg(err))),
          },
        ]
      : []),
    ...(live
      ? [
          {
            id: "watch-pr",
            label: "Watch the PR",
            checked: watching,
            sub: "The agent hears when CI finishes, the PR conflicts, merges or gets a review, between its turns",
            onSelect: () =>
              void setPrWatch(title, watching ? "off" : "standing")
                .then(() => extra.onChanged?.())
                .catch((err) => toast("Watch the PR: " + errMsg(err))),
          },
        ]
      : []),
    {
      id: "copy-link",
      label: "Copy link",
      icon: "copy",
      disabled: pr || onGitHub ? undefined : noPr,
      onSelect: () => void copy(pr ? pr.url : onGitHub, "Link"),
    },
  ];
}

/** The PR's checks as the pane's checks strip last read them: never a fetch
 * of its own (the strip polls while the session is at its PR). */
function useCachedChecks(inst: Instance | undefined): { doc: PrChecksDoc | null; refresh: () => void } {
  const qc = useQueryClient();
  const title = inst?.title || "";
  const key = ["pr-checks", title, String(inst?.merge_state?.checks || "")];
  const q = useQuery<PrChecksDoc>({ queryKey: key, queryFn: () => Promise.reject(new Error("not fetched here")), enabled: false });
  return { doc: q.data ?? null, refresh: () => void qc.invalidateQueries({ queryKey: ["pr-checks", title] }) };
}

export function BranchItem({ ctx, folded }: BarItemProps) {
  const inst = useFocusedRow(ctx.session);
  const checks = useCachedChecks(inst);
  if (!inst || !inst.branch || inst.general) return null;
  const pr = folded ? null : prFacts(inst);
  const behind = folded ? "" : behindText(inst.behind);
  // "3 behind": origin/<branch> has commits it lacks; Sync is in the menu.
  const tip = (behindText(inst.behind) ? behindText(inst.behind) + " origin/" + inst.branch + ", Sync is in the menu. " : "") + branchTitle(inst.branch, prFacts(inst));
  return (
    <BarButton label={tip} icon="branch" mono menu={branchMenu(inst, { doc: checks.doc, onChanged: checks.refresh })} menuLabel="Branch">
      {inst.branch}
      {behind && " \u00b7 " + behind}
      {pr && (
        <>
          {" · PR #" + pr.number}
          {pr.checks && <Icon name={pr.checks.icon} size={12} label={pr.checks.word} />}
        </>
      )}
    </BarButton>
  );
}

/** The ticket the focused session came from: `SC-123 · In review`, a click
 * opens it in the tracker. Its state follows the board (the server reads it
 * every few minutes), "moved to …" for half an hour after it changed. */
export function TicketItem({ ctx }: BarItemProps) {
  const inst = useFocusedRow(ctx.session);
  const t = ticketItem(inst?.ticket, Date.now() / 1000);
  if (!inst || !t) return null;
  return (
    <BarButton label={t.tip} icon="stop-ticket" onClick={t.url ? () => openUrl(t.url) : undefined}>
      <span className={"bar-ticket" + (t.moved ? " is-moved" : "")}>{t.text}</span>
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
  id: TICKET_ITEM_ID,
  bar: "bottom",
  zone: "left",
  order: 15,
  label: "Ticket",
  optional: true,
  render: TicketItem,
  visibleWhen: sessionInSight,
  foldAs: { step: FOLD.sessionFacts, to: "hide" },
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
