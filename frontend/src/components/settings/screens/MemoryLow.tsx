/** Settings › Your computers › When this computer runs short (SPEC §13.1,
 * T-110): the one card for the ladder MindFlock climbs when this computer
 * runs short of memory or CPU, gentlest first. It replaces the Placement
 * card's "When this computer stays overloaded" (`placement.auto_move`, X22)
 * and its decision log (U14: "What moved, and why ›").
 *
 *   When this computer runs short   Memory or CPU. MindFlock eases it by itself, gentlest first.
 *   ① New starts wait                    Always on
 *   ② Put idle sessions to sleep         [on]
 *   ③ Move sessions to another computer  Automatically · Ask me · Never
 *   │  Move them to     mac-mini                         Choose ›
 *   │  Never moved      Sessions you pinned, and 8 kinds…  See which ›
 *   │  Coming back      When this computer has room again  Automatically · Ask me · Never
 *   ④ Pause new turns                    Always on
 *      What moved, and why                                See ›
 *
 * With one computer, step 3 reads "Needs a second computer of yours with
 * MindFlock · Add a computer…" and the rows under it hide. The steps carry
 * a numbered badge; the card never folds a row into More options.
 *
 * What each control keeps (nothing changes by itself: each shows what is
 * stored, and only a click writes):
 *   ② `general.memory_sleep_minutes` (0 = off) and `general.agent_memory.
 *     shed_idle` — the two ways idle sessions sleep for memory;
 *   ③ `placement.auto_move` on / ask / off (unset reads Ask me, as before);
 *   Move them to: `placement.targets[device].takes`;
 *   Coming back: `GET/PUT /api/placement/come-back` (backend core/move_wait);
 *   ① and ④ have no switch: they are how the ladder works. */

import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "../../../api/client";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Menu, type MenuEntry } from "../../ui/Menu";
import { Popover } from "../../ui/Popover";
import { Row } from "../../ui/Row";
import { Segment } from "../../ui/Segment";
import { Switch } from "../../ui/Switch";
import { useSettings } from "../useSettings";
import { storedOn } from "../rows";
import { queryClient, useDevices } from "../../../state/queries";
import {
  logLine,
  moveWithAsk,
  placementApi,
  type PlacementSettings,
} from "../../../lib/placement";
import {
  otherComputers,
  type OtherComputer,
  type Targets,
} from "../../bars/items/memory/thisComputerModel";
import "./memoryLow.css";

export const CARD_TITLE = "When this computer runs short";
export const CARD_SUB =
  "Memory or CPU. MindFlock eases it by itself, gentlest first.";
/** Step 3 with no other computer (SPEC §13.1). */
export const NEEDS_SECOND = "Needs a second computer of yours with MindFlock";

export type MoveMode = "on" | "ask" | "off";
export type ComeBack = "auto" | "ask" | "never";

/** Step 3's three answers, in the spec's order. */
export const MOVE_MODES: ReadonlyArray<{ value: MoveMode; label: string }> = [
  { value: "on", label: "Automatically" },
  { value: "ask", label: "Ask me" },
  { value: "off", label: "Never" },
];
/** Coming back's three answers (default Ask me). */
export const COME_BACK_MODES: ReadonlyArray<{
  value: ComeBack;
  label: string;
}> = [
  { value: "auto", label: "Automatically" },
  { value: "ask", label: "Ask me" },
  { value: "never", label: "Never" },
];

/** The eight kinds of session that never move by themselves (SPEC §13.1
 * "Never moved automatically"), as See which › lists them. */
export const NEVER_MOVED: readonly string[] = [
  "In the middle of a turn, or with its own question open",
  "Works in your own folder, not a worktree of its own",
  "Serves a port, like a dev server",
  "The one you're looking at, or typed into in the last 2 minutes",
  "Pinned (Never move this one), in a team run, fenced, shared with a peer, or at a running stop",
  "Could travel only as a bundle (no remote, or no copy there)",
  "Its agent isn't signed in on the other computer, or its uncommitted work is over 50 MB",
  "Moved in the last hour",
];

