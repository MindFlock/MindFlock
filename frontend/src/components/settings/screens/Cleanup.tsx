/** Settings → Disk cleanup: the worktree garbage collector (backend
 * core/worktree_gc_driver.py; docs/web-ui.md, *Disk cleanup*).
 *
 * What exists, how much space it takes, what would be removed and why the
 * rest is kept; one button collects the provably safe set, and each row has
 * its own Remove — which, for anything holding work, asks first in the app's
 * own ui/Confirm (the desktop app has no window.confirm) and says where
 * the work was saved. A folder whose files can't be checked (its repository,
 * or git's record of it, is gone) has its own section: "Look inside" shows
 * what it holds (GET /api/cleanup/inspect), and it goes only from there —
 * at once when nothing in it could be lost, else after two in-page confirm
 * steps that name its size and how many files look like work, moved whole
 * to Left over (`even_unchecked`). The mode (Ask me · Off; never chosen is Off, and
 * Automatic shows only while it is chosen: it lives in Settings ›
 * Experimental, not yet proven) and the age line save through POST
 * /api/cleanup/settings.
 *
 * Each row also says which gitignored files exist only in it (a `.env`, local
 * config — `at_risk`; they are copied to the kept-work folder before it goes,
 * and keep it when they can't be), carries its reasons as closed codes
 * (`blockers`, `reasons`), and has "Ignore": the row stops being offered or
 * collected until it changes (POST /api/cleanup/dismiss, keyed by a
 * fingerprint of its state), listed under "Ignored by you".
 *
 * Above the list, "Agent leftovers" (LedgerPanel) is the disk ledger's view
 * (backend core/disk_ledger.py): disk used by kind and by session (every
 * file once, hard links included), what the next pass removes, what needs a
 * person, the folders inside checkouts (node_modules, pytest caches, code
 * indexes), and what was removed lately with the space it gave back. "Clean
 * now" runs the same collection as the background pass. */

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "../../../api/client";
import { toast } from "../../../lib/toast";
import { Confirm } from "../../ui/Confirm";
import type { ScreenProps } from "../SettingsDialog";
import {
  modeChoices,
  KIND_ONE,
  agoText,
  atRiskLine,
  collectedText,
  kindLabel,
  ledgerRowFacts,
  logLine,
  needsPersonText,
  nextPassText,
  sessionLabel,
  canRemove,
  failSentence,
  groupFreesText,
  scanNote,
  sizeText,
  cleanupModeOf,
  confirmText,
  groupItems,
  humanBytes,
  isUnchecked,
  needsConfirm,
  uncheckedConfirm,
  removedText,
  splitDismissed,
  STATE_LABEL,
  summaryLine,
  ownLine,
  usedAgo,
  whyLine,
  type CleanupItem,
  type CleanupMode,
  type CleanupReport,
  type InspectFacts,
  type InspectResult,
  type LedgerView,
  type RemoveResult,
} from "../../../lib/cleanup";
import { HubCleanup } from "../../hub/HubCleanup";
import "./cleanup.css";
import { InfoTip } from "../../InfoTip";
import { Card } from "../../ui/Card";
import { Field } from "../../ui/Field";
import { Row } from "../../ui/Row";
import { Segment } from "../../ui/Segment";
import { btnClass } from "../../ui/Button";
import { OPEN_LEFT_OVER } from "../../../lib/sessionActions";
import { useUi } from "../../../state/store";

/** Disk cleanup's one line about a closed session's folder, under Unused for. */
export const CLOSED_WAIT = "A closed session's folder waits a day instead (an agent's, 10 minutes); Reopen brings it back.";

