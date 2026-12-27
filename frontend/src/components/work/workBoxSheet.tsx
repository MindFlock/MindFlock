/** The work box's part of the ui sheet (sheet.html → uiSheet.tsx): the four
 * destinations for "fix the flaky date picker test" on fixture sessions, with
 * flaky-ci stopped at its limit until 3:40 pm. Tab and Enter work in the box;
 * nothing is sent (a dev page section, not bundled). `?open=workbox-idea`,
 * `workbox-new`, `workbox-schedule` or `workbox-limit` opens a row (or the
 * limit question) for a screenshot. */
import { useState } from "react";
import { PLANS } from "../routes/routePickerFixtures";
import { JUST_THE_AGENT } from "../routes/RoutePicker";
import { defaultSchedule, WorkBoxView, cycleDest, destRows, limitQuestion, workKey, type WorkDestinations, type WorkSession } from "./WorkBox";

const at340pm = new Date();
at340pm.setHours(15, 40, 0, 0);
if (at340pm.getTime() < Date.now()) at340pm.setDate(at340pm.getDate() + 1);

const DATA: WorkDestinations = {
  text: "fix the flaky date picker test",
  lines: 1,
  match: { title: "flaky-ci", agent: "claude", activity: "limit", limited_until: at340pm.getTime() / 1000, how: "words", why: "Matched on its task's words", confidence: "high" },
  others: [
    { title: "api-auth", agent: "codex", activity: "working" },
    { title: "csv-export", agent: "claude", activity: "idle" },
  ],
  preselect: "send",
  ask_first: false,
  idea: { auto: true, rule: "Starts by itself when Claude is under 50%" },
  agent: "claude",
  repo: { name: "acme-web", path: "/r/acme-web" },
};

const OPEN_ROW: Record<string, number> = { "workbox-new": 1, "workbox-idea": 2, "workbox-schedule": 3 };

export function WorkBoxSection({ open }: { open?: string | null }) {
  const [text, setText] = useState(DATA.text);
  const [selected, setSelected] = useState(OPEN_ROW[open ?? ""] ?? 0);
  const [picked, setPicked] = useState<WorkSession | null>(null);
  const [route, setRoute] = useState<string>(JUST_THE_AGENT);
  const [schedule, setSchedule] = useState(() => defaultSchedule());
  const [asked, setAsked] = useState<string | null>(open === "workbox-limit" ? limitQuestion(DATA.match) : null);
  const [said, setSaid] = useState("");
  const routeName = PLANS.find((p) => p.id === route)?.name;
  const rows = destRows(DATA, { picked, routeName, schedule, text });
  const run = (i: number) => {
    const q = rows[i].id === "send" ? limitQuestion(rows[i].session) : null;
    if (q) setAsked(q);
    else setSaid("Would do: " + rows[i].label);
  };
  return (
    <section id="work-box-sheet">
      <h2>Work box</h2>
      <div style={{ maxWidth: 640 }}>
        <WorkBoxView
          box={
            <textarea
              className="wb-box"
              rows={2}
              aria-label="Your task"
              value={text}
              onChange={(e) => setText(e.target.value)}
              onKeyDown={(e) => {
                const k = workKey(e.nativeEvent, !!text.trim());
                if (!k) return;
                e.preventDefault();
                if (k === "do") run(selected);
                else setSelected((s) => cycleDest(s, k === "next" ? 1 : -1));
              }}
            />
          }
          rows={rows}
          selected={selected}
          onSelect={(i) => (setSelected(i), setAsked(null))}
          onDo={run}
          others={DATA.others}
          onPick={(s) => (setPicked(s), setSelected(0))}
          agent={DATA.agent}
          project={DATA.repo?.name}
          route={route}
          onRoute={setRoute}
          plans={PLANS}
          schedule={schedule}
          onSchedule={setSchedule}
          confirm={asked ? { text: asked, yes: "Send anyway" } : null}
          onConfirm={() => (setAsked(null), setSaid("Would send to " + (rows[0].session?.title ?? "")))}
          onCancel={() => setAsked(null)}
        />
        <div className="said">{said}</div>
      </div>
    </section>
  );
}