/** Step 3 as stored → the segment's value (unset or unknown reads Ask me,
 * the server's own default). */
export function moveMode(v: unknown): MoveMode {
  return v === "on" || v === "off" ? v : "ask";
}

/** Step 2: on unless either way of sleeping for memory was switched off. */
export function sleepOn(minutes: unknown, agentMemory: unknown): boolean {
  const m =
    minutes === undefined || minutes === null || minutes === ""
      ? 5
      : Number(minutes);
  const shed =
    agentMemory && typeof agentMemory === "object"
      ? (agentMemory as Record<string, unknown>).shed_idle
      : undefined;
  return m > 0 && storedOn(shed, true);
}

/** The settings patch for step 2's switch: both ways at once. Turned on
 * again, a minutes value of 0 goes back to the default 5; another value
 * is kept. */
export function sleepPatch(
  on: boolean,
  minutes: unknown,
  agentMemory: unknown,
): Record<string, unknown> {
  const am =
    agentMemory && typeof agentMemory === "object"
      ? { ...(agentMemory as Record<string, unknown>) }
      : {};
  am.shed_idle = on;
  const m = Number(minutes);
  return {
    memory_sleep_minutes: on ? (Number.isFinite(m) && m > 0 ? m : 5) : 0,
    agent_memory: am,
  };
}

/** "Move them to"'s value: the computers that take sessions, by name. */
export function takersLine(computers: OtherComputer[]): string {
  const names = computers.filter((c) => c.takes).map((c) => c.name);
  if (!names.length) return "No other computer takes sessions yet";
  return names.length <= 2
    ? names.join(" and ")
    : names.slice(0, 2).join(", ") + " and " + (names.length - 2) + " more";
}

/** Move them to › Choose: one checkable row per computer. */
export function takersEntries(
  computers: OtherComputer[],
  onToggle: (key: string, on: boolean) => void,
): MenuEntry[] {
  return computers.map((c) => ({
    id: "takes:" + c.key,
    label: c.name,
    icon: "device",
    checked: !!c.takes,
    detail: c.connected ? c.free || undefined : "not connected",
    keepOpen: true,
    onSelect: () => onToggle(c.key, !c.takes),
  }));
}

interface ComeBackState {
  mode: ComeBack;
  ok: boolean;
  ok_for: number | null;
  moves: Array<{
    id: string;
    title: string;
    namespaced: string;
    device: string;
  }>;
}

export const COME_BACK_KEY = ["placement-come-back"];

/** Coming back's state (shared with the rows' "↩ Bring back"). */
export function useComeBack(enabled = true) {
  return useQuery({
    queryKey: COME_BACK_KEY,
    queryFn: () => api<ComeBackState>("/api/placement/come-back"),
    enabled,
    staleTime: 30_000,
    refetchInterval: enabled ? 60_000 : false,
    retry: false,
  });
}

/** Add a computer…: the roster's own Add a computer, on this same page. */
function addComputer() {
  const btn =
    typeof document !== "undefined"
      ? document.getElementById("devices-invite-new")
      : null;
  const card =
    typeof document !== "undefined"
      ? document.getElementById("devices-roster")
      : null;
  card?.scrollIntoView?.({ block: "center", behavior: "smooth" });
  if (btn instanceof HTMLButtonElement && !btn.disabled) btn.click();
}

function Step({ n, label }: { n: number; label: string }) {
  return (
    <span className="ladder-step-label">
      <span className="ladder-badge" aria-hidden="true">
        {n}
      </span>
      <span>{label}</span>
    </span>
  );
}

