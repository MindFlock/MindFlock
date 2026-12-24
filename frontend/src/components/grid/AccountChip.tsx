/** Pane-header account chip: which auth profile this session's agent runs as,
 * click to hot-swap. Renders nothing until at least one profile exists, so the
 * header stays unchanged for anyone not using the feature. A swap persists the
 * pin and restarts the agent under the new identity server-side (the worktree,
 * shell pane and diff survive).
 *
 * The list is a ui/Menu (SPEC §4.7): the accounts, the one in use checked.
 * A thread belongs to the account that started it, so a session keeps one
 * conversation per account: swapping back reopens the one you left, a first
 * swap starts fresh (the toast says which).
 *
 * For OpenRouter-style profiles the menu also carries a Model submenu fed by
 * the key's own FULL model list. The overlay also enables Claude Code's
 * gateway model discovery, so its /model menu shows the gateway's curated
 * top-ranked set — but a model pinned here (ANTHROPIC_MODEL) bypasses that
 * menu, and only this picker offers the whole catalog and a per-session pin. */

import { useEffect, useRef, useState } from "react";
import { api, instApi } from "../../api/client";
import type { Instance } from "../../api/types";
import { toast } from "../../lib/toast";
import { accountRows, swapLabel } from "../../lib/accountRows";
import { refreshInstances, useAuthProfiles } from "../../state/queries";
import { Icon } from "../../icons";
import { Menu, type MenuEntry } from "../ui/Menu";

export function AccountChip({ inst }: { inst: Instance }) {
  const chipRef = useRef<HTMLButtonElement | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [models, setModels] = useState<string[] | null>(null);
  const { data } = useAuthProfiles();
  const profiles = data?.profiles || [];

  const effective = inst.profile_effective || "";
  const label = inst.profile_label || "default";
  const effectiveProfile = profiles.find((p) => p.id === effective);
  const modelCapable = !!effectiveProfile && effectiveProfile.kind !== "account";

  // The rows are built from the session's stored PIN, not the identity it
  // resolves to (see lib/accountRows for why that distinction is the whole
  // point).
  const rows = accountRows(inst.profile_id || "", data?.default_profile || "", profiles);

  // The OpenRouter catalog is fetched once per menu-open (the key answers
  // in ~1s; a failure just leaves the picker out — the swap rows still work).
  useEffect(() => {
    if (!open || !modelCapable || models !== null) return;
    if (effectiveProfile?.kind !== "openrouter") {
      setModels([]);
      return;
    }
    let live = true;
    (async () => {
      try {
        const r = await api<{ ok?: boolean; models?: string[] }>(
          "/api/settings/test/openrouter",
          { json: { profile_id: effective } }
        );
        if (live) setModels(r?.ok ? r.models || [] : []);
      } catch {
        if (live) setModels([]);
      }
    })();
    return () => {
      live = false;
    };
  }, [open, modelCapable, models, effective, effectiveProfile?.kind]);

  if (!profiles.length) return null;

  const swap = async (profileId: string, profileModel?: string) => {
    setBusy(true);
    setOpen(false);
    try {
      const body: Record<string, unknown> = { profile_id: profileId };
      if (profileModel !== undefined) body.profile_model = profileModel;
      const r = await instApi<{
        ok: boolean;
        note?: string;
        unchanged?: boolean;
        resumed?: boolean;
      }>(inst.title, "/profile", { json: body });
      if (r?.unchanged) return; // re-picked what was already running
      // Whether the conversation came back matters more than the identity did
      // — it is the one thing a swap changes that the pane cannot show until
      // the agent has finished relaunching.
      const thread =
        profileModel !== undefined
          ? ""
          : r?.resumed
            ? " — resuming its conversation"
            : " — starting a fresh conversation";
      toast(
        r?.note ||
          (profileModel !== undefined
            ? "Now running " + (profileModel || "the account's default model")
            : "Now running as " + swapLabel(profileId, profiles) + thread)
      );
      void refreshInstances();
    } catch (err) {
      toast("Swap failed: " + (err as Error).message);
    } finally {
      setBusy(false);
      setModels(null); // refetch next open (the key's catalog can change)
    }
  };

  // The Model submenu: the account's default, a pin outside the fetched
  // catalog (set via the CLI, or a model this key lost access to — shown as
  // what it is, never as "Account default"), then the key's full catalog.
  const pinned = inst.profile_model || "";
  const modelEntries: MenuEntry[] =
    models === null
      ? [{ id: "loading", label: "Loading models…", disabled: "one moment" }]
      : [
          {
            id: "default",
            label: effectiveProfile?.model ? "Account default (" + effectiveProfile.model + ")" : "Account default",
            checked: !pinned,
            onSelect: () => void swap(inst.profile_id || "", ""),
          },
          ...(pinned && !models.includes(pinned)
            ? [{ id: "pinned", label: pinned, detail: "pinned", checked: true, onSelect: () => {} } as MenuEntry]
            : []),
          ...models.map(
            (m): MenuEntry => ({ id: "m:" + m, label: m, checked: m === pinned, onSelect: () => void swap(inst.profile_id || "", m) }),
          ),
        ];

  const entries: MenuEntry[] = [
    ...rows.map(
      (row): MenuEntry => ({
        id: row.id || "__inherit",
        label: row.label,
        checked: row.current,
        onSelect: () => void swap(row.id),
      }),
    ),
    ...(modelCapable
      ? ([
          { kind: "group", label: "Model" },
          {
            id: "model",
            label: pinned || effectiveProfile?.model || "Account default",
            icon: "agent",
            submenu: modelEntries,
          },
        ] as MenuEntry[])
      : []),
  ];

  return (
    <>
      {/* A button, like the cost chip beside it: Tab reaches it and Enter
          opens the account list (usage.css resets its look). */}
      <button
        type="button"
        ref={chipRef}
        className="tok usage-trigger acct-chip"
        title="Account this agent runs as — click to swap"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={(ev) => {
          ev.stopPropagation();
          if (!busy) setOpen((o) => !o);
        }}
      >
        <span className="usage-head">{busy ? "swapping…" : "@" + label}</span>
        <span className="caret">
          <Icon name="chev-d" size={12} />
        </span>
      </button>
      {open && (
        <Menu
          label="Run this session as"
          anchor={{ ref: chipRef }}
          head={{
            icon: "account",
            title: "Run this session as",
            sub: "Restarts the agent; files, diff and terminal stay",
          }}
          entries={entries}
          onClose={() => setOpen(false)}
        />
      )}
    </>
  );
}