export function Cleanup({ active }: ScreenProps) {
  const [rep, setRep] = useState<CleanupReport | null>(null);
  const [busy, setBusy] = useState("");
  const [asking, setAsking] = useState<CleanupItem | null>(null);
  const [looks, setLooks] = useState<Record<string, InspectFacts | "loading">>({});
  const [deleting, setDeleting] = useState<{ id: string; step: 1 | 2 } | null>(null);
  const [days, setDays] = useState("");
  const timer = useRef<number | undefined>(undefined);

  const load = useCallback(async (refresh = false) => {
    window.clearTimeout(timer.current);
    try {
      const r = await api<CleanupReport>("/api/cleanup" + (refresh ? "?refresh=1" : ""));
      setRep(r);
      setDays((d) => d || String(r.settings?.after_days || 14));
      if (r.scanning) timer.current = window.setTimeout(() => void load(), 2000);
    } catch (err) {
      toast(failSentence("Couldn't read the cleanup list", err));
    }
  }, []);

  useEffect(() => {
    if (active === false) return;
    void load();
    return () => window.clearTimeout(timer.current);
  }, [active, load]);

  const saveSettings = async (patch: { mode?: CleanupMode; after_days?: number }) => {
    try {
      const s = await api<{ mode: CleanupMode; after_days: number }>("/api/cleanup/settings", { json: patch });
      setRep((r) => (r ? { ...r, settings: s } : r));
      toast("Saved");
      if (patch.after_days !== undefined) void load(true);
    } catch (err) {
      toast(failSentence("Couldn't save the cleanup setting", err));
    }
  };

  const collect = async () => {
    setBusy("collect");
    try {
      const r = await api<{ removed: unknown[]; freed_bytes: number; skipped: unknown[] }>("/api/cleanup/collect", {
        json: {},
      });
      toast(collectedText(r));
    } catch (err) {
      toast(failSentence("Couldn't clean up", err));
    } finally {
      setBusy("");
      void load();
    }
  };

  const remove = async (it: CleanupItem, confirmed: boolean) => {
    if (needsConfirm(it) && !confirmed) {
      setAsking(it);
      return;
    }
    setAsking(null);
    setBusy(it.id);
    try {
      const r = await api<RemoveResult>("/api/cleanup/remove", { json: { id: it.id, confirm: confirmed } });
      toast(removedText(it, r), { duration: r.saved?.patch || r.saved?.bundle ? 15000 : undefined });
    } catch (err) {
      toast(failSentence("Couldn't put " + it.name + " away", err));
    } finally {
      setBusy("");
      void load();
    }
  };

  const dismiss = async (it: CleanupItem, undo: boolean) => {
    setBusy(it.id);
    try {
      await api("/api/cleanup/dismiss", { json: { id: it.id, undo } });
      toast(undo ? it.name + " is offered again." : it.name + " is ignored until it changes.");
    } catch (err) {
      toast(failSentence("Couldn't " + (undo ? "show " : "ignore ") + it.name, err));
    } finally {
      setBusy("");
      void load();
    }
  };

  const inspect = async (it: CleanupItem) => {
    if (looks[it.id] && looks[it.id] !== "loading") {
      setLooks(({ [it.id]: _gone, ...rest }) => rest);
      setDeleting(null);
      return;
    }
    setLooks((l) => ({ ...l, [it.id]: "loading" }));
    try {
      const r = await api<InspectResult>("/api/cleanup/inspect?id=" + encodeURIComponent(it.id));
      if (r.facts) setLooks((l) => ({ ...l, [it.id]: r.facts as InspectFacts }));
    } catch (err) {
      setLooks(({ [it.id]: _gone, ...rest }) => rest);
      toast(failSentence("Couldn't look inside " + it.name, err));
    }
  };

  const removeUnchecked = async (it: CleanupItem, anyway: boolean) => {
    setDeleting(null);
    setBusy(it.id);
    try {
      const r = await api<RemoveResult>("/api/cleanup/remove", {
        json: anyway ? { id: it.id, confirm: true, even_unchecked: true } : { id: it.id, confirm: true },
      });
      toast(removedText(it, r));
      setLooks(({ [it.id]: _gone, ...rest }) => rest);
    } catch (err) {
      toast(failSentence("Couldn't put " + it.name + " away", err));
    } finally {
      setBusy("");
      void load();
    }
  };

  return (
    <>
    <CleanupView
      rep={rep}
      busy={busy}
      asking={asking}
      looks={looks}
      deleting={deleting}
      onInspect={(it) => void inspect(it)}
      onDeleteStep={(it, step) => setDeleting(step ? { id: it.id, step } : null)}
      onRemoveUnchecked={(it, anyway) => void removeUnchecked(it, anyway)}
      days={days}
      onDays={setDays}
      onSaveDays={() => {
        const n = parseInt(days, 10);
        if (n >= 1 && n !== rep?.settings.after_days) void saveSettings({ after_days: n });
      }}
      onMode={(m) => void saveSettings({ mode: m })}
      onRefresh={() => void load(true)}
      onCollect={() => void collect()}
      onRemove={(it, ok) => void remove(it, ok)}
      onDismiss={(it, undo) => void dismiss(it, undo)}
      onCancel={() => setAsking(null)}
    />
    {/* Shared files' own line (components/hub/HubCleanup). */}
    <HubCleanup />
    </>
  );
}

