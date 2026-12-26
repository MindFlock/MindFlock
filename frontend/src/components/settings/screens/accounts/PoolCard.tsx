/** One agent's accounts (SPEC §9.4): a card per pool.
 *
 *   the accounts   in order — drag a row by its grip (or focus the grip and
 *                  press ↑ ↓) to move it; a position badge, the agent's
 *                  logo, the name and a tag, "Team plan · Signed in" (never
 *                  the e-mail address), a 5-hour and a week mini bar each ending in
 *                  its reset ("72% · 3:40 pm", "41% · Mon"), and ⋯ Rename ·
 *                  Sign in again · Keep for sessions I start · Leave out of
 *                  rotation · Remove
 *   the rules      inside the card, two accounts or more: When an account
 *                  hits its limit (Switch and continue · Ask me · Wait for
 *                  reset) · Start new sessions on the next account early (In
 *                  order only) · Use accounts · Keep one account for
 *                  sessions I start · When every account is out (Wait ·
 *                  Offer Codex); More options: Share conversations between
 *                  accounts
 *   one account    the row, what happens at its limit, and "+ Add a second
 *                  Claude account"; no rules
 *
 * The order and the rules are the pool's (PUT
 * /api/settings/auth-profiles/pools/<agent>), the same order the usage
 * popover and a new session's account walk read, so a drag here moves the
 * account everywhere. */

import { useEffect, useRef, useState, type DragEvent, type KeyboardEvent } from "react";
import { Icon } from "../../../../icons";
import { AgentLogo } from "../../../ui/AgentLogo";
import { Button } from "../../../ui/Button";
import { Card } from "../../../ui/Card";
import { Menu, useMenuTrigger, type MenuEntry } from "../../../ui/Menu";
import { Picker } from "../../../ui/Picker";
import { Row } from "../../../ui/Row";
import { Segment } from "../../../ui/Segment";
import { Field } from "../../../ui/Field";
import { Switch } from "../../../ui/Switch";
import {
  POLICY_OPTIONS,
  accountMenu,
  allOutHelp,
  allOutOptions,
  moveTo,
  onLimitHelp,
  onLimitOptions,
  policyHelp,
  reserveItems,
  type AccountAction,
  type AccountRow,
  type PoolConfig,
  type PoolView,
} from "./accountsModel";

export interface PoolCardProps {
  view: PoolView;
  pool: PoolConfig;
  /** Save pool fields; `from` is the control, for the "Saved" cue. */
  savePool(agent: string, changes: Partial<PoolConfig> & { reserve_id?: string | null }, from?: Element | null): void;
  onAction(agent: string, account: AccountRow, action: AccountAction): void;
  onAdd(agent: string): void;
}

/** A 5-hour or week mini bar: "5-hour · 72% · 3:40 pm" over a thin meter. */
function Mini({ bar }: { bar: AccountRow["bars"][number] }) {
  const w = bar.pct == null ? 0 : Math.max(0, Math.min(100, bar.pct));
  return (
    <span className="acct-mini" data-hot={bar.hot || undefined}>
      <span className="acct-mini-text">
        {bar.label} · {bar.text}
      </span>
      <span className="acct-mini-meter" role="meter" aria-label={bar.label + " used"} aria-valuemin={0} aria-valuemax={100} aria-valuenow={bar.pct ?? undefined}>
        <span style={{ width: w + "%" }} />
      </span>
    </span>
  );
}

function AccountMore({ a, count, onPick }: { a: AccountRow; count: number; onPick(action: AccountAction): void }) {
  const m = useMenuTrigger();
  const entries: MenuEntry[] = accountMenu(a, count).map((e) => ({
    id: e.action,
    label: e.label,
    checked: e.checked,
    disabled: e.disabled,
    danger: e.danger,
    onSelect: () => onPick(e.action),
  }));
  return (
    <>
      <Button size="sm" variant="quiet" icon="more" className="acct-more" aria-label={"More for " + a.name} {...m.triggerProps} />
      {m.open && <Menu {...m.menuProps} label={a.name} entries={entries} align="end" />}
    </>
  );
}

