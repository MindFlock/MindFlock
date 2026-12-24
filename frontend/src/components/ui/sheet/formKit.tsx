/** The form kit's part of the ui sheet (sheet.html → uiSheet.tsx): every
 * control of T-007 on the real tokens. A dev page section, not bundled.
 *
 *   ?open=picker&q=cod   the agent Picker opened, with "cod" typed
 *   ?open=more           the route ChipPicker's More list opened
 *   #sessions-env        lands on a row inside the Sessions card's fold */
import { useEffect, useState } from "react";
import { AGENT_NAMES } from "../../../lib/agentNames";
import { AgentLogo } from "../AgentLogo";
import { Button } from "../Button";
import { Card } from "../Card";
import { Chip } from "../Chip";
import { ChipPicker } from "../ChipPicker";
import { Empty } from "../Empty";
import { Field } from "../Field";
import { Kbd } from "../Kbd";
import { Picker, type PickerItem } from "../Picker";
import { Row } from "../Row";
import { Segment } from "../Segment";
import { Switch } from "../Switch";

const INSTALLED = ["claude", "codex", "gemini", "opencode", "aider", "goose"];
const SIGNED: Record<string, string> = { claude: "Signed in", codex: "Signed in", gemini: "Sign in", opencode: "Signed in" };

const agent = (id: string, detail?: string): PickerItem => ({
  id,
  label: AGENT_NAMES[id],
  logo: <AgentLogo agent={id} size={16} />,
  detail,
  keywords: [id],
});

const AGENTS_IN = INSTALLED.map((id) => agent(id, SIGNED[id] ?? "Installed"));
const AGENTS_OUT = Object.keys(AGENT_NAMES)
  .filter((id) => !INSTALLED.includes(id))
  .map((id) => agent(id));

const ROUTE_CHIPS: PickerItem[] = [
  { id: "none", label: "Just the agent" },
  { id: "ship", label: "Ship it", icon: "route" },
  { id: "ticket", label: "Ticket to merge", icon: "route" },
  { id: "review", label: "Review first", icon: "route" },
];
const ROUTE_MORE: PickerItem[] = [
  { id: "commit", label: "Commit", icon: "commit", detail: "1 stop" },
  { id: "push", label: "Push", icon: "push", detail: "1 stop" },
  { id: "pr", label: "Open a PR", icon: "pr", detail: "1 stop" },
  { id: "merge", label: "Merge when green", icon: "merge", detail: "1 stop" },
  { id: "bug", label: "Fix a bug", icon: "route", detail: "4 stops" },
  { id: "nightly", label: "Nightly tests", icon: "route", detail: "3 stops", disabled: "needs a schedule" },
];
const PREVIEW: Record<string, string> = {
  none: "The agent works; nothing happens after it is done",
  ship: "5 stops · asks you once, at green CI",
  ticket: "6 stops · asks you at the plan and at the PR",
  review: "3 stops · asks you before it pushes",
};

