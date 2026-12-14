/** The New form's "Where" row: General (no repo — "Ask or do anything on this
 * computer") and the repo MindFlock guessed from the task, each with its few
 * words of why (lib/placeGuess, POST /api/repo-guess). The guess is
 * pre-selected while the person has not picked a place; a click on any chip
 * is their pick and the guess stops moving the form. */

import { GENERAL_SAYS, placeChips, selectedChip, type PlaceChip, type PlaceGuess } from "../../../lib/placeGuess";

export function WhereRow({
  guess,
  general,
  folder,
  guessing,
  onPick,
}: {
  guess: PlaceGuess | null;
  general: boolean;
  folder: string;
  guessing: boolean;
  onPick(chip: PlaceChip): void;
}) {
  const chips = placeChips(guess);
  const sel = selectedChip(chips, general, folder);
  return (
    <div id="new-where-row" className="rt-row rt-row-top nf-where">
      <span className="rt-label">Where</span>
      <div className="rt-ctl nf-where-chips" role="radiogroup" aria-label="Where the session runs">
        {chips.map((c) => {
          const on = sel === c;
          return (
            <button
              key={c.kind + ":" + c.path}
              type="button"
              role="radio"
              aria-checked={on}
              className={"nt-chip nf-where-chip" + (on ? " active" : "") + (c.guessed ? " guessed" : "")}
              data-kind={c.kind}
              title={c.kind === "general" ? GENERAL_SAYS + " — no repo, a folder of its own" : c.path}
              onClick={() => onPick(c)}
            >
              <span className="nf-where-name">{c.label}</span>
              {c.why && <span className="nf-where-why">{c.why}</span>}
            </button>
          );
        })}
        {guessing && (
          <span className="nf-where-wait muted" aria-live="polite">
            guessing…
          </span>
        )}
      </div>
    </div>
  );
}

/** What stands in for the Folder field while General is picked. */
export function GeneralPlace({ onChange }: { onChange(): void }) {
  return (
    <div id="new-general-place" className="nf-general-place">
      <span className="nf-general-title">General</span>
      <span className="nf-general-says">
        {GENERAL_SAYS}. No repo, no branch — it works in a folder of its own, and you can move it to a repo later.
      </span>
      <button type="button" className="linkish" id="new-general-change" onClick={onChange}>
        Pick a folder instead
      </button>
    </div>
  );
}