function AccountLine({
  agent,
  a,
  count,
  single,
  dragging,
  onGrabKey,
  dragProps,
  onPick,
}: {
  agent: string;
  a: AccountRow;
  count: number;
  single: boolean;
  dragging: boolean;
  onGrabKey(e: KeyboardEvent<HTMLButtonElement>): void;
  dragProps: Record<string, unknown>;
  onPick(action: AccountAction): void;
}) {
  return (
    <div
      className={"acct-row" + (dragging ? " is-dragging" : "") + (a.leftOut ? " is-left-out" : "")}
      data-account={a.id}
      id={"acct-" + agent + "-" + a.id}
      {...dragProps}
    >
      {single ? (
        <span className="acct-grip" aria-hidden="true" />
      ) : (
        <Button
          size="sm"
          variant="quiet"
          icon="grip"
          className="acct-grip"
          aria-label={"Move " + a.name + ", " + a.position + " of " + count + ". Up and down arrows move it."}
          onKeyDown={onGrabKey}
        />
      )}
      <span className="acct-pos" aria-hidden="true">
        {a.position}
      </span>
      <span className="acct-who">
        <span className="acct-name">
          <AgentLogo agent={agent} size={16} decorative />
          <b>{a.name}</b>
          {a.tag && <span className="acct-tag">{a.tag}</span>}
        </span>
        {a.sub && <span className="acct-sub">{a.sub}</span>}
        {a.warning && <span className="acct-warn">{a.warning}</span>}
      </span>
      <span className="acct-bars">
        {a.bars.length ? a.bars.map((b) => <Mini key={b.label} bar={b} />) : <span className="acct-note">{a.note}</span>}
      </span>
      <AccountMore a={a} count={count} onPick={onPick} />
    </div>
  );
}

