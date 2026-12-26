/** Settings › <project> › When you say it looks good (SPEC §9.3, T-177):
 * how far the one button on a check card carries this project's work.
 *
 *   Mark it reviewed · Commit · Commit, push · Commit, push, open PR
 *   (default) · Commit, push, open PR, merge when green
 *
 * The rule lives on the server (GET /api/carry?project=, PUT
 * /api/carry/rules, backend core.carry), the same code that carries the
 * work out, so the card's button and this page say the same words. A pick on
 * a card changes that card only; this changes the project's rule.
 *
 * Updating from 0.24 keeps what Looks good did before ("as far as each
 * session's own route goes") until a rule is picked here; a "goes as far
 * as" the person saved for this project in 0.24 is offered, never applied
 * by itself (nobody's reach grows by updating). */

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../../api/client";
import { ONE_LIST_KEY } from "../../../lib/oneList";
import { toast } from "../../../lib/toast";
import { queryClient } from "../../../state/queries";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Menu, useMenuTrigger, type MenuEntry } from "../../ui/Menu";
import { Row } from "../../ui/Row";

export interface CarryRule {
  project: string;
  name: string;
  far: string;
  words: string;
  source: "project" | "default" | "before" | string;
  saved_before?: Array<{ what: string; far: string; words: string }>;
}

export interface CarryInfo {
  seed: string;
  options: Array<{ id: string; label: string }>;
  default: string;
  before: string;
  project?: CarryRule;
}

const carryKey = (project: string) => ["carry", project] as const;

/** The option's words with its first letter up ("Commit, push, open PR"). */
export function optionWords(label: string): string {
  return label ? label[0].toUpperCase() + label.slice(1) : label;
}

/** What the row says the button does now. Pure. */
export function ruleValue(info: Pick<CarryInfo, "options" | "default" | "before">, rule: Pick<CarryRule, "far" | "source"> | undefined): string {
  if (!rule) return "";
  if (rule.source === "before") return optionWords(info.before);
  const o = info.options.find((x) => x.id === rule.far);
  const words = optionWords(o?.label || rule.far);
  return rule.source === "default" ? words + " (default)" : words;
}

/** The menu: the five ends, the default marked, the one in use checked;
 * "Back to the default" once a rule is set. Pure. */
export function ruleMenu(info: CarryInfo, rule: CarryRule | undefined, pick: (far: string | null) => void): MenuEntry[] {
  const out: MenuEntry[] = info.options.map((o) => ({
    id: "rule-" + (o.id || "reviewed"),
    label: optionWords(o.label) + (o.id === info.default ? " (default)" : ""),
    checked: rule?.source === "project" ? rule.far === o.id : false,
    onSelect: () => pick(o.id),
  }));
  if (rule?.source === "project") out.push({ kind: "group" }, { id: "rule-default", label: "Back to the default", icon: "undo", onSelect: () => pick(null) });
  return out;
}

/** The card (see the header). `project`: the project's key, as the
 * project page names it. */
export function LooksGoodCard({ project }: { project: string }) {
  const q = useQuery({
    queryKey: carryKey(project),
    queryFn: () => api<CarryInfo>("/api/carry?project=" + encodeURIComponent(project)),
    staleTime: 10_000,
  });
  const m = useMenuTrigger();
  const [busy, setBusy] = useState(false);
  const info = q.data;
  const rule = info?.project;
  const pick = (far: string | null) => {
    if (busy) return;
    setBusy(true);
    api<{ ok?: boolean; rule?: CarryRule }>("/api/carry/rules", { method: "PUT", json: { project, far } })
      .then(
        () => {
          void queryClient.invalidateQueries({ queryKey: carryKey(project) });
          // The cards' buttons say the new words before they can be pressed.
          void queryClient.invalidateQueries({ queryKey: ONE_LIST_KEY });
        },
        (e) => toast("Couldn't change it: " + ((e as Error)?.message || "try again"), { error: true })
      )
      .finally(() => setBusy(false));
  };
  const offers = (rule?.saved_before || []).filter((o) => !(rule?.source === "project" && o.far === rule.far));
  return (
    <Card title="When you say it looks good" id="project-looks-good">
      {!info ? (
        <Row label={q.isError ? "Couldn't read this project's rule." : "Reading this project's rule…"} />
      ) : (
        <>
          <Row
            id="project-carry"
            label="Carry the work this far"
            help="One button on the check card does all of it. A pick on the card changes it for that card only."
            chips={rule?.source === "project" ? ["Project: " + (rule.name || project)] : undefined}
          >
            <Button size="sm" variant="secondary" icon="chev-d" disabled={busy} {...m.triggerProps} aria-label={"Carry the work this far: " + ruleValue(info, rule)}>
              {ruleValue(info, rule)}
            </Button>
            {m.open ? <Menu {...m.menuProps} label="Carry the work this far" entries={ruleMenu(info, rule, pick)} /> : null}
          </Row>
          {offers.map((o) => (
            <Row key={o.what + o.far} label={"In 0.24 you had " + o.what + " here go as far as: " + o.words} help="Kept as it was. Use it here too?">
              <Button size="sm" variant="quiet" disabled={busy} onClick={() => pick(o.far)}>
                Use it
              </Button>
            </Row>
          ))}
          <Row label="Ask first when a check failed" help="Always. The button then reads “Do it anyway: …” and has no key.">
            <span className="set-row-value">Always</span>
          </Row>
        </>
      )}
    </Card>
  );
}
