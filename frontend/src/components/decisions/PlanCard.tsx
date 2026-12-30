/** The plan on a plan card (kind `plan_prompt`, lib/planPrompt): what the
 * agent will do if you say yes, readable — headings, lists, code — inside
 * the card. A long plan scrolls inside its block; "Show all" lets it grow to
 * its full length. One line under it says where it came from when that
 * matters (read off the agent's screen, or only its start), and when the
 * plan could not be read at all the block says so plainly and offers to
 * open the session: it never pretends.
 *
 * Built as React elements from the plan's text (never innerHTML), so an
 * agent's words can't become markup.
 *
 *   <PlanBlock plan={…} />              the full card (stack, a session's page)
 *   <PlanBlock plan={…} size="corner"/> the corner card and the tile's compact card */

import { useEffect, useState, type ReactNode } from "react";
import type { DialogPlan } from "../../api/types";
import { planBlocks, planLineCount, planNote, planSpans, type PlanBlock as Block } from "../../lib/planPrompt";
import { planSizeLine } from "../../lib/planSize";
import { btnClass } from "../ui/Button";
import { Icon } from "../../icons";
import "./PlanCard.css";

/** Lines past which the block scrolls and offers "Show all". */
export const PLAN_FOLD_LINES = { full: 14, corner: 6 } as const;

function spans(text: string): ReactNode[] {
  return planSpans(text).map((s, i) => (s.kind === "code" ? <code key={i}>{s.text}</code> : s.kind === "b" ? <b key={i}>{s.text}</b> : <span key={i}>{s.text}</span>));
}

function blockEl(b: Block, i: number): ReactNode {
  switch (b.kind) {
    case "h":
      return (
        <div key={i} className={"plan-h plan-h" + Math.min(b.level, 3)} role="heading" aria-level={Math.min(6, b.level + 2)}>
          {spans(b.text)}
        </div>
      );
    case "li":
      return (
        <div key={i} className="plan-li" style={{ paddingLeft: 4 + b.depth * 16 }}>
          <span className="plan-mark">{b.mark}</span>
          <span>{spans(b.text)}</span>
        </div>
      );
    case "code":
      return (
        <pre key={i} className="plan-code">
          <code>{b.text}</code>
        </pre>
      );
    case "p":
      return (
        <p key={i} className="plan-p">
          {spans(b.text)}
        </p>
      );
    default:
      return <div key={i} className="plan-gap" />;
  }
}

/** A plan's text drawn from its Markdown (headings, lists, code, bold),
 * with no frame of its own: the answer block's plan box holds it. */
export function PlanText({ text }: { text: string }) {
  return <div className="plan-body">{planBlocks(text).map(blockEl)}</div>;
}

export function PlanBlock({ plan, size = "full", onOpen }: { plan: DialogPlan | null | undefined; size?: "full" | "corner"; onOpen?: () => void }) {
  const [all, setAll] = useState(false);
  useEffect(() => setAll(false), [plan?.text]);
  const note = planNote(plan);
  if (!plan || !plan.found) {
    return (
      <div className="plan-block plan-missing" data-size={size} role="note">
        <Icon name="k-plan" size={16} className="plan-icon" />
        <span>{note}</span>
        {onOpen && (
          <button type="button" className={btnClass("secondary", "sm")} onClick={onOpen}>
            Open the session
          </button>
        )}
      </div>
    );
  }
  const lines = planLineCount(plan.text);
  const long = lines > PLAN_FOLD_LINES[size];
  // How big it is, above a long plan, from its own text; none when it can't
  // be counted (lib/planSize).
  const sizeLine = long ? planSizeLine(plan.text) : "";
  return (
    <section className="plan-block" data-size={size} data-all={all ? "true" : undefined} aria-label="The plan">
      {sizeLine && <p className="plan-size">{sizeLine}</p>}
      <div className="plan-body" tabIndex={long && !all ? 0 : undefined}>
        {planBlocks(plan.text).map(blockEl)}
      </div>
      {(long || note) && (
        <div className="plan-foot">
          {note && <span className="plan-note">{note}</span>}
          <span className="plan-sp" />
          {note && plan.cut && onOpen && (
            <button type="button" className={btnClass("quiet", "sm")} onClick={onOpen}>
              Open the session
            </button>
          )}
          {long && (
            <button type="button" className={btnClass("quiet", "sm") + " plan-all"} aria-expanded={all} onClick={() => setAll((v) => !v)}>
              {all ? "Show less" : "Show all " + lines + " lines"}
            </button>
          )}
        </div>
      )}
    </section>
  );
}
