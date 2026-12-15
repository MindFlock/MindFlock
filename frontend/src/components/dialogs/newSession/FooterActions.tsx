/** The New dialog's action row: page 1's ONE primary (Start ↵ — a named
 * project starts now; otherwise the agent fills the form in for review) with "Set it up
 * myself" beside it (or an Intake batch's Start N), or the form's ← Back /
 * Start, with the error line beside them. "Save as template…" lives in the form's More options fold — a name
 * page 1's button gave up so the two never read as one thing. */

import { useEffect, useState, type Dispatch, type SetStateAction } from "react";
import { startLabel } from "../../../lib/runStart";
import type { RunDraft } from "../NewList";
import { START_LABEL, elapsedLabel } from "../newSession";

/** Seconds since `since`, ticking once a second while mounted. */
export function Elapsed({ since }: { since: number }) {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const h = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(h);
  }, []);
  return <span className="nf-elapsed">{elapsedLabel((now - since) / 1000)}</span>;
}

/** The ring and a word on the button that was pressed; the line under the
 * box ("Asking Claude Code to fill in the details… 0:04 (up to 30 s)") says
 * who is doing what, and for how long at most. */
function Reading({ slow }: { slow: boolean }) {
  return (
    <>
      <span className="btn-spin" aria-hidden="true" /> {slow ? "Still asking…" : "Asking…"}
    </>
  );
}

export interface SaveTemplateUi {
  /** The inline name row is open (null = closed). */
  name: string | null;
  setName: Dispatch<SetStateAction<string | null>>;
  busy: boolean;
  save(): void;
  /** Why it can't be saved yet ("" = it can). */
  blocked: string;
}

export function FooterActions({
  error,
  page,
  setPage,
  runMode,
  describing,
  describeSlow,
  draft,
  startRun,
  startReview,
  setUpMyself,
  startBlocked = "",
}: {
  error: string;
  page: number;
  setPage: Dispatch<SetStateAction<number>>;
  runMode: boolean;
  describing: boolean;
  describeSlow: boolean;
  draft: RunDraft;
  startRun(): Promise<void>;
  /** Page 1's Start for one session (DescribeSection's startReview): the
   * one known project the sentence names starts now, or the agent reads the
   * sentence and the form opens for review. */
  startReview(): void;
  /** To the form, carrying what was typed as the Task. */
  setUpMyself(): void;
  /** Why the form's Start can't go yet ("" = it can): the folder named
   * doesn't exist. Said on the button's tooltip; the red line under the
   * folder says it on screen. Page 1 names no folder, so it is not read
   * there. */
  startBlocked?: string;
}) {
  return (
    <>
      <div className="modal-actions nf-actions">
        {/* Announced when it lands: it is why Start did nothing. */}
        <p id="new-error" className="error" role="alert">{error}</p>
        {page === 1 ? (
          <>
            {/* ONE primary. "Set it up myself" (the full form, nothing read,
                the Folder field first) is quiet and far left; Start (accent,
                ↵ — what Enter does) starts it now in the ONE known project
                the sentence names, or else has the agent read the sentence,
                pick the folder, name and options, and open the form for
                review: then nothing starts until Start is pressed there. */}
            <button
              type="button"
              id="new-describe-skip"
              className="btn btn-ghost nf-quiet"
              data-tour="new-more"
              title="The full form — folder, agent, task, name and how far it goes — with what you typed as the task"
              onClick={setUpMyself}
            >
              Set it up myself
            </button>
            {/* A list (Intake's "Start together…") starts its rows now, as
                chosen above; one session goes to the review first. */}
            <button
              className="btn btn-primary"
              type="button"
              id="new-describe-start"
              data-tour="new-start"
              disabled={draft.starting || describing}
              aria-busy={describing || draft.starting || undefined}
              title={
                runMode
                  ? "Start them now. MindFlock queues the rest and ships each one as chosen above, and the bell shows anything that needs you."
                  : "Name a project you've worked in and it starts there now, on a new branch; otherwise your agent picks the folder, name and options and you check them first (Enter)"
              }
              onClick={runMode ? () => void startRun() : startReview}
            >
              {describing ? (
                <Reading slow={describeSlow} />
              ) : draft.starting ? (
                "Starting…"
              ) : draft.listMode && draft.count >= 2 ? (
                startLabel(draft.count)
              ) : (
                <>
                  {START_LABEL}{" "}
                  <span className="nf-key" aria-hidden="true">
                    ↵
                  </span>
                </>
              )}
            </button>
          </>
        ) : (
          <>
            {/* Back, not Cancel: page 1 still holds the sentence (and its
                Clear), and a start that has not happened yet is not
                something to undo. */}
            <button type="button" id="new-back" className="btn btn-ghost nf-quiet" onClick={() => setPage(1)}>
              ← Back
            </button>
            <button
              className="btn btn-primary"
              type="submit"
              id="new-create"
              data-tour="new-start"
              disabled={draft.starting || describing || !!startBlocked}
              aria-busy={draft.starting || undefined}
              title={describing ? "Waiting for the agent to fill in the details" : startBlocked || "Start it now (Enter)"}
            >
              {draft.starting ? (
                "Starting…"
              ) : (
                <>
                  {START_LABEL}{" "}
                  <span className="nf-key" aria-hidden="true">
                    ↵
                  </span>
                </>
              )}
            </button>
          </>
        )}
      </div>
    </>
  );
}

/** More options → "Save as template…": the button, and the inline name row
 * it opens. Saves the WHOLE form — folder, agent, works in, task, Fast-track. */
export function SaveTemplateRow({ saveTpl }: { saveTpl: SaveTemplateUi }) {
  return (
    <div className="nf-save-tpl-wrap">
      {saveTpl.name === null ? (
        <button
          type="button"
          id="new-save-tpl"
          className="linklike"
          aria-expanded={false}
          title="Save this whole setup — folder, agent, where it works, task and how far it goes — to start again in one click or on a schedule"
          onClick={() => saveTpl.setName("")}
        >
          Save as template…
        </button>
      ) : (
        /* Inline, not a prompt(): Electron has no window.prompt. */
        <div className="nf-save-tpl" id="new-save-tpl-row" role="group" aria-label="Save as template">
          <input
            id="new-save-tpl-name"
            type="text"
            autoFocus
            autoComplete="off"
            spellCheck={false}
            placeholder="Template name, e.g. nightly-deps"
            aria-label="Template name"
            value={saveTpl.name}
            onChange={(e) => saveTpl.setName(e.target.value)}
            onKeyDown={(e) => {
              // Kept to this row: Enter must not submit the form (that
              // starts the session) and Escape must not close the dialog.
              e.stopPropagation();
              if (e.key === "Enter") {
                e.preventDefault();
                if (!saveTpl.blocked && !saveTpl.busy) saveTpl.save();
              } else if (e.key === "Escape") {
                e.preventDefault();
                saveTpl.setName(null);
              }
            }}
          />
          <button type="button" className="btn btn-secondary btn-sm" onClick={() => saveTpl.setName(null)}>
            Cancel
          </button>
          <button
            type="button"
            id="new-save-tpl-save"
            className="btn btn-primary btn-sm"
            disabled={!!saveTpl.blocked || saveTpl.busy}
            onClick={saveTpl.save}
          >
            {saveTpl.busy ? "Saving…" : "Save"}
          </button>
          <span className="muted nf-save-tpl-hint">
            {saveTpl.blocked ||
              "Saves the folder, agent, where it works, task and how far it goes. Run it from Templates, now or on a schedule."}
          </span>
        </div>
      )}
    </div>
  );
}