export function PoolCard({ view, pool, savePool, onAction, onAdd }: PoolCardProps) {
  const { agent } = view;
  const count = view.accounts.length;
  const single = count < 2;
  const [drag, setDrag] = useState<string | null>(null);
  const [over, setOver] = useState<number | null>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const order = view.accounts.map((a) => a.id);

  const move = (id: string, to: number, from?: Element | null) => {
    const next = moveTo(order, id, to);
    if (next.join() !== order.join()) savePool(agent, { order: next }, from);
  };

  const rowDrag = (a: AccountRow, i: number) =>
    single
      ? {}
      : {
          draggable: true,
          onDragStart: (e: DragEvent<HTMLDivElement>) => {
            setDrag(a.id);
            e.dataTransfer.effectAllowed = "move";
            e.dataTransfer.setData("text/plain", a.id);
          },
          onDragOver: (e: DragEvent<HTMLDivElement>) => {
            if (!drag) return;
            e.preventDefault();
            const r = e.currentTarget.getBoundingClientRect();
            setOver(e.clientY < r.top + r.height / 2 ? i : i + 1);
          },
          onDrop: (e: DragEvent<HTMLDivElement>) => {
            e.preventDefault();
            if (drag != null && over != null) {
              const from = order.indexOf(drag);
              move(drag, over > from ? over - 1 : over, listRef.current);
            }
            setDrag(null);
            setOver(null);
          },
          onDragEnd: () => {
            setDrag(null);
            setOver(null);
          },
        };

  const grabKey = (a: AccountRow, i: number) => (e: KeyboardEvent<HTMLButtonElement>) => {
    if (e.key !== "ArrowUp" && e.key !== "ArrowDown") return;
    e.preventDefault();
    const to = e.key === "ArrowUp" ? i - 1 : i + 1;
    if (to < 0 || to >= count) return;
    move(a.id, to, listRef.current);
    // Keep the grip under the keyboard once the row has moved.
    setTimeout(() => document.querySelector<HTMLElement>(`#acct-${agent}-${CSS.escape(a.id)} .acct-grip`)?.focus(), 400);
  };

  const onLimit = pool.on_limit || "wait";
  const onLimitDefault = !!pool.on_limit_default;
  const allOut = pool.all_out === "offer" ? "offer" : "wait";
  const policy = pool.policy || "in_order";
  const early = pool.early_pct ?? 90;

  const accounts = (
    <div className="acct-list" ref={listRef} data-pool={agent}>
      {view.accounts.map((a, i) => (
        <div key={a.id} className="acct-slot" data-drop={over === i ? "before" : over === i + 1 && i === count - 1 ? "after" : undefined}>
          <AccountLine
            agent={agent}
            a={a}
            count={count}
            single={single}
            dragging={drag === a.id}
            onGrabKey={grabKey(a, i)}
            dragProps={rowDrag(a, i)}
            onPick={(action) => onAction(agent, a, action)}
          />
        </div>
      ))}
    </div>
  );

  const title = (
    <span className="acct-card-title">
      <AgentLogo agent={agent} size={16} decorative />
      {view.name}
    </span>
  );
  const sub = count === 1 ? "1 account" : count + " accounts";

  if (single) {
    return (
      <Card title={title} sub={sub} id={"accounts-pool-" + agent}>
        {accounts}
        <p className="acct-one-line">When it hits its limit, sessions wait and carry on by themselves at the reset.</p>
        <button type="button" className="ui-card-more acct-add" id={"acct-add-" + agent} onClick={() => onAdd(agent)}>
          <Icon name="plus" size={12} />
          <span className="ui-card-more-label">Add a second {view.short} account</span>
          <span className="ui-card-more-sum">With two, MindFlock keeps working when one hits its limit.</span>
        </button>
      </Card>
    );
  }

  const reserve = pool.reserve_id || "";
  return (
    <Card
      title={title}
      sub={sub}
      id={"accounts-pool-" + agent}
      more={{
        summary: "Share conversations between accounts",
        count: 1,
        children: (
          <Row
            id={"acct-" + agent + "-share-history"}
            label="Share conversations between accounts"
            help={pool.share_history_line || "One history for every account, kept on this computer"}
          >
            <Switch checked={!!pool.share_history} onChange={(on) => savePool(agent, { share_history: on }, document.getElementById("acct-" + agent + "-share-history"))} />
          </Row>
        ),
      }}
    >
      {accounts}
      <Row id={"acct-" + agent + "-on-limit"} label="When an account hits its limit" help={onLimitHelp(onLimit, onLimitDefault)}>
        <Segment
          value={onLimit}
          options={onLimitOptions()}
          onChange={(v) => savePool(agent, { on_limit: v }, document.getElementById("acct-" + agent + "-on-limit"))}
        />
      </Row>
      {policy === "in_order" && onLimit === "switch" && (
        <EarlyRow agent={agent} value={early} onSave={(v, el) => savePool(agent, { early_pct: v }, el)} />
      )}
      <Row id={"acct-" + agent + "-policy"} label="Use accounts" help={policyHelp(policy)}>
        <Segment
          value={policy}
          options={POLICY_OPTIONS.map((o) => ({ value: o.value, label: o.label }))}
          onChange={(v) => savePool(agent, { policy: v }, document.getElementById("acct-" + agent + "-policy"))}
        />
      </Row>
      <Row id={"acct-" + agent + "-reserve"} label="Keep one account for sessions I start" help="Work that starts by itself never uses it">
        <Picker
          label="Kept account"
          value={reserve}
          items={reserveItems(view)}
          onChange={(id) => savePool(agent, { reserve_id: id }, document.getElementById("acct-" + agent + "-reserve"))}
        />
      </Row>
      <Row id={"acct-" + agent + "-all-out"} label="When every account is out" help={allOutHelp(allOut, agent)}>
        <Segment
          value={allOut}
          options={allOutOptions(agent)}
          onChange={(v) => savePool(agent, { all_out: v }, document.getElementById("acct-" + agent + "-all-out"))}
        />
      </Row>
      <button type="button" className="ui-card-more acct-add" id={"acct-add-" + agent} onClick={() => onAdd(agent)}>
        <Icon name="plus" size={12} />
        <span className="ui-card-more-label">Add an account</span>
      </button>
    </Card>
  );
}

/** "Start new sessions on the next account early": at [90] % of the 5-hour
 * limit. Saved on blur or Enter, 1–100. */
function EarlyRow({ agent, value, onSave }: { agent: string; value: number; onSave(v: number, el: Element | null): void }) {
  const [v, setV] = useState(String(value));
  const [err, setErr] = useState("");
  useEffect(() => setV(String(value)), [value]);
  const id = "acct-" + agent + "-early";
  const commit = () => {
    const n = Number(v);
    if (!Number.isInteger(n) || n < 1 || n > 100) {
      setErr("A whole number from 1 to 100");
      return;
    }
    setErr("");
    if (n !== value) onSave(n, document.getElementById(id));
  };
  return (
    <Row id={id} label="Start new sessions on the next account early" help={err || "At this share of the 5-hour limit"} default={err ? undefined : 90}>
      <Field
        className="set-num"
        type="number"
        inputMode="numeric"
        min={1}
        max={100}
        value={v}
        invalid={!!err}
        end={<span className="set-unit">%</span>}
        onChange={setV}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") (e.target as HTMLInputElement).blur();
        }}
      />
    </Row>
  );
}
