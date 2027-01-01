/** The This computer popover (SPEC §13.1 "What you see", thisComputerModel):
 * what MindFlock is doing about memory and CPU, where memory is shown. The
 * bottom bar's memory item opens it while this computer runs short; the
 * Devices popover's "This computer ›" row opens it at any time.
 *
 *   This computer  studio-laptop
 *   Memory ▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬▬ 22.4 of 25.4 GB
 *          Sessions 9.6 GB · MindFlock 0.8 GB · everything else 12.0 GB
 *   CPU    ▬▬▬▬▬▬▬▬▬▬                         34%
 *   Memory is tight. MindFlock put 2 idle sessions to sleep. Next,
 *   docs-refresh can move to mac-mini.                  [Don't move it]
 *   What MindFlock does, gentlest first      (only while short)
 *   Biggest sessions here      Sleep idle sessions   (only while short)
 *   Your other computers                     (only while calm)
 *   When this computer runs short… ›
 *
 * A row of Your other computers shows that computer's own popover in
 * place (its numbers from its last report). Every query here runs only
 * while the popover is open. */

import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../../api/client";
import type { Instance } from "../../../../api/types";
import { queryClient, useDevices, useInstances, useMemory, useMemoryDetail } from "../../../../state/queries";
import { Icon } from "../../../../icons";
import { AgentLogo } from "../../../ui/AgentLogo";
import { Button } from "../../../ui/Button";
import { Popover } from "../../../ui/Popover";
import type { MenuItem } from "../../../ui/Menu";
import { OtherComputersSection } from "../../../usage/OtherDevices";
import { MemoryDetails } from "../../../usage/OverallMemory";
import { placementApi, uncheckedAsk, type MoveProposal } from "../../../../lib/placement";
import { deriveSessionState } from "../../../../lib/sessionState";
import { isRemote } from "../../../../lib/playbooks";
import { sleepSession, wakeSession } from "../../../../lib/wake";
import { openSettings } from "../../../../lib/openSettings";
import { toast } from "../../../../lib/toast";
import { errMsg } from "../../../../lib/format";
import { noteRefusal } from "../../../../lib/moveRefusals";
import { computerMark } from "../../../devices/MoveToMenu";
import { selfName } from "../devices/devicesItemModel";
import {
  FOOTER_OTHER,
  FOOTER_THIS,
  biggestOf,
  idleAwake,
  leadOf,
  memoryParts,
  meters,
  otherComputers,
  otherLead,
  otherStatus,
  reportMeters,
  staysWanted,
  stepsOf,
  type BigRow,
  type EpisodeStatus,
  type HereSession,
  type Lead,
  type Meter,
  type MoveRec,
  type OtherComputer,
  type Step,
  type Targets,
} from "./thisComputerModel";
import "./memoryPopover.css";
import { summaryMove } from "../../../../lib/capabilities";

export const POPOVER_WIDTH = 380;

/** The memory episode (GET /api/memory/capacity → shield.episode): what
 * MindFlock did while this computer ran short, and the last ones that
 * eased. Read only while `enabled`. */
export function useMemoryEpisode(enabled: boolean): EpisodeStatus | null {
  const q = useQuery({
    queryKey: ["memory-capacity"],
    queryFn: () => api<{ shield?: { episode?: EpisodeStatus } }>("/api/memory/capacity"),
    refetchInterval: 15_000,
    refetchIntervalInBackground: false,
    retry: false,
    enabled,
  });
  return q.isError ? null : q.data?.shield?.episode ?? null;
}

/** A local session as the popover reads it. */
export function hereSession(inst: Instance): HereSession {
  const agent = inst.program || inst.provider || "";
  const provider = inst.provider ? { provider: inst.provider } : {};
  if (inst.sleeping) return { title: inst.title, agent, ...provider, state: "asleep", sleptForMemory: inst.sleeping.reason === "memory" };
  const st = deriveSessionState(inst).state;
  return { title: inst.title, agent, ...provider, state: st === "working" ? "working" : st === "idle" && inst.status !== "paused" ? "idle" : "other" };
}

function refreshMoves() {
  void queryClient.invalidateQueries({ queryKey: ["placement-moves"] });
  void queryClient.invalidateQueries({ queryKey: ["placement-proposals"] });
}

/** Move to: the same move the session menu starts (a live handoff,
 * POST /api/instances/{title}/handoff). No toast when it goes: its row
 * says "moves to mac-mini" (SPEC §13.1.1). What couldn't be checked asks
 * first, with Move anyway. */