export function MemoryLow() {
  const s = useSettings();
  const placementQ = useQuery({
    queryKey: ["placement-devices", "move-to"],
    queryFn: () => placementApi.devices(),
    staleTime: 15_000,
    retry: false,
  });
  const takesQ = useQuery({
    queryKey: ["placement-takes"],
    queryFn: () => api<{ targets?: Targets }>("/api/placement/takes"),
    staleTime: 30_000,
    retry: false,
  });
  const cfgQ = useQuery({
    queryKey: ["placement-settings"],
    queryFn: () => placementApi.settings(),
    staleTime: 15_000,
    retry: false,
  });
  const propsQ = useQuery({
    queryKey: ["placement-proposals"],
    queryFn: () => placementApi.proposals().catch(() => ({ proposals: [] })),
    refetchInterval: 15_000,
    retry: false,
  });
  const back = useComeBack();
  const devices = useDevices().data ?? null;
  const computers = otherComputers(
    placementQ.data ?? null,
    takesQ.data?.targets ?? null,
    devices,
  );
  const alone = computers.length === 0;

  const [choose, setChoose] = useState(false);
  const [which, setWhich] = useState(false);
  const [logOpen, setLogOpen] = useState(false);
  const chooseAt = useRef<HTMLSpanElement | null>(null);
  const whichAt = useRef<HTMLSpanElement | null>(null);
  const logAt = useRef<HTMLSpanElement | null>(null);
  const logQ = useQuery({
    queryKey: ["placement-log", 15],
    queryFn: () => placementApi.log(15),
    enabled: logOpen,
    retry: false,
  });

  const minutes = s.get("general", "memory_sleep_minutes");
  const agentMemory = s.get("general", "agent_memory");
  const mode = moveMode(cfgQ.data?.auto_move);

  const saveCfg = async (patch: Record<string, unknown>) => {
    const got = await placementApi.saveSettings(patch);
    queryClient.setQueryData<PlacementSettings>(["placement-settings"], got);
    void queryClient.invalidateQueries({ queryKey: ["placement-takes"] });
    void queryClient.invalidateQueries({ queryKey: ["placement-devices"] });
  };
  const setTakes = (key: string, on: boolean) =>
    void saveCfg({ targets: { [key]: { takes: on } } });
  const setComeBack = async (m: ComeBack) => {
    const got = await api<ComeBackState>("/api/placement/come-back", {
      method: "PUT",
      json: { mode: m },
    });
    queryClient.setQueryData(COME_BACK_KEY, got);
  };

  const proposals = propsQ.data?.proposals || [];

  return (
    <Card
      id="memory-low"
      className="ladder-card"
      title={CARD_TITLE}
      sub={CARD_SUB}
    >
      <Row
        id="memory-low-starts"
        label={<Step n={1} label="New starts wait" />}
        help="Or start on a computer with room"
      >
        <span className="ladder-fixed">Always on</span>
      </Row>
      <Row
        id="memory-low-sleep"
        label={<Step n={2} label="Put idle sessions to sleep" />}
        help="They wake on your next message. Frees memory, not CPU"
      >
        <Switch
          checked={sleepOn(minutes, agentMemory)}
          onChange={(on) =>
            void s.saveGroups({ general: sleepPatch(on, minutes, agentMemory) })
          }
        />
      </Row>
      {alone ? (
        <Row
          id="memory-low-move"
          label={<Step n={3} label="Move sessions to another computer" />}
          help={NEEDS_SECOND}
        >
          <Button
            size="sm"
            variant="secondary"
            id="memory-low-add"
            onClick={addComputer}
          >
            Add a computer…
          </Button>
        </Row>
      ) : (
        <>
          <Row
            id="memory-low-move"
            label={<Step n={3} label="Move sessions to another computer" />}
            help="At their next pause, one at a time. Branch and changes come along"
          >
            <Segment<MoveMode>
              label="Move sessions to another computer"
              value={mode}
              options={[...MOVE_MODES]}
              onChange={(v) => void saveCfg({ auto_move: v })}
            />
          </Row>
          <div className="ladder-subs" role="group" aria-label="Step 3">
            <Row
              id="memory-low-targets"
              className="ladder-sub"
              label="Move them to"
              help={takersLine(computers)}
            >
              <span ref={chooseAt}>
                <Button
                  size="sm"
                  variant="quiet"
                  id="memory-low-choose"
                  onClick={() => setChoose((v) => !v)}
                >
                  Choose ›
                </Button>
              </span>
              {choose && (
                <Menu
                  label="Computers that take sessions"
                  anchor={{ ref: chooseAt }}
                  entries={takersEntries(computers, setTakes)}
                  onClose={() => setChoose(false)}
                />
              )}
            </Row>
            <Row
              id="memory-low-never"
              className="ladder-sub"
              label="Never moved"
              help="Sessions you pinned, and 8 kinds like one serving a port"
            >
              <span ref={whichAt}>
                <Button
                  size="sm"
                  variant="quiet"
                  id="memory-low-which"
                  onClick={() => setWhich((v) => !v)}
                >
                  See which ›
                </Button>
              </span>
              {which && (
                <Popover
                  title="Never moved by themselves"
                  anchor={{ ref: whichAt }}
                  onClose={() => setWhich(false)}
                  id="memory-low-which-pop"
                >
                  <ul className="ladder-kinds">
                    {NEVER_MOVED.map((k) => (
                      <li key={k}>{k}</li>
                    ))}
                  </ul>
                  <p className="ladder-note">
                    You can still move any of them yourself, with Move to.
                  </p>
                </Popover>
              )}
            </Row>
            <Row
              id="memory-low-back"
              className="ladder-sub"
              label="Coming back"
              help="When this computer has room again"
            >
              <Segment<ComeBack>
                label="Coming back"
                value={back.data?.mode || "ask"}
                options={[...COME_BACK_MODES]}
                onChange={(v) => void setComeBack(v)}
              />
            </Row>
          </div>
        </>
      )}
      <Row
        id="memory-low-pause"
        label={<Step n={4} label="Pause new turns" />}
        help="Working sessions finish their turn first. Typing is never blocked"
      >
        <span className="ladder-fixed">Always on</span>
      </Row>
      {proposals.map((p) => (
        <Row
          key={p.id}
          className="ladder-ask"
          label={"Move " + p.title + " to " + (p.label || p.device) + "?"}
          help={p.reason}
        >
          <Button
            size="sm"
            onClick={() =>
              void moveWithAsk(
                (ok) => placementApi.accept(p.id, ok),
                "Moving " + p.title + "…",
                "Couldn't move it: ",
              ).then(() => propsQ.refetch())
            }
          >
            Move it
          </Button>
          <Button
            size="sm"
            variant="quiet"
            onClick={() =>
              void placementApi.dismiss(p.id).then(() => propsQ.refetch())
            }
          >
            Don't move it
          </Button>
        </Row>
      ))}
      <Row id="memory-low-log" label="What moved, and why">
        <span ref={logAt}>
          <Button
            size="sm"
            variant="quiet"
            id="memory-low-log-btn"
            onClick={() => setLogOpen((v) => !v)}
          >
            See ›
          </Button>
        </span>
        {logOpen && (
          <Popover
            title="What moved, and why"
            anchor={{ ref: logAt }}
            onClose={() => setLogOpen(false)}
            width={420}
            id="memory-low-log-pop"
          >
            {(logQ.data?.rows || []).length === 0 ? (
              <p className="ladder-note">
                {logQ.isLoading ? "Reading…" : "Nothing has moved yet."}
              </p>
            ) : (
              <ul className="ladder-log">
                {(logQ.data?.rows || []).map((r, i) => (
                  <li key={i} data-kind={r.kind}>
                    <span>{logLine(r)}</span>
                    {r.kind === "move.done" && typeof r.id === "string" && (
                      <Button
                        size="sm"
                        variant="quiet"
                        onClick={() =>
                          void moveWithAsk(
                            (ok) => placementApi.undo(String(r.id), ok),
                            "Bringing it back…",
                            "Couldn't bring it back: ",
                          ).then(() => logQ.refetch())
                        }
                      >
                        Bring back
                      </Button>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </Popover>
        )}
      </Row>
    </Card>
  );
}