/** The screen's markup from plain props (the vitest suite renders it). */
export function CleanupView(p: {
  rep: CleanupReport | null;
  busy: string;
  asking: CleanupItem | null;
  /** Looks inside folders that can't be checked, by item id. */
  looks?: Record<string, InspectFacts | "loading">;
  /** The unchecked deletion being confirmed, and its step. */
  deleting?: { id: string; step: 1 | 2 } | null;
  onInspect?(it: CleanupItem): void;
  onDeleteStep?(it: CleanupItem, step: 1 | 2 | null): void;
  onRemoveUnchecked?(it: CleanupItem, anyway: boolean): void;
  days: string;
  onDays(v: string): void;
  onSaveDays(): void;
  onMode(m: CleanupMode): void;
  onRefresh(): void;
  onCollect(): void;
  onRemove(it: CleanupItem, confirmed: boolean): void;
  /** "Ignore" (undo=false) / "Show again" (undo=true). */
  onDismiss?(it: CleanupItem, undo: boolean): void;
  onCancel(): void;
}) {
  const { rep } = p;
  const mode = cleanupModeOf(rep?.settings?.mode);
  const s = rep?.summary;
  const { shown: items, ignored } = splitDismissed(rep?.items || []);
  const groups: { key: string; title: string; items: CleanupItem[] }[] = groupItems(items);
  if (ignored.length) groups.push({ key: "ignored", title: "Ignored by you (until they change)", items: ignored });
  return (
    <>
      {/* The screen's name where it is drawn on its own; inside Settings the
          page head says it (set-screen-own-title, SettingsDialog.css). */}
      <h3 className="set-section-title set-screen-own-title">Disk cleanup</h3>
      <Card title="Cleanup" sub="Copies of your projects that agents leave behind">
        <Row
          id="cleanup-mode-row"
          label={
            <>
              Clean up{" "}
              <InfoTip label="What counts as safe">
                A worktree is put away (moved whole to Left over, never deleted) only when no session, route or run uses it, nothing in it is
                uncommitted, every commit is in the base branch or on a remote (squash merges count), and
                nobody has used it for {rep?.settings?.after_days || 14} days. Its branch goes too only
                when it is merged. An agent's own worktree is put away only once its branch is merged. An agent's temp
                folder, preview or clone is put away when no process uses it, no checkout inside it holds uncommitted
                files, unpushed commits or a stash, and it hasn't changed for the same days (a preview: an hour).
                Everything else stays, with the reason.
              </InfoTip>
            </>
          }
          help={modeChoices(mode).find((m) => m.value === mode)?.hint}
        >
          <span id="cleanup-mode-label" className="set-cleanup-mode">
            <Segment
              value={mode}
              onChange={(v) => p.onMode(v as CleanupMode)}
              options={modeChoices(mode).map((m) => ({ value: m.value, label: m.label }))}
            />
          </span>
        </Row>
        {/* What cleanup moves waits there (the desktop walk: Left over was
            three presses down in Needs you, found only from a toast). */}
        <Row id="cleanup-left-over" label="Left over" help="Everything cleanup moves waits there, and Put back returns it">
          <button type="button" className={btnClass("secondary", "sm")} onClick={() => useUi.getState().openDecisions({ tab: "leftovers" })}>
            {OPEN_LEFT_OVER}
          </button>
        </Row>
        <Row id="cleanup.after_days" label="Unused for" help="Days before a worktree or temp folder counts as safe" default={14}>
          <Field
            id="cleanup-days"
            className="set-num"
            type="number"
            min={1}
            max={3650}
            value={p.days}
            end={<span className="set-unit">days</span>}
            onChange={p.onDays}
            onBlur={p.onSaveDays}
          />
        </Row>
        {/* The one closed rule, in one plain line next to the age it
            differs from (the cleanup story: one age, and a closed session's
            folder sooner, said here rather than only in the tip). */}
        <p className="set-hint" id="cleanup-closed-wait">
          {CLOSED_WAIT}
        </p>
      </Card>

      {rep?.ledger && (
        <LedgerPanel ledger={rep.ledger} mode={mode} />
      )}

      {rep?.own && (
        <div className="set-row cleanup-own" id="cleanup-own">
          {ownLine(rep.own)}
        </div>
      )}
      <div className="set-row cleanup-head">
        <span className="cleanup-summary" id="cleanup-summary">
          {rep?.items == null ? "Looking at your disk…" : summaryLine(s)}
          {scanNote(rep)}
        </span>
        <span className="test-row">
          <button
            type="button"
            className="btn btn-secondary"
            id="cleanup-collect"
            disabled={!s?.safe_count || !!p.busy}
            onClick={p.onCollect}
          >
            {p.busy === "collect"
              ? "Moving…"
              : s?.safe_count
                ? "Clean now: move " + s.safe_count + " to Left over (" + humanBytes(s.safe_bytes) + ")"
                : "Nothing can go"}
          </button>
          <button type="button" className="btn btn-secondary" disabled={!!rep?.scanning} onClick={p.onRefresh}>
            {rep?.scanning ? "Checking…" : "Check again"}
          </button>
        </span>
      </div>
      {rep?.error && <p className="set-hint cleanup-error">{rep.error}</p>}

      {groups.map((g) => (
        <details
          className="cleanup-group"
          key={g.key}
          open={g.key === "safe" || g.key === "kept" || g.key === "unchecked"}
        >
          <summary>
            {g.title} <span className="cleanup-count">{g.items.length}</span>
            <span className="cleanup-size">{groupFreesText(g.items)}</span>
          </summary>
          <ul className="cleanup-list">
            {g.items.map((it) => (
              <li
                key={it.id}
                className={"cleanup-item cleanup-" + it.state + (it.dismissed ? " cleanup-dismissed" : "")}
                data-blockers={(it.blockers || []).join(" ")}
                data-reasons={(it.reasons || []).join(" ")}
              >
                <div className="cleanup-line">
                  <span className="cleanup-name" title={it.path}>
                    {it.name}
                  </span>
                  <span className="cleanup-badge">{STATE_LABEL[it.state] || it.state}</span>
                  <span className="cleanup-meta">
                    {it.agent || it.category ? (KIND_ONE[it.category || it.kind] || it.kind) + " · " : ""}
                    {it.session ? it.session + " · " : ""}
                    {sizeText(it)}
                    {it.last_used ? " · " + usedAgo(it.last_used) : ""}
                  </span>
                  {isUnchecked(it) && !it.in_use && (
                    <button
                      type="button"
                      className="btn btn-secondary cleanup-inspect"
                      disabled={!!p.busy || p.looks?.[it.id] === "loading"}
                      onClick={() => p.onInspect?.(it)}
                    >
                      {p.busy === it.id
                        ? "Putting away…"
                        : p.looks?.[it.id] === "loading"
                          ? "Looking…"
                          : p.looks?.[it.id]
                            ? "Hide"
                            : "Look inside"}
                    </button>
                  )}
                  {!it.in_use && p.onDismiss && (
                    <button
                      type="button"
                      className="btn btn-secondary cleanup-dismiss"
                      disabled={!!p.busy}
                      title={
                        it.dismissed
                          ? "Offer it again"
                          : "Stop offering or collecting it until something in it changes"
                      }
                      onClick={() => p.onDismiss?.(it, !!it.dismissed)}
                    >
                      {it.dismissed ? "Show again" : "Ignore"}
                    </button>
                  )}
                  {canRemove(it) && (
                    <button
                      type="button"
                      className="btn btn-secondary cleanup-remove"
                      disabled={!!p.busy}
                      onClick={() => p.onRemove(it, false)}
                    >
                      {p.busy === it.id ? "Putting away…" : "Put away"}
                    </button>
                  )}
                </div>
                <div className="cleanup-why">
                  {it.branch ? <code>{it.branch}</code> : null} {whyLine(it)}
                </div>
                {atRiskLine(it) && <div className="cleanup-why cleanup-at-risk">{atRiskLine(it)}</div>}
                {isUnchecked(it) && p.looks?.[it.id] && p.looks[it.id] !== "loading" && (
                  <UncheckedLook
                    it={it}
                    f={p.looks[it.id] as InspectFacts}
                    busy={!!p.busy}
                    step={p.deleting?.id === it.id ? p.deleting.step : null}
                    onStep={(step) => p.onDeleteStep?.(it, step)}
                    onRemove={(anyway) => p.onRemoveUnchecked?.(it, anyway)}
                  />
                )}
                {p.asking?.id === it.id && (
                  <Confirm
                    id="cleanup-confirm"
                    title={"Put " + it.name + " away?"}
                    body={confirmText(it, p.rep?.kept_dir) + (atRiskLine(it) ? " " + atRiskLine(it) : "")}
                    verb="Put away anyway"
                    onConfirm={() => p.onRemove(it, true)}
                    onCancel={p.onCancel}
                    destructive
                  />
                )}
              </li>
            ))}
          </ul>
        </details>
      ))}
      <p className="set-hint">
        Also from a terminal: <code>mindflock clean</code> lists the same, <code>mindflock clean --collect</code>{" "}
        moves the safe set to Left over, <code>mindflock clean --inspect ITEM</code> looks inside a folder that can't be
        checked, <code>mindflock leftovers</code> lists Left over.
      </p>
    </>
  );
}

