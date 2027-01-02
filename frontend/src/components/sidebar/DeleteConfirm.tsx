/** The one Delete question (the row menu, the corner card's Delete…, the
 * bulk bar): what goes, and, when a branch holds commits that are nowhere
 * else, that it stays unless you tick "Also delete its branch (2 commits
 * are nowhere else)" (judge 10 daily 5; SPEC's command table). The server
 * keeps such a branch without the tick too (backend core/branch_keep). */

import { useEffect, useState, type ReactNode, type RefObject } from "react";
import { createRoot } from "react-dom/client";
import { Confirm } from "../ui/Confirm";
import {
  boxLabel,
  deleteAskButtons,
  fetchDeleteCheck,
  fetchDeleteCheckAll,
  splitForDelete,
  type BranchRisk,
  type DeleteCheck,
  type DeleteRow,
} from "../../lib/deleteCheck";
import { deleteConfirmText, deleteManyConfirmText, setAskDelete } from "../../lib/sessionActions";
import { displayName } from "../../state/store";

type Row = { title?: string; branch?: string; in_place?: boolean };

export interface DeleteConfirmProps {
  titles: readonly string[];
  rows: readonly Row[];
  title: ReactNode;
  verb: string;
  /** More under the words (the bulk bar's list of what else is lost). */
  extra?: ReactNode;
  initialFocus?: RefObject<HTMLElement | null>;
  onCancel(): void;
  /** `deleteBranch`: the box was ticked (only offered when a branch holds
   * commits that are nowhere else). `risks`: those branches. */
  onConfirm(deleteBranch: boolean, risks: BranchRisk[], known?: boolean): void;
}

export function DeleteConfirm({ titles, rows, title, verb, extra, initialFocus, onCancel, onConfirm }: DeleteConfirmProps) {
  const [check, setCheck] = useState<DeleteCheck | null | "checking">("checking");
  const [drop, setDrop] = useState(false);
  const key = titles.join("\n");
  useEffect(() => {
    let on = true;
    setCheck("checking");
    void fetchDeleteCheck(key.split("\n")).then((c) => on && setCheck(c));
    return () => {
      on = false;
    };
  }, [key]);
  const known = check !== "checking" && check !== null;
  const risks = known ? check.sessions : [];
  const many = titles.length > 1;
  const body = many ? deleteManyConfirmText(rows, known ? risks : "checking") : deleteConfirmText(rows[0], known ? risks[0] || null : "checking");
  return (
    <Confirm
      title={title}
      body={
        <>
          {body}
          {extra}
        </>
      }
      verb={verb}
      destructive
      initialFocus={initialFocus}
      onCancel={onCancel}
      onConfirm={() => onConfirm(drop && risks.length > 0, risks, known)}
    >
      {risks.length > 0 && (
        <label className="check mf-delete-branch">
          <input type="checkbox" checked={drop} onChange={(e) => setDrop(e.target.checked)} />
          <span>{boxLabel(risks, many)}</span>
        </label>
      )}
    </Confirm>
  );
}

/** The selection's ONE Delete question (the rail's selection bar, its
 * Delete… button and the Delete key; the lower bar's while the rail is
 * hidden), for any number of sessions on any computer:
 *
 *   Delete 12 sessions?
 *   Ends these sessions and moves their folders to Left over, uncommitted…
 *   These would lose something:
 *     api-auth: 3 files nobody committed
 *     docs-search: its agent is mid-turn
 *   The other 10 lose nothing.
 *   [ ] Also delete that branch (2 commits are nowhere else)
 *   Delete all 12            Keep them   [Delete the 10 safe ones]
 *
 * Only the sessions that would lose something are named, each with what
 * (lib/deleteCheck deleteLoses: the checks of a single Delete, none
 * dropped). The buttons wait for the check: nothing with work in it goes
 * before it has been named. Keep has the focus and Enter never deletes. A
 * branch whose commits are nowhere else stays unless its box is ticked, as
 * today. */
