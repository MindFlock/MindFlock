/** What the tile adds to the session's one menu and head so that every 0.24
 * session action is still one menu away (SPEC §12.2, T-163):
 *
 *  - `withTileVerify`: the Verify rows for the tile's ⋯ › Verify ▸ (M6, M7,
 *    P42): start it (Verify / Verify again) or Stop verifying, Verify steps…
 *    (with the verdict), and Open the agent verifying when another session
 *    works the steps. 0.24's pane menu lost Verify again and Stop verifying
 *    once a verify existed; here they stay.
 *  - `openStartWorker`: ⋯ › Workers ▸ "Start a worker from here…" (W14): a
 *    session forked from this one (its project, a worktree on its branch, a
 *    worker's name, its agent), as the Canvas's "From a session" does.
 *  - `WatchingChip`: the tile head's `Watching ▾ · Take control` on a shared
 *    session (DV17, P6): Take control or Let go, Follow a guest who is on it,
 *    Open the chat (DV18). Nothing while you are alone on the session.
 *
 * lib/paneHeader `tileMenuEntries` places the rows by their keys. */

import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api, instApi } from "../../api/client";
import { createRoot } from "react-dom/client";
import type { Instance } from "../../api/types";
import { Icon } from "../../icons";
import type { MenuItem as SessionItem, SessionMenuModel } from "../../lib/sessionMenu";
import { cachedPlanFor } from "../../lib/stage";
import { displayName, useUi } from "../../state/store";
import { refreshInstances } from "../../state/queries";
import { errMsg } from "../../lib/format";
import { toast } from "../../lib/toast";
import { agentName } from "../../lib/agentNames";
import { instances, selectSession } from "../../lib/sessionActions";
import { defaultOptions, workerTitle } from "../../lib/newBlock";
import { driveControl, othersPresent, setDriver } from "../../lib/presence";
import { guestName, toggleFollow, useGuestFocus } from "../../lib/guestFocus";
import { openChatByHand } from "../../lib/chat";
import { verifyMenuItem } from "../sidebar/verifyMenu";
import { watchSessionOf } from "../behaviors/cardModel";
import { blockBody, postInstance } from "../flights/NewSessionBlock";
import { Chip } from "../ui/Chip";
import { Dialog } from "../ui/Dialog";
import { Field } from "../ui/Field";
import { Menu, type MenuEntry } from "../ui/Menu";

// --- ⋯ › Verify ▸ ----------------------------------------------------------------

/** The model with the tile's Verify rows in its Ship group (else its first):
 * the start or stop row (sidebar/verifyMenu), the steps row under one key
 * ("verify-steps": lib/stage withVerifyVerdict's verdict row, or the plain
 * "Verify steps…"), and Open the agent verifying when a session other than
 * this one works the steps (P42; it opens read-only beside the others). */
export function withTileVerify(model: SessionMenuModel, inst: Instance): SessionMenuModel {
  if (!model.groups.length) return model;
  const start = verifyMenuItem(inst);
  const plan = cachedPlanFor(inst);
  const watch = plan ? watchSessionOf(plan) : "";
  const watchItem: SessionItem | null =
    watch && watch !== inst.title
      ? {
          key: "verify-watch",
          label: "Open the agent verifying",
          title: "Open " + displayName(watch) + " beside your sessions. Closing it doesn't stop Verify",
          run: () => {
            const ui = useUi.getState();
            ui.openVerifyPane(watch);
            ui.setView("grid");
          },
        }
      : null;
  const at = Math.max(
    0,
    model.groups.findIndex((g) => g.id === "ship"),
  );
  return {
    ...model,
    groups: model.groups.map((g, i) => {
      // The steps row under its one key: "checklist", or the verdict row
      // withVerifyVerdict left under "verify" (this runs before any start
      // row is added, so a "verify" here is always that one).
      const items: SessionItem[] = g.items.map((it) =>
        it.key === "checklist" || it.key === "verify" ? { ...it, key: "verify-steps", label: "Verify steps…" } : it,
      );
      if (i !== at) return { ...g, items };
      return { ...g, items: [...(start ? [start] : []), ...items, ...(watchItem ? [watchItem] : [])] };
    }),
  };
}

// --- ⋯ › Workers ▸ › Start a worker from here… -------------------------------------