/** "Agent leftovers": the disk ledger's breakdown over the list (pure
 * props, so the vitest suite renders it). */
export function LedgerPanel(p: {
  ledger: LedgerView;
  mode: CleanupMode;
  now?: number;
}) {
  const { ledger: l } = p;
  const now = p.now ?? Date.now() / 1000;
  if (l.error) return <p className="set-hint cleanup-error">Couldn't build the breakdown: {l.error}</p>;
  const person = needsPersonText(l);
  return (
    <section className="cleanup-ledger" id="cleanup-ledger" aria-labelledby="cleanup-ledger-title">
      <div className="cleanup-head cleanup-ledger-head">
        <span className="cleanup-ledger-title" id="cleanup-ledger-title">
          Agent leftovers
        </span>
        {/* No Clean now here: the one button is over the list below, with
            what it frees (T-061: it was here twice). */}
      </div>
      <p className="cleanup-ledger-line" id="cleanup-next-pass">
        {nextPassText(l, p.mode, now)}
      </p>
      {person && (
        <p className="cleanup-ledger-line cleanup-ledger-person" id="cleanup-needs-person">
          {person}
        </p>
      )}
      <div className="cleanup-ledger-tables">
        <LedgerTable
          id="cleanup-by-kind"
          head="By kind"
          rows={l.by_kind.map((r) => ({ key: r.key, name: kindLabel(r.key), bytes: r.bytes, count: r.count, facts: ledgerRowFacts(r) }))}
          extra={l.inside.map((r) => ({
            key: "inside-" + r.key,
            name: kindLabel(r.key) + " (inside the above)",
            bytes: r.bytes,
            count: r.count,
            facts: "",
          }))}
        />
        <LedgerTable
          id="cleanup-by-session"
          head="By session"
          rows={l.by_session.map((r) => ({
            key: r.key || "-",
            name: sessionLabel(r.key),
            bytes: r.bytes,
            count: r.count,
            facts: ledgerRowFacts(r),
          }))}
        />
      </div>
      {l.log.length > 0 && (
        <details className="cleanup-group cleanup-log" id="cleanup-log">
          <summary>
            Moved to Left over lately <span className="cleanup-count">{l.log.length}</span>
            <span className="cleanup-size">{humanBytes(l.freed_total)} in all</span>
          </summary>
          <ul className="cleanup-list">
            {l.log.map((e) => (
              <li key={e.path + e.at} className="cleanup-item cleanup-why" title={e.path}>
                {logLine(e, now)}
              </li>
            ))}
          </ul>
        </details>
      )}
      {l.log.length === 0 && l.freed_total === 0 && (
        <p className="cleanup-ledger-line cleanup-ledger-muted">Nothing moved yet{p.mode === "off" ? "" : "; the log starts with the first pass"}.</p>
      )}
      {l.log.length > 0 && (
        <p className="cleanup-ledger-line cleanup-ledger-muted">Last moved {agoText(l.log[0].at, now)}.</p>
      )}
    </section>
  );
}

