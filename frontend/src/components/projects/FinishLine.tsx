/** The finish line (PROJECTS-DESIGN §2): a few plain statements, each true
 * only with proof. Its proof chips carry their measured result and open the
 * fact they rest on; a statement not true yet says the proof still missing.
 *
 * Proposed (nobody agreed): "Sounds good" agrees (a person only; the server
 * refuses an agent), "Let's change it…" edits in place. Agreed: "Change…"
 * edits in place. None yet: the question, with the first prompt's words as a
 * start. Every point keeps a way to prove it (the server refuses one
 * without: 400 no_proof_kind). */

import { useEffect, useRef, useState } from "react";
import { Icon } from "../../icons";
import { btnClass } from "../ui/Button";
import { chipClass } from "../ui/Chip";
import { stateChipClass } from "../ui/StateChip";
import { toast } from "../../lib/toast";
import { agreeFinish, editFinish, errorWords, type ProjectPage, type Proof, type Statement, type StatementEdit } from "./projectsApi";
import { countWords, kindsForNew, proofNeeded } from "./projectWords";
import { useProjectsAt } from "./address";
import { openFact } from "./openFact";

function StatementMark({ s }: { s: Statement }) {
  if (s.state === "true") return <Icon name="check" size={14} className="pj-st-mark is-done" />;
  if (s.state === "false") return <Icon name="x" size={14} className="pj-st-mark is-danger" />;
  const now = s.sessions.length > 0;
  return <span className={"pj-st-ring" + (now ? " is-now" : "") + (s.state === "unchecked_since_deploy" ? " is-attn" : "")} aria-hidden="true" />;
}

function ProofChip({ p, page }: { p: Proof; page: ProjectPage }) {
  const opens = p.fact?.open;
  const words = p.text;
  if (!opens) return <span className={chipClass()}>{words}</span>;
  return (
    <button type="button" className={chipClass() + " pj-chip-link"} onClick={() => openFact(p.fact, page.work)}>
      {words}
    </button>
  );
}

function StatementRow({ s, page, focus }: { s: Statement; page: ProjectPage; focus: boolean }) {
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (focus) ref.current?.scrollIntoView?.({ block: "center" });
  }, [focus]);
  const need = s.state === "true" ? "" : proofNeeded(s.missing);
  return (
    <li ref={ref} className={"pj-st" + (focus ? " is-focus" : "")} data-statement={s.id} data-state={s.state}>
      <StatementMark s={s} />
      <div className="pj-st-body">
        <p className="pj-st-text">{s.text}</p>
        <div className="pj-chips">
          {s.proof.map((p, i) => (
            <ProofChip key={i} p={p} page={page} />
          ))}
          {s.failed && (
            <button type="button" className={stateChipClass("failed", "sm") + " pj-chip-link"} onClick={() => openFact(s.failed, page.work)}>
              {s.failed.text}
            </button>
          )}
          {s.state === "unchecked_since_deploy" && <span className={stateChipClass("attention", "sm")}>{s.unchecked_words || "Not checked since the last deploy"}</span>}
          {s.state === "not_provable" && <span className={chipClass({ outline: true })}>Not provable yet: say how we would know</span>}
          {need && <span className={chipClass({ outline: true })}>{need}</span>}
        </div>
      </div>
    </li>
  );
}

type Draft = { id?: string; text: string; kinds: Statement["proof_kinds"] };

function Editor({ page, onDone, start }: { page: ProjectPage; onDone(): void; start?: string }) {
  const first: Draft[] = page.statements.length
    ? page.statements.map((s) => ({ id: s.id, text: s.text, kinds: s.proof_kinds }))
    : [{ text: start || "", kinds: kindsForNew([]) }];
  const [rows, setRows] = useState<Draft[]>(first);
  const [busy, setBusy] = useState(false);
  const set = (i: number, text: string) => setRows((r) => r.map((x, j) => (j === i ? { ...x, text } : x)));
  const save = async () => {
    const kept = rows.filter((r) => r.text.trim());
    const remove = page.statements.filter((s) => !kept.some((k) => k.id === s.id)).map((s) => s.id);
    const edit: StatementEdit[] = kept.map((r) => ({ ...(r.id ? { id: r.id } : {}), text: r.text.trim(), proof_kinds: r.kinds }));
    if (!edit.length && !remove.length) return onDone();
    setBusy(true);
    try {
      await editFinish(page.id, edit, remove);
      onDone();
    } catch (e) {
      toast(errorWords(e, "Couldn't change the finish line."), { error: true });
    } finally {
      setBusy(false);
    }
  };
  return (
    <form
      className="pj-fl-edit"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}>
      <ol>
        {rows.map((r, i) => (
          <li key={i}>
            <input
              className="ui-field-input pj-fl-input"
              value={r.text}
              aria-label={`Point ${i + 1}`}
              placeholder="Finance can download a month of invoices as one CSV"
              autoFocus={i === 0}
              onChange={(e) => set(i, e.target.value)}
            />
            <button type="button" className={btnClass("ghost", "sm")} aria-label={`Remove point ${i + 1}`} onClick={() => setRows((x) => x.filter((_, j) => j !== i))}>
              <Icon name="x" size={12} />
            </button>
          </li>
        ))}
      </ol>
      <div className="pj-fl-acts">
        <button type="button" className={btnClass("ghost", "sm")} onClick={() => setRows((x) => [...x, { text: "", kinds: kindsForNew(page.statements) }])}>
          <Icon name="plus" size={12} />
          Add a point
        </button>
        <span className="pj-grow" />
        <button type="button" className={btnClass("ghost", "sm")} onClick={onDone}>
          Cancel
        </button>
        <button type="submit" className={btnClass("primary", "sm")} disabled={busy}>
          Save the finish line
        </button>
      </div>
      <p className="pj-quiet">Each point is true only with proof: merged, deployed, checked live, or you saying it works.</p>
    </form>
  );
}