export async function moveTo(title: string, device: string): Promise<void> {
  const run = (ok: boolean) => placementApi.handoff(title, device, ok).then(refreshMoves);
  try {
    await run(false);
  } catch (e) {
    const q = uncheckedAsk(e);
    if (q) {
      toast(q, {
        duration: 30000,
        error: false,
        action: { label: "Move anyway", onClick: () => void run(true).catch((e2) => toast("Couldn't move it: " + errMsg(e2), { error: true })) },
      });
      return;
    }
    toast("Couldn't move it: " + errMsg(e), { error: true });
    // Not suggested again until it changes (lib/moveRefusals).
    noteRefusal(device, computerMark(device));
  }
}

/** Don't move it (this once): the ladder's offer is set aside. */
export async function dontMove(id: string): Promise<void> {
  try {
    await placementApi.dismiss(id);
  } catch (e) {
    toast("Couldn't set it aside: " + errMsg(e), { error: true });
  }
  refreshMoves();
}

// ---- the pieces ------------------------------------------------------------------

function Meters({ list, parts }: { list: Meter[]; parts?: string }) {
  return (
    <div className="mf-comp-meters">
      {list.map((m) => (
        <div key={m.label} className="mf-comp-meter-wrap">
          <div className="mf-comp-meter" data-meter={m.label} data-hot={m.hot || undefined}>
            <span className="mf-comp-meter-label">{m.label}</span>
            <span className="mf-comp-meter-bar" aria-hidden="true">
              <span style={{ width: (m.pct ?? 0) + "%" }} />
            </span>
            <span className="mf-comp-meter-text">{m.text}</span>
          </div>
          {m.label === "Memory" && parts ? <div className="mf-comp-parts">{parts}</div> : null}
        </div>
      ))}
    </div>
  );
}

function LeadLine({ lead, onKeep }: { lead: Lead; onKeep?: (id: string) => void }) {
  return (
    <div className="mf-comp-lead">
      <span data-lead>{lead.text}</span>
      {lead.keep ? (
        <span>
          <Button
            size="sm"
            variant="secondary"
            className="mf-comp-keep"
            title={"This once. " + lead.keep.title + " stays here"}
            onClick={() => onKeep?.(lead.keep!.id)}
          >
            Don't move it
          </Button>
        </span>
      ) : null}
    </div>
  );
}

function Steps({ steps }: { steps: Step[] }) {
  if (!steps.length) return null;
  return (
    <div className="mf-comp-sec">
      <div className="mf-comp-sec-head">What MindFlock does, gentlest first</div>
      <ol className="mf-comp-steps">
        {steps.map((s) => (
          <li
            key={s.n}
            className="mf-comp-step"
            data-done={s.done || undefined}
            data-now={s.now || undefined}
            data-na={s.na || undefined}
            aria-current={s.now ? "step" : undefined}
          >
            <span className="mf-comp-step-n">{s.done ? <Icon name="check" size={12} label="Done" /> : s.n}</span>
            <span className="mf-comp-step-text">{s.text}</span>
            {s.note ? <span className="mf-comp-step-note">{s.note}</span> : null}
          </li>
        ))}
      </ol>
    </div>
  );
}

export interface BigHandlers {
  onMove?: (title: string, device: string) => void;
  onSleep?: (title: string) => void;
  onWake?: (title: string) => void;
  onSleepIdle?: () => void;
}

function BigAction({ row, h }: { row: BigRow; h: BigHandlers }) {
  const a = row.action;
  switch (a.kind) {
    case "move":
      return (
        <Button size="sm" variant="secondary" title={summaryMove(row.provider) ? "It finishes its turn first. " + summaryMove(row.provider) : "It finishes its turn first so nothing is lost"} onClick={() => h.onMove?.(row.title, a.device)}>
          Move to {a.label}
        </Button>
      );
    case "sleep":
      return (
        <Button size="sm" variant="secondary" title="Frees its memory. Wakes on your next message" onClick={() => h.onSleep?.(row.title)}>
          Sleep
        </Button>
      );
    case "wake":
      return (
        <Button size="sm" variant="secondary" title="It wakes by itself on your next message" onClick={() => h.onWake?.(row.title)}>
          Wake
        </Button>
      );
    case "moving":
      return <span className="mf-comp-big-why">to {a.label} at its next pause</span>;
    case "stays":
      return <span className="mf-comp-big-why">stays: {a.why}</span>;
    default:
      return null;
  }
}