function LedgerTable(p: {
  id: string;
  head: string;
  rows: { key: string; name: string; bytes: number | null; count: number; facts: string }[];
  extra?: { key: string; name: string; bytes: number | null; count: number; facts: string }[];
}) {
  return (
    <table className="cleanup-ledger-table" id={p.id}>
      <caption>{p.head}</caption>
      <tbody>
        {p.rows.map((r) => (
          <tr key={r.key}>
            <th scope="row">{r.name}</th>
            <td className="cleanup-ledger-num">{r.count}</td>
            <td className="cleanup-ledger-num">{humanBytes(r.bytes)}</td>
            <td className="cleanup-ledger-facts">{r.facts}</td>
          </tr>
        ))}
        {(p.extra || []).map((r) => (
          <tr key={r.key} className="cleanup-ledger-inside">
            <th scope="row">{r.name}</th>
            <td className="cleanup-ledger-num">{r.count}</td>
            <td className="cleanup-ledger-num">{humanBytes(r.bytes)}</td>
            <td className="cleanup-ledger-facts" />
          </tr>
        ))}
      </tbody>
    </table>
  );
}

/** A look inside a folder that can't be checked: the server's sentences,
 * the top-level entries, the files that look like work, how it compares
 * with its branch, and the way out — Put away when nothing could be lost,
 * else "Put away anyway…" and two in-page confirm steps. */