/** Whether a worker can be forked from it here: a live session of this
 * computer with a folder, not a peer's shared folder, not General. */
export function canStartWorker(inst: Partial<Instance>): boolean {
  return !!inst.title && !!inst.path && !inst.device && !inst.peer_share && !inst.general && !inst.pending && !inst.workspace_missing;
}

/** The create body for a worker forked from `inst`: its project, a worktree
 * on its branch, a worker's name ("api-auth-w1"), its agent. Pure over its
 * inputs (the vitest pins it). */
export function workerBody(inst: Pick<Instance, "title" | "path" | "branch" | "provider" | "program">, task: string, taken: Iterable<string>): Record<string, unknown> {
  const parent = { title: inst.title, repo: inst.path || "", branch: inst.branch || "" };
  return blockBody({
    repo: parent.repo,
    prompt: task.trim(),
    program: inst.provider || inst.program || "",
    launchArgs: "",
    options: defaultOptions(),
    title: workerTitle(inst.title, taken),
    parent,
  });
}

/** The ask: one line for its task, then Start worker. */
export function StartWorkerDialog({ inst, onDone, inline }: { inst: Instance; onDone(): void; inline?: boolean }) {
  const [task, setTask] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const name = displayName(inst.title);
  const agent = agentName(inst.provider || inst.program || "");
  const start = async () => {
    if (busy) return;
    setBusy(true);
    setError("");
    try {
      const made = await postInstance(
        workerBody(
          inst,
          task,
          instances().map((r) => r.title),
        ),
        "",
      );
      onDone();
      toast("Started " + displayName(made || "a worker") + " from " + name);
      void refreshInstances();
      if (made) selectSession(made, { noKeyboard: true });
    } catch (err) {
      setError(errMsg(err));
      setBusy(false);
    }
  };
  return (
    <Dialog
      size="M"
      inline={inline}
      title={"Start a worker from " + name}
      purpose={"A new session in the same project, on a branch from " + (inst.branch || "its work") + (agent ? ", running " + agent : "") + "."}
      onCancel={onDone}
      verb={{ label: busy ? "Starting…" : "Start worker", onRun: () => void start(), disabled: busy }}
    >
      <Field label="Task" value={task} onChange={setTask} placeholder="What should the worker do? (it can wait for you)" autoFocus />
      {error && (
        <p className="ui-dlg-error" role="alert">
          {error}
        </p>
      )}
    </Dialog>
  );
}

/** Opens the ask in a root of its own, so it outlives the menu. */
export function openStartWorker(inst: Instance) {
  if (typeof document === "undefined") return;
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  const done = () => {
    root.unmount();
    host.remove();
  };
  root.render(<StartWorkerDialog inst={inst} onDone={done} />);
}

// --- ⋯ › Account ▸ › Model ---------------------------------------------------------

/** The models a session on a key (not a CLI login) can run, for ⋯ › Account
 * ▸'s Model rows (SPEC §12.2 P5; 0.24's always-shown account chip had them,
 * 1.0's chip shows only once the account is switched). An OpenRouter key's
 * catalog is read once in ten minutes; any other key offers its default and
 * a pin. Null on a CLI login. */
export function useModelChoices(
  inst: Pick<Instance, "title" | "profile_id" | "profile_effective" | "profile_model">,
  profiles: Array<{ id: string; kind?: string; model?: string }>,
): { current: string; choices: string[]; pick(model: string): void } | null {
  const eff = profiles.find((p) => p.id === (inst.profile_effective || ""));
  const kind = eff && eff.kind !== "account" ? eff.kind || "" : "";
  const catalog = useQuery({
    queryKey: ["tile-models", inst.profile_effective || ""],
    queryFn: () =>
      api<{ ok?: boolean; models?: string[] }>("/api/settings/test/openrouter", { json: { profile_id: inst.profile_effective } }).then((r) =>
        r?.ok ? r.models || [] : [],
      ),
    enabled: kind === "openrouter",
    staleTime: 10 * 60_000,
    retry: false,
  });
  if (!kind) return null;
  const pinned = inst.profile_model || "";
  const list = catalog.data || [];
  return {
    current: pinned,
    choices: pinned && !list.includes(pinned) ? [pinned, ...list] : list,
    pick: (model: string) =>
      void instApi<{ ok: boolean; note?: string; unchanged?: boolean }>(inst.title, "/profile", {
        json: { profile_id: inst.profile_id || "", profile_model: model },
      })
        .then((r) => {
          if (r?.unchanged) return;
          toast(r?.note || "Now running " + (model || "the account's default model"));
          void refreshInstances();
        })
        .catch((err) => toast("Couldn't change the model: " + errMsg(err))),
  };
}