export function DeleteAsk({
  rows,
  stateOf,
  initialFocus,
  onCancel,
  onConfirm,
}: {
  rows: ReadonlyArray<DeleteRow & { branch?: string }>;
  /** The status icon's state of a session ("working", "asks", …). */
  stateOf(title: string): string;
  initialFocus?: RefObject<HTMLElement | null>;
  onCancel(): void;
  /** `titles`: what goes (all, or only the safe ones); `deleteBranch` and
   * `risks` as DeleteConfirm's. */
  onConfirm(titles: string[], deleteBranch: boolean, risks: BranchRisk[]): void;
}) {
  const [got, setGot] = useState<{ check: DeleteCheck; unchecked: string[] } | null>(null);
  const [drop, setDrop] = useState(false);
  const titles = rows.map((r) => r.title);
  const key = titles.join("\n");
  useEffect(() => {
    let on = true;
    setGot(null);
    void fetchDeleteCheckAll(key.split("\n")).then((c) => on && setGot(c));
    return () => {
      on = false;
    };
  }, [key]);
  const n = rows.length;
  const risks = got ? got.check.sessions.filter((r) => titles.includes(r.title)) : [];
  const split = got ? splitForDelete(rows, stateOf, risks, got.unchecked) : null;
  const b = deleteAskButtons(n, split ? split.safe.length : 0);
  const go = (which: string[]) => onConfirm(which, drop && risks.some((r) => which.includes(r.title)), risks.filter((r) => which.includes(r.title)));
  return (
    <Confirm
      title={"Delete " + (n === 1 ? displayName(titles[0]) : n + " sessions") + "?"}
      body={
        <>
          {deleteManyConfirmText(rows, got ? risks : "checking")}
          {!split ? (
            <span className="mf-delete-checking" role="status">
              {" "}Checking what each would lose…
            </span>
          ) : split.risky.length ? (
            <>
              <span className="mf-delete-lead">{split.risky.length === n ? (n === 1 ? " It would lose something:" : " Each would lose something:") : " These would lose something:"}</span>
              <ul className="mf-selbar-risks mf-delete-risky">
                {split.risky.map((r) => (
                  <li key={r.title}>
                    <b>{displayName(r.title)}</b>: {r.loses.join(", ")}
                  </li>
                ))}
              </ul>
              {split.safe.length > 0 && (
                <span className="mf-delete-safe">
                  {"The other " + split.safe.length + (split.safe.length === 1 ? " loses nothing." : " lose nothing.")}
                </span>
              )}
            </>
          ) : (
            <span className="mf-delete-safe">{n === 1 ? " It loses nothing else." : " None of them loses anything else."}</span>
          )}
        </>
      }
      verb={b.verb}
      keepLabel={b.keep}
      destructive
      disabled={!split}
      initialFocus={initialFocus}
      onCancel={onCancel}
      quiet={split && b.all ? { label: b.all, onClick: () => go(titles) } : undefined}
      onConfirm={() => split && go(b.safeOnly ? split.safe : titles)}
    >
      {risks.length > 0 && (
        <label className="check mf-delete-branch">
          <input type="checkbox" checked={drop} onChange={(e) => setDrop(e.target.checked)} />
          <span>{boxLabel(risks, n > 1)}</span>
        </label>
      )}
    </Confirm>
  );
}

/** Focus on "Keep it", never on the dialog (where Enter runs the verb). */
const KEEP_FOCUS = {
  get current() {
    if (typeof document === "undefined") return null;
    const all = document.querySelectorAll<HTMLElement>(".ui-confirm .ui-dlg-cancel");
    return all[all.length - 1] ?? null;
  },
} as RefObject<HTMLElement | null>;

/** Ask the Delete question in a root of its own (it stays up after the menu
 * that opened it has closed), for callers outside React. */
export function askDelete(titles: readonly string[], rows: readonly Row[], heading: string, verb: string, onYes: (deleteBranch: boolean, risks: BranchRisk[], checked?: boolean) => void) {
  if (typeof document === "undefined") return;
  const host = document.createElement("div");
  document.body.appendChild(host);
  const root = createRoot(host);
  const done = () => {
    root.unmount();
    host.remove();
  };
  root.render(
    <DeleteConfirm
      titles={titles}
      rows={rows}
      title={heading}
      verb={verb}
      initialFocus={KEEP_FOCUS}
      onCancel={done}
      onConfirm={(drop, risks, known) => {
        done();
        onYes(drop, risks, known);
      }}
    />
  );
}

// The sidebar's Delete, the corner card's and the palette's ask this one
// question through lib/sessionActions.deleteSession.
setAskDelete(askDelete);