/** Who proposed the finish line, truly: MindFlock wrote a line from the
 * first prompt (its own rule, no agent asked); an agent's reports are that
 * agent's (the desktop walk: a line made from the prompt read "proposed by
 * fix-broken-footer-links’s agent"). Pure. */
export function provenance(page: Pick<ProjectPage, "finish_line">): string {
  const f = page.finish_line;
  const from = f.proposed_by?.from || [];
  const who = f.proposed_by?.session;
  const parts: string[] = [];
  if (from.includes("prompt")) parts.push("proposed from your first prompt");
  if (from.includes("report")) parts.push(who ? `from ${who}’s reports` : "from its agent’s reports");
  let by = parts.join(" and ");
  if (!from.length && who) by = `proposed by ${who}’s agent`;
  else if (!from.includes("prompt") && by) by = "proposed " + by;
  const agreed = f.agreed ? (f.agreed_words ? `agreed by you ${f.agreed_words}` : "agreed by you") : "not agreed yet";
  return [by, agreed].filter(Boolean).join(" · ");
}

/** `editing` / `onEditing`: the page holds whether the editor is open, so the
 * lede's Propose one (no finish line yet) opens it here. Without them it
 * keeps its own. With no finish line and the editor closed the section is
 * left out: the lede already says "No finish line yet" beside its one press
 * (whole-day judge, fault 13). */
export function FinishLine({ page, editing: shown, onEditing }: { page: ProjectPage; editing?: boolean; onEditing?(on: boolean): void }) {
  const [own, setOwn] = useState(false);
  const editing = shown ?? own;
  const setEditing = onEditing ?? setOwn;
  const [busy, setBusy] = useState(false);
  const point = useProjectsAt((s) => s.point);
  const f = page.finish_line;
  const agree = async () => {
    setBusy(true);
    try {
      await agreeFinish(page.id);
      toast("Agreed. This is the finish line now.");
    } catch (e) {
      toast(errorWords(e, "Couldn't agree to it."), { error: true });
    } finally {
      setBusy(false);
    }
  };
  const none = !page.statements.length;
  if (none && !editing && onEditing) return null;
  return (
    <section className="pj-section" id="pj-finish" aria-labelledby="pj-finish-h">
      <div className="pj-section-head">
        <h2 id="pj-finish-h">Finish line</h2>
        {!none && <span className="pj-quiet">{countWords(page.count)} · {provenance(page)}</span>}
        {!none && !editing && f.agreed && (
          <button type="button" className={btnClass("ghost", "sm") + " pj-head-act"} onClick={() => setEditing(true)}>
            Change…
          </button>
        )}
      </div>
      {editing ? (
        <Editor page={page} onDone={() => setEditing(false)} start={f.ask?.start} />
      ) : none ? (
        <div className="pj-fl-none">
          <p>
            <em className="pj-unknown">No finish line yet.</em> {f.ask?.question || "What will be true when this is done?"}
          </p>
          <button type="button" className={btnClass("primary", "sm")} onClick={() => setEditing(true)}>
            Propose one
          </button>
        </div>
      ) : (
        <>
          {!f.agreed && (
            <div className="pj-fl-ask">
              <span>Is this the finish line?</span>
              <button type="button" className={btnClass("primary", "sm")} disabled={busy} onClick={() => void agree()}>
                Sounds good
              </button>
              <button type="button" className={btnClass("ghost", "sm")} onClick={() => setEditing(true)}>
                Let's change it…
              </button>
            </div>
          )}
          <ol className="pj-sts">
            {page.statements.map((s) => (
              <StatementRow key={s.id} s={s} page={page} focus={point === s.id} />
            ))}
          </ol>
        </>
      )}
    </section>
  );
}