// --- The tile head's Watching ▾ · Take control ------------------------------------

type DriveInst = Pick<Instance, "title" | "viewers" | "driver" | "driver_name">;

/** The chip's words and its menu, or null while you are alone on it. Pure
 * over its inputs (the vitest pins it). */
export function watchingChip(
  inst: DriveInst,
  me: string,
  o: {
    guests: Array<{ link: string; label: string; following: boolean }>;
    onDrive(action: "take" | "release"): void;
    onFollow(link: string): void;
    onChat(): void;
  },
): { label: string; tip: string; take: boolean; entries: MenuEntry[] } | null {
  const ctl = driveControl(inst, me);
  if (!ctl && !o.guests.length) return null;
  const driving = !!ctl?.driving;
  const label = driving ? "Driving" : inst.driver ? "Watching" : "Shared";
  const entries: MenuEntry[] = [];
  if (ctl)
    entries.push(
      driving
        ? { id: "let-go", label: "Let go", icon: "undo", sub: "Someone watching can take the keyboard", onSelect: () => o.onDrive("release") }
        : { id: "take-control", label: "Take control", icon: "keyboard", sub: ctl.tip, onSelect: () => o.onDrive("take") },
    );
  if (o.guests.length) {
    entries.push({ kind: "group" });
    for (const g of o.guests)
      entries.push({
        id: "follow-" + g.link,
        label: (g.following ? "Following " : "Follow ") + guestName(g.label),
        checked: g.following,
        sub: g.following ? "Your selection moves with theirs. Click to stop" : "Your selection moves with theirs",
        onSelect: () => o.onFollow(g.link),
      });
  }
  entries.push({ kind: "group" }, { id: "chat", label: "Open the chat", icon: "send", onSelect: o.onChat });
  return { label, tip: ctl ? ctl.tip : "Guests are on this session", take: !!ctl && !driving, entries };
}

export function WatchingChip({ inst, me }: { inst: DriveInst; me: string }) {
  const slot = useRef<HTMLSpanElement | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const { focus, following } = useGuestFocus();
  const guests = Object.values(focus)
    .filter((f) => f.title === inst.title)
    .map((f) => ({ link: f.link, label: f.label, following: following === f.link }));
  const drive = async (action: "take" | "release") => {
    setBusy(true);
    try {
      await setDriver(inst.title, action);
      refreshInstances();
    } catch (err) {
      toast("Couldn't " + (action === "take" ? "take control" : "let go") + ": " + errMsg(err));
    } finally {
      setBusy(false);
    }
  };
  const chip = watchingChip(inst, me, {
    guests,
    onDrive: (a) => void drive(a),
    onFollow: (link) => void toggleFollow(link),
    onChat: () => openChatByHand(inst.title),
  });
  if (!chip || (!othersPresent(inst, me) && !guests.length)) return null;
  return (
    <span className="tile-chip-slot tile-watching" ref={slot} onMouseDown={(e) => e.stopPropagation()}>
      <Chip
        title={chip.tip}
        className={"tile-chip tile-drive" + (chip.label === "Driving" ? " is-driving" : "")}
        selected={chip.label === "Driving"}
        onClick={(e) => {
          e.stopPropagation();
          setOpen((v) => !v);
        }}
      >
        {chip.label}
        <Icon name="chev-d" size={12} />
      </Chip>
      {chip.take && (
        <>
          <span className="tile-watching-sep" aria-hidden="true">
            {"\u00b7"}
          </span>
          <button
            type="button"
            className="tile-take-control"
            title={chip.tip}
            disabled={busy}
            onClick={(e) => {
              e.stopPropagation();
              void drive("take");
            }}
          >
            Take control
          </button>
        </>
      )}
      {open && <Menu label={"Who is on " + inst.title} anchor={{ ref: slot }} entries={chip.entries} onClose={() => setOpen(false)} />}
    </span>
  );
}