function UncheckedLook(p: {
  it: CleanupItem;
  f: InspectFacts;
  busy: boolean;
  step: 1 | 2 | null;
  onStep(step: 1 | 2 | null): void;
  onRemove(anyway: boolean): void;
}) {
  const { it, f } = p;
  const cmp = f.git.compare;
  const ask = p.step ? uncheckedConfirm(it, f, p.step) : null;
  return (
    <div className="cleanup-look" id={"cleanup-look-" + it.id}>
      <ul className="cleanup-look-lines">
        {f.summary.map((ln, i) => (
          <li key={i}>{ln}</li>
        ))}
      </ul>
      {f.top.length > 0 && (
        <div className="cleanup-look-block">
          <span className="cleanup-look-head">Top level</span>
          <ul className="cleanup-look-entries">
            {f.top.map((t) => (
              <li key={t.name} className={"cleanup-entry-" + t.kind}>
                <code>{t.name + (t.dir ? "/" : "")}</code> {t.files} {t.files === 1 ? "file" : "files"},{" "}
                {humanBytes(t.bytes)}
                {t.kind === "dependency" ? " · dependencies/caches" : t.kind === "git" ? " · git's" : ""}
              </li>
            ))}
            {f.top_more > 0 && <li>… and {f.top_more} more</li>}
          </ul>
        </div>
      )}
      {f.work_sample.length > 0 && (
        <div className="cleanup-look-block">
          <span className="cleanup-look-head">Files that look like work, newest first</span>
          <ul className="cleanup-look-entries">
            {f.work_sample.map((w) => (
              <li key={w.path}>
                <code>{w.path}</code> {humanBytes(w.bytes)} · {new Date(w.mtime * 1000).toLocaleString()}
              </li>
            ))}
          </ul>
        </div>
      )}
      {cmp && (cmp.changed.length > 0 || cmp.extra.length > 0 || cmp.missing.length > 0) && (
        <div className="cleanup-look-block">
          <span className="cleanup-look-head">Against branch {f.git.branch}</span>
          <ul className="cleanup-look-entries">
            {cmp.changed.length > 0 && <li>Changed: {cmp.changed.join(", ")}</li>}
            {cmp.extra.length > 0 && <li>Only here: {cmp.extra.join(", ")}</li>}
            {cmp.missing.length > 0 && <li>Missing here: {cmp.missing.join(", ")}</li>}
          </ul>
        </div>
      )}
      {!ask && (
        <span className="test-row">
          {f.safe ? (
            <button type="button" className="btn btn-secondary cleanup-remove" disabled={p.busy} onClick={() => p.onRemove(false)}>
              Put away
            </button>
          ) : f.mounts.length ? null : (
            <button type="button" className="btn btn-secondary cleanup-remove-anyway" disabled={p.busy} onClick={() => p.onStep(1)}>
              Put away anyway…
            </button>
          )}
        </span>
      )}
      {ask && (
        <Confirm
          id="cleanup-unchecked-confirm"
          title={ask.title}
          body={ask.body}
          verb={ask.confirmLabel}
          keepLabel="Keep it"
          busy={p.busy}
          onConfirm={() => (p.step === 1 ? p.onStep(2) : p.onRemove(true))}
          onCancel={() => p.onStep(null)}
          destructive
        />
      )}
    </div>
  );
}