function Biggest({ rows, sleepIdle, h }: { rows: BigRow[]; sleepIdle: boolean; h: BigHandlers }) {
  if (!rows.length) return null;
  return (
    <div className="mf-comp-sec" data-biggest>
      <div className="mf-comp-sec-head">
        <span>Biggest sessions here</span>
        {sleepIdle ? (
          <Button
            size="sm"
            variant="quiet"
            className="mf-comp-sleepidle"
            title="Puts every idle session on this computer to sleep. Each wakes on your next message"
            onClick={() => h.onSleepIdle?.()}
          >
            Sleep idle sessions
          </Button>
        ) : null}
      </div>
      <ul className="mf-comp-big">
        {rows.map((r) => (
          <li key={r.title} className="mf-comp-big-row" data-big={r.title}>
            <AgentLogo agent={r.agent} size={14} />
            <span className="mf-comp-big-name">{r.title}</span>
            {r.amount ? <span className="mf-comp-big-amount">{r.amount}</span> : null}
            <span className="mf-comp-big-act">
              <BigAction row={r} h={h} />
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

// ---- the bodies --------------------------------------------------------------------

export interface ThisComputerView {
  meters: Meter[];
  parts: string;
  lead: Lead;
  steps: Step[];
  biggest: BigRow[];
  sleepIdle: string[];
  others: OtherComputer[];
}

/** This computer's inside. Calm is short: the meters, "All fine. Nothing to
 * do.", Your other computers. While short: the steps and Biggest sessions
 * here instead of the other computers. */
export function ThisComputerBody({
  view,
  onKeep,
  onOpen,
  ...h
}: { view: ThisComputerView; onKeep?: (id: string) => void; onOpen?: (key: string) => void } & BigHandlers) {
  const short = view.steps.length > 0;
  return (
    <div className="mf-comp">
      <Meters list={view.meters} parts={view.parts} />
      <LeadLine lead={view.lead} onKeep={onKeep} />
      {short ? <Steps steps={view.steps} /> : null}
      {short ? <Biggest rows={view.biggest} sleepIdle={view.sleepIdle.length > 0} h={h} /> : null}
      {short ? null : <OtherComputersSection rows={view.others} onOpen={onOpen} />}
      <DetailsFold />
    </div>
  );
}

/** Details (SPEC §12.2(b) U5): the last-hour graph, Outside MindFlock and
 * MindFlock itself, calm or short. Closed by default; what it reads loads
 * only while it is open. */
export function DetailsFold({ defaultOpen = false }: { defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <details className="mf-comp-sec mf-comp-details" open={open} onToggle={(e) => setOpen(e.currentTarget.open)}>
      <summary className="mf-comp-sec-head mf-comp-details-head">
        <Icon name="chev-r" size={12} />
        <span>Details</span>
      </summary>
      {open ? <MemoryDetails /> : null}
    </details>
  );
}

/** Another computer's inside: its meters from its last report, its state in
 * one sentence, and the rest of your computers (this one first). */
export function OtherComputerBody({
  comp,
  rest,
  onOpen,
}: {
  comp: OtherComputer;
  rest: OtherComputer[];
  onOpen?: (key: string) => void;
}) {
  return (
    <div className="mf-comp">
      {comp.connected && comp.report ? <Meters list={reportMeters(comp)} /> : null}
      <LeadLine lead={{ text: otherLead(comp), keep: null }} />
      <OtherComputersSection rows={rest} onOpen={onOpen} />
    </div>
  );
}

// ---- the popover ---------------------------------------------------------------------

function useThisComputer() {
  const reading = useMemory().data;
  const detailQ = useMemoryDetail(true);
  const selfQ = useQuery({
    queryKey: ["self-memory"],
    queryFn: () => api<{ own_mb?: number }>("/api/self/memory"),
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    retry: false,
  });
  const episode = useMemoryEpisode(true);
  const placementQ = useQuery({
    queryKey: ["placement-devices", "this-computer"],
    queryFn: () => placementApi.devices(),
    refetchInterval: 30_000,
    refetchOnMount: "always",
    retry: false,
  });
  const takesQ = useQuery({
    queryKey: ["placement-takes"],
    queryFn: () => api<{ targets?: Targets }>("/api/placement/takes"),
    refetchInterval: 60_000,
    retry: false,
  });
  const propQ = useQuery({
    queryKey: ["placement-proposals"],
    queryFn: () => placementApi.proposals(),
    refetchInterval: 15_000,
    retry: false,
  });
  const movesQ = useQuery({
    queryKey: ["placement-moves"],
    queryFn: () => api<{ moves: MoveRec[] }>("/api/placement/moves"),
    refetchInterval: 15_000,
    retry: false,
  });
  const devices = useDevices().data ?? null;
  const insts = useInstances().data;
  const sessions = useMemo(() => (insts || []).filter((i) => !isRemote(i)).map(hereSession), [insts]);
  const base = {
    reading,
    detail: detailQ.isError ? null : detailQ.data ?? null,
    selfMb: selfQ.isError ? null : selfQ.data?.own_mb ?? null,
    episode,
    placement: placementQ.isError ? null : placementQ.data ?? null,
    targets: takesQ.isError ? null : takesQ.data?.targets ?? null,
    devices,
    proposals: propQ.isError ? [] : (propQ.data?.proposals as MoveProposal[] | undefined) ?? [],
    moves: movesQ.isError ? [] : movesQ.data?.moves ?? [],
    sessions,
  };
  const wanted = staysWanted(base);
  const staysQ = useQuery({
    queryKey: ["placement-stays", wanted.join("\n")],
    queryFn: () => api<{ stays: Record<string, string> }>("/api/placement/stays?" + wanted.map((t) => "title=" + encodeURIComponent(t)).join("&")),
    refetchInterval: 30_000,
    retry: false,
    enabled: wanted.length > 0,
  });
  // A server without the stays read: every row may offer Move to (the
  // server still refuses one that must stay, and says why).
  const stays = staysQ.isError ? Object.fromEntries(wanted.map((t) => [t, ""])) : staysQ.data?.stays ?? null;
  const input = { ...base, stays };
  const view: ThisComputerView = {
    meters: meters(reading, input.detail),
    parts: memoryParts(reading, input.detail, input.selfMb),
    lead: leadOf(input),
    steps: stepsOf(input),
    biggest: biggestOf(input),
    sleepIdle: idleAwake(input),
    others: otherComputers(input.placement, input.targets, input.devices),
  };
  return view;
}

/** The popover, anchored at the bar item (or the devices item), opening
 * upward. `onClose` when it closes. */
export function ThisComputerPopover({ anchor, onClose }: { anchor: HTMLElement; onClose: () => void }) {
  const view = useThisComputer();
  const name = selfName(useDevices().data);
  // null: this computer; else the key of another one shown in place.
  const [which, setWhich] = useState<string | null>(null);
  const other = which ? view.others.find((c) => c.key === which) ?? null : null;
  const footer: MenuItem[] = [
    { id: "runs-short", label: other ? FOOTER_OTHER : FOOTER_THIS, onSelect: () => openSettings("devices") },
  ];
  const handlers: BigHandlers = {
    onMove: (t, d) => void moveTo(t, d),
    onSleep: (t) => void sleepSession(t),
    onWake: (t) => void wakeSession(t),
    onSleepIdle: () => view.sleepIdle.forEach((t) => void sleepSession(t)),
  };
  if (other) {
    const self: OtherComputer = {
      key: ":self",
      name,
      connected: true,
      word: view.steps.length ? (view.meters[0].hot ? "memory tight" : "CPU busy") : "fine",
      free: "",
      takes: false,
      alwaysOn: false,
      report: null,
    };
    const rest = [self, ...view.others.filter((c) => c.key !== other.key)];
    return (
      <Popover
        title={other.name}
        status={otherStatus(other) || undefined}
        anchor={{ el: anchor }}
        side="top"
        align="end"
        width={POPOVER_WIDTH}
        className="mf-comp-pop"
        footer={footer}
        onClose={onClose}
      >
        <OtherComputerBody comp={other} rest={rest} onOpen={(k) => setWhich(k === ":self" ? null : k)} />
      </Popover>
    );
  }
  return (
    <Popover
      title="This computer"
      status={name}
      anchor={{ el: anchor }}
      side="top"
      align="end"
      width={POPOVER_WIDTH}
      className="mf-comp-pop"
      footer={footer}
      onClose={onClose}
    >
      <ThisComputerBody view={view} onKeep={(id) => void dontMove(id)} onOpen={setWhich} {...handlers} />
    </Popover>
  );
}