/** Types into the focused input the way React hears it. */
function typeInto(text: string) {
  const el = document.activeElement as HTMLInputElement | null;
  if (!el || el.tagName !== "INPUT") return;
  const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value")!.set!;
  set.call(el, text);
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

export function FormKit({ open, query }: { open: string; query: string }) {
  const [said, setSaid] = useState("");
  const say = (s: string) => setSaid(s);
  const [density, setDensity] = useState<"comfortable" | "compact">(document.documentElement.dataset.density === "compact" ? "compact" : "comfortable");
  const [sleep, setSleep] = useState(true);
  const [sound, setSound] = useState(false);
  const [prefix, setPrefix] = useState("feat/");
  const [minutes, setMinutes] = useState("60");
  const [env, setEnv] = useState("");
  const [find, setFind] = useState("");
  const [agentId, setAgentId] = useState<string | null>("claude");
  const [route, setRoute] = useState<string | null>("ship");
  const [ownMore, setOwnMore] = useState(false);
  const [tags, setTags] = useState(["acme-api", "web", "infra"]);

  useEffect(() => {
    const at = (sel: string) => document.querySelector<HTMLElement>(sel);
    if (open === "picker") {
      setTimeout(() => {
        at("#agent-picker")?.click();
        if (query) setTimeout(() => typeInto(query), 80);
      }, 80);
    } else if (open === "more") {
      setTimeout(() => at("#route-picker .ui-cpick-chips > button")?.click(), 80);
    }
  }, []);

  const changeDensity = (d: "comfortable" | "compact") => {
    setDensity(d);
    if (d === "compact") document.documentElement.dataset.density = "compact";
    else delete document.documentElement.dataset.density;
  };

  return (
    <>
      <section>
        <h2>Buttons</h2>
        <div className="row">
          <Button variant="primary" size="sm">
            Start
          </Button>
          <Button variant="secondary" size="sm">
            Skip
          </Button>
          <Button variant="quiet" size="sm">
            Set up…
          </Button>
          <Button variant="danger" size="sm">
            Delete
          </Button>
          <span className="said">24</span>
        </div>
        <div className="row" style={{ marginTop: 8 }}>
          <Button variant="primary" icon="check" kbd="Enter">
            Start
          </Button>
          <Button variant="secondary" icon="copy">
            Copy key
          </Button>
          <Button variant="quiet">More options</Button>
          <Button variant="danger">Close session</Button>
          <Button variant="secondary" disabled>
            Not yet
          </Button>
          <Button variant="quiet" icon="more" aria-label="More actions" />
          <span className="said">28</span>
        </div>
        <div className="row" style={{ marginTop: 8 }}>
          <Button variant="primary" size="lg" icon="plus">
            New session
          </Button>
          <Button variant="secondary" size="lg">
            Join your flock…
          </Button>
          <Button variant="quiet" size="lg">
            Not now
          </Button>
          <span className="said">36</span>
        </div>
      </section>

      <section>
        <h2>Segment · Switch · Chip · Kbd</h2>
        <div className="row">
          <Segment
            label="Density"
            value={density}
            onChange={changeDensity}
            options={[
              { value: "comfortable", label: "Comfortable" },
              { value: "compact", label: "Compact" },
            ]}
          />
          <Segment
            label="Mode"
            value="dark"
            onChange={() => {}}
            options={[
              { value: "light", label: "Light" },
              { value: "dark", label: "Dark" },
              { value: "system", label: "System", disabled: "not on this computer" },
            ]}
          />
          <Switch label="Sound" checked={sound} onChange={setSound} />
          <Switch label="Sleep idle sessions" checked={sleep} onChange={setSleep} />
          <Switch label="Off and dimmed" checked={false} onChange={() => {}} disabled />
        </div>
        <div className="row" style={{ marginTop: 8 }}>
          <Chip>acme-api</Chip>
          <Chip icon="branch">feat/password-reset</Chip>
          <Chip lead={<AgentLogo agent="codex" size={12} />}>Codex</Chip>
          <Chip selected onClick={() => say("Picked: Ship it")} icon="route">
            Ship it
          </Chip>
          <Chip onClick={() => say("Picked: Review first")} n={2}>
            Review first
          </Chip>
          <Chip outline>This browser</Chip>
          <Chip outline strong>
            changed
          </Chip>
          <Chip outline>Beta</Chip>
          {tags.map((t) => (
            <Chip key={t} onRemove={() => setTags(tags.filter((x) => x !== t))} removeLabel={`Remove ${t}`}>
              {t}
            </Chip>
          ))}
          <Kbd>Enter</Kbd>
          <Kbd keys={["⌘", "K"]} label="Command K" />
          <Kbd>↑ ↓</Kbd>
          <Kbd>Esc</Kbd>
        </div>
        <span className="said" role="status" aria-live="polite">
          {said}
        </span>
      </section>

      <section>
        <h2>Field</h2>
        <div className="row">
          <Field label="Find" icon="search" value={find} onChange={setFind} placeholder="Find a session" end={<Kbd>/</Kbd>} />
          <Field label="Branch prefix" value={prefix} onChange={setPrefix} />
          <Field label="Port" value="99999" onChange={() => {}} invalid />
          <Field label="Locked" value="Set by environment" onChange={() => {}} disabled />
        </div>
      </section>

      <section>
        <h2>Card · Row · More options</h2>
        <p className="said">
          A test link: <a href="#sessions-env">Environment for new sessions</a> (inside the fold below) · and{" "}
          <a href="#sessions-sleep">Sleep idle sessions</a> (outside it)
        </p>
        <div style={{ maxWidth: 720 }}>
          <Card
            title="Sessions"
            sub="How sessions start, sleep and wake"
            action={
              <Button size="sm" variant="quiet" icon="plus">
                Add
              </Button>
            }
            more={{
              count: 2,
              summary: "Start command, environment",
              children: (
                <>
                  <Row id="sessions-start" label="Start command" help="Runs in the workspace before the agent starts">
                    <Field value="" onChange={() => {}} placeholder="npm install" />
                  </Row>
                  <Row id="sessions-env" label="Environment for new sessions" help="KEY=value pairs, one per line" chips={["This computer"]}>
                    <Field value={env} onChange={setEnv} placeholder="NODE_ENV=development" />
                  </Row>
                </>
              ),
            }}
          >
            <Row id="sessions-sleep" label="Sleep idle sessions" help="Frees memory when a session has nothing to do">
              <Switch checked={sleep} onChange={setSleep} />
            </Row>
            <Row label="Sleep after" help="Minutes with no output" default="60 min" chips={[<Chip key="c" outline strong>changed</Chip>]}>
              <Field value={minutes} onChange={setMinutes} inputMode="numeric" end="min" />
            </Row>
            <Row label="Default agent" help="What + New starts with">
              <Picker
                id="agent-picker"
                label="Agent"
                items={AGENTS_IN}
                unusable={{ label: "Not installed", items: AGENTS_OUT, detail: "Install…", onPick: (it) => say("Install " + it.label) }}
                footer={{ label: "Add your own agent…", icon: "plus", onSelect: () => say("Add your own agent") }}
                value={agentId}
                onChange={(id) => {
                  setAgentId(id);
                  say("Picked: " + AGENT_NAMES[id]);
                }}
                numbered
                searchPlaceholder="Find an agent…"
              />
            </Row>
            <Row label="Density" help="Compact fits more rows on small screens" chips={["This browser"]}>
              <Segment
                value={density}
                onChange={changeDensity}
                options={[
                  { value: "comfortable", label: "Comfortable" },
                  { value: "compact", label: "Compact" },
                ]}
              />
            </Row>
            <Row label="Close a session" help="The branch and its commits stay on disk">
              <Button size="sm" variant="secondary">
                Close…
              </Button>
            </Row>
          </Card>

          <Card title="Route" sub="What happens after the agent is done" moreOpen={ownMore} onMoreOpenChange={setOwnMore} more={{ summary: "Held open from outside", children: <Row label="Scheduled routes" help="Run on a timer" /> }}>
            <Row label="Route" help="Ship it is acme-api's default" />
            <div id="route-picker" style={{ padding: "var(--s3)" }}>
              <ChipPicker
                label="Route"
                chips={ROUTE_CHIPS}
                more={ROUTE_MORE}
                footer={{ label: "New route…", icon: "plus", onSelect: () => say("New route") }}
                value={route}
                onChange={(id) => {
                  setRoute(id);
                  say("Route: " + id);
                }}
                searchPlaceholder="Find a route…"
                preview={route ? (PREVIEW[route] ?? "A route from More") : undefined}
              />
            </div>
          </Card>
          <div className="row" style={{ marginTop: 8 }}>
            <Button size="sm" variant="quiet" onClick={() => setOwnMore(!ownMore)}>
              {ownMore ? "Fold" : "Open"} the Route card's More options from outside
            </Button>
          </div>
        </div>
      </section>

      <section>
        <h2>Empty</h2>
        <div className="row" style={{ alignItems: "stretch" }}>
          <div className="target" style={{ height: "auto", flex: 1 }}>
            <Empty flock title="Nothing needs you" line="When an agent asks, it shows up here." />
          </div>
          <div className="target" style={{ height: "auto", flex: 1 }}>
            <Empty icon="search" title="No settings match “zzz”" line="Try fewer letters." action={{ label: "Clear the search", onClick: () => say("Cleared") }} />
          </div>
        </div>
      </section>
    </>
  );
}
