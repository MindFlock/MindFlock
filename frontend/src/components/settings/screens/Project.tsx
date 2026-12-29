/** A project's page (SPEC §9.3 PROJECTS, T-068): one page per repo, for what
 * it sets apart from your defaults. `#settings/projects/<owner/name>`.
 *
 *   When you say it looks good
 *                   how far the button on a check card carries this
 *                   project's work (T-177, project/LooksGoodCard.tsx), first
 *   Branches        where new sessions start from, and this repo's base and
 *                   PR branch over the defaults (`repository.repo_branches`)
 *   Default route   the route New picks for a session in this repo
 *                   (`repository.repo_routes`; New reads it through
 *                   /api/repos/project, lib/projectRoute)
 *   Agent           the agent PR reviews and issues from this repo start with
 *                   (`github.repo_settings` / `issue_repo_settings` `agent`)
 *   Incoming        this repo's PR and issue fields (minimum age, whose to
 *                   skip, how far, the route), edited in Incoming
 *   Verify          whether its merged work is checked, and its own Verify
 *                   settings (`repository.verify_repos`, `verify_repo_settings`)
 *   Worktree setup  commands and files a new copy of the repo gets, and how
 *                   it installs dependencies (`repository.worktree_setup`):
 *                   settings.json by hand only until 1.0, a card here now.
 *
 * Every value a row shows is this repo's own when it has one (chip
 * "Project: <name>"), else your default's, said as such. The nav's "N
 * overrides" is {@link projectOverrides}' count. */

import { useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import type { RepoBaseRow } from "../../../lib/repoBranches";
import { LooksGoodCard } from "../project/LooksGoodCard";
import { normalizeRepo, usedLine, usedNote } from "../../../lib/repoBranches";
import { useFlightPlans } from "../../../state/queries";
import { useUi } from "../../../state/store";
import { Button } from "../../ui/Button";
import { Card } from "../../ui/Card";
import { Field } from "../../ui/Field";
import { Picker } from "../../ui/Picker";
import { Row, RowExtrasContext, type RowExtras } from "../../ui/Row";
import { CHANGED_CHIP } from "../kit/ScopeChip";
import { Segment } from "../../ui/Segment";
import { repoName, useKnownRepos } from "../SettingsNav";
import { useSettings } from "../useSettings";
import { queryClient } from "../../../state/queries";
import { errMsg } from "../../../lib/format";
import { answerLine, defaultAnswer, PRODUCTION_WORDS, productionQuestion, saveProduction, storedAnswer, useProjectProduction, type ProductionAnswer } from "../../../lib/workOpen";
import { ProductionForm } from "../../decisions/WorkCards";
import { openIntakeAt } from "./NewWork";
import { JUST_THE_AGENT } from "./RoutesChecks";

type Get = (group: string, field: string) => unknown;
type Obj = Record<string, unknown>;

const isObj = (v: unknown): v is Obj => !!v && typeof v === "object" && !Array.isArray(v);

/** The key `repo` has in a per-project map, matched as typed or as
 * owner/name; undefined when it has none. */
export function projectKey(map: unknown, repo: string): string | undefined {
  if (!isObj(map)) return undefined;
  if (repo in map) return repo;
  const want = normalizeRepo(repo).toLowerCase() || repo.toLowerCase();
  return Object.keys(map).find((k) => (normalizeRepo(k).toLowerCase() || k.toLowerCase()) === want);
}

/** The entry for `repo` in a per-project map, matched as typed or as
 * owner/name. */
export function projectEntry(map: unknown, repo: string): unknown {
  const k = projectKey(map, repo);
  return k === undefined || !isObj(map) ? undefined : map[k];
}

/** `map` with `repo`'s entry set to `value` (under the key it already has,
 * else the repo as named), or removed when `value` is empty. */
export function withEntry(map: unknown, repo: string, value: unknown): Obj {
  const out: Obj = isObj(map) ? { ...map } : {};
  const k = projectKey(out, repo) ?? repo;
  const empty = value === undefined || value === null || value === "" || (isObj(value) && !Object.keys(value).length);
  if (empty) delete out[k];
  else out[k] = value;
  return out;
}

/** A block with `key` set, or dropped when blank (an empty list too). */
export function withKey(block: unknown, key: string, value: unknown): Obj {
  const out: Obj = isObj(block) ? { ...block } : {};
  const blank = value === undefined || value === null || value === "" || (Array.isArray(value) && !value.length);
  if (blank) delete out[key];
  else out[key] = value;
  return out;
}

/** The words of each per-project field, by map and key. */
const FIELD_WORDS: Readonly<Record<string, Readonly<Record<string, string>>>> = {
  "repository.repo_branches": { base_branch: "Base branch", pr_base_branch: "PR base branch" },
  "repository.repo_routes": { "": "Default route" },
  "github.repo_settings": {
    agent: "Agent for PR reviews",
    base_branch: "Base branch for PR work",
    min_age_minutes: "PR minimum age",
    skip_authors: "Skip PRs from",
    depth: "How far PR work goes",
    plan: "Route for PR work",
    changes_requested: "New review rounds",
  },
  "github.issue_repo_settings": {
    agent: "Agent for issues",
    base_branch: "Base branch for issues",
    min_age_minutes: "Issue minimum age",
    skip_authors: "Skip issues from",
    depth: "How far issue work goes",
    plan: "Route for issues",
  },
  "repository.verify_repo_settings": {
    live_branch: "Live branch",
    target: "Where it checks",
    deploy_delay_minutes: "Wait after a deploy",
    prompt: "Notes for the check",
    environments: "Environments",
  },
  "repository.worktree_setup": {
    setup_commands: "Setup commands",
    copy_untracked: "Files to copy",
    dependencies: "Install dependencies",
  },
};

export interface ProjectOverride {
  /** The settings.json key of the map (`group.field`), what Copy key copies. */
  id: string;
  /** The key inside the repo's block ("" for a map of plain values). */
  key: string;
  label: string;
  value: unknown;
}

/** Everything `repo` sets apart from your defaults, one entry per field:
 * what the nav counts ("2 overrides") and the page marks. Pure. */
export function projectOverrides(get: Get, repo: string): ProjectOverride[] {
  const out: ProjectOverride[] = [];
  for (const [id, words] of Object.entries(FIELD_WORDS)) {
    const [group, field] = id.split(".");
    const entry = projectEntry(get(group, field), repo);
    if (entry === undefined || entry === null || entry === "") continue;
    if (!isObj(entry)) {
      out.push({ id, key: "", label: words[""] || field, value: entry });
      continue;
    }
    for (const [key, value] of Object.entries(entry)) {
      if (value === undefined || value === null || value === "" || (Array.isArray(value) && !value.length)) continue;
      out.push({ id, key, label: words[key] || key, value });
    }
  }
  // Verify is on for this repo by being on the list.
  const tracked = get("repository", "verify_repos");
  if (Array.isArray(tracked) && tracked.some((r) => normalizeRepo(String(r)).toLowerCase() === normalizeRepo(repo).toLowerCase()))
    out.push({ id: "repository.verify_repos", key: "", label: "Checked after it ships", value: true });
  return out;
}

/** "2 overrides", "1 override", "" for none: the nav's words for a project. */
export function overridesWords(n: number): string {
  return n ? n + (n === 1 ? " override" : " overrides") : "";
}

/** The cards of a project's page, in SPEC §9.3 order. `looks-good` is
 * T-177's ("When you say it looks good"), drawn first. */
export const PROJECT_CARDS = ["looks-good", "branches", "route", "agent", "incoming", "verify", "production", "worktree"] as const;

function chipFor(own: boolean, repo: string): string[] | undefined {
  return own ? ["Project: " + repoName(repo)] : undefined;
}

/** A value in a few words. */
function said(v: unknown): string {
  if (Array.isArray(v)) return v.length ? v.join(", ") : "None";
  if (typeof v === "boolean") return v ? "On" : "Off";
  if (isObj(v)) return Object.keys(v).length + " set";
  return v === undefined || v === null || v === "" ? "" : String(v);
}

/** A text field saved when it is left (or on Enter); blank clears it. */
function TextSetting({ value, placeholder, onSave }: { value: string; placeholder?: string; onSave(v: string): void }) {
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  return (
    <Field
      className="set-text"
      value={v}
      placeholder={placeholder}
      autoComplete="off"
      spellCheck={false}
      onChange={setV}
      onBlur={() => {
        if (v.trim() !== value) onSave(v.trim());
      }}
      onKeyDown={(e) => {
        if (e.key === "Enter") (e.target as HTMLInputElement).blur();
      }}
    />
  );
}

function BranchesCard({ repo, get, save, row, loading }: { repo: string; get: Get; save: Save; row?: RepoBaseRow; loading: boolean }) {
  const map = get("repository", "repo_branches");
  const own = projectEntry(map, repo);
  const block = isObj(own) ? own : {};
  const set = (key: string) => (v: string) => void save("repository", "repo_branches", withEntry(map, repo, withKey(block, key, v)));
  const base = String(block.base_branch || "");
  const pr = String(block.pr_base_branch || "");
  return (
    <Card title="Branches" sub={normalizeRepo(repo) && !repo.startsWith("/") ? repo : undefined} id="project-branches">
      {row ? (
        <Row id="project-base" label="New sessions start from" help={usedNote(row) || undefined}>
          <span className="set-row-value">{usedLine(row)}</span>
        </Row>
      ) : (
        <Row label={loading ? "Reading this project…" : "MindFlock has not seen this project on this computer"} />
      )}
      <Row
        id="repository.repo_branches"
        label="Base branch"
        help={base ? "This project's own, over your default" : "Blank uses your default (Projects & git)"}
        chips={chipFor(!!base, repo)}
      >
        <TextSetting value={base} placeholder="Your default" onSave={set("base_branch")} />
      </Row>
      <Row
        id="project-pr-base"
        setting="repository.repo_branches"
        label="PR base branch"
        help={pr ? "PRs from this project open against it" : "Blank uses the base branch above"}
        chips={chipFor(!!pr, repo)}
      >
        <TextSetting value={pr} placeholder={base || "Your default"} onSave={set("pr_base_branch")} />
      </Row>
    </Card>
  );
}

function RouteCard({ repo, get, save }: { repo: string; get: Get; save: Save }) {
  const plans = useFlightPlans().data;
  const map = get("repository", "repo_routes");
  const own = String(projectEntry(map, repo) ?? "");
  const yours = String(get("repository", "default_route") ?? "").trim();
  const nameOf = (id: string) =>
    !id || id === "none" ? JUST_THE_AGENT : (plans || []).find((p) => p.id === id || p.name === id)?.name || id;
  const items = [
    { id: "", label: "Your default · " + nameOf(yours) },
    { id: "none", label: JUST_THE_AGENT },
    ...(plans || []).map((p) => ({ id: p.id, label: p.name || p.id })),
  ];
  const match = (plans || []).find((p) => p.id === own || p.name === own);
  const value = own === "none" || !own ? own : match ? match.id : own;
  if (value && value !== "none" && !match && plans) items.push({ id: value, label: value + " (no longer saved)" });
  return (
    <Card title="Default route" id="project-route">
      <Row
        id="repository.repo_routes"
        label="Default route"
        help={own ? "New picks it for a session in this project" : "New picks your default here"}
        chips={chipFor(!!own, repo)}
      >
        <span data-group="repository" data-field="repo_routes">
          <Picker value={value} items={items} placeholder={items[0].label} onChange={(v) => void save("repository", "repo_routes", withEntry(map, repo, v))} />
        </span>
      </Row>
    </Card>
  );
}

/** A row showing one of this repo's Incoming fields (or that it uses your
 * default), with the door to where it is edited. */
function IncomingRow({ id, label, value, repo, tab, setting }: { id: string; label: string; value: unknown; repo: string; tab: "prs" | "issues"; setting: string }) {
  const own = said(value);
  return (
    <Row id={id} setting={setting} label={label} help={own ? "This project's own" : "Your default"} chips={chipFor(!!own, repo)}>
      <span className="set-row-value">{own || "Your default"}</span>
      <Button size="sm" variant="quiet" data-open-intake={tab} onClick={() => openIntakeAt(tab)}>
        Edit in Incoming ›
      </Button>
    </Row>
  );
}

function AgentCard({ repo, get }: { repo: string; get: Get }) {
  const pr = projectEntry(get("github", "repo_settings"), repo);
  const issue = projectEntry(get("github", "issue_repo_settings"), repo);
  return (
    <Card title="Agent" sub="Who works on what comes in from this project" id="project-agent">
      <IncomingRow id="project-pr-agent" setting="github.repo_settings" label="Agent for PR reviews" value={isObj(pr) ? pr.agent : ""} repo={repo} tab="prs" />
      <IncomingRow id="project-issue-agent" setting="github.issue_repo_settings" label="Agent for issues" value={isObj(issue) ? issue.agent : ""} repo={repo} tab="issues" />
    </Card>
  );
}

function IncomingCard({ repo, get }: { repo: string; get: Get }) {
  const rows: ReactNode[] = [];
  for (const [field, tab] of [
    ["repo_settings", "prs"],
    ["issue_repo_settings", "issues"],
  ] as const) {
    const id = "github." + field;
    const block = projectEntry(get("github", field), repo);
    if (!isObj(block)) continue;
    for (const [key, value] of Object.entries(block)) {
      if (key === "agent" || !said(value)) continue;
      rows.push(<IncomingRow key={id + key} id={"project-" + field + "-" + key} setting={id} label={FIELD_WORDS[id]?.[key] || key} value={value} repo={repo} tab={tab} />);
    }
  }
  return (
    <Card title="Incoming" sub="Pull requests and issues from this project" id="project-incoming">
      {rows.length ? (
        rows
      ) : (
        <Row id="project-incoming-defaults" setting="github.repo_settings" label="Pull requests and issues" help="Minimum age, whose to skip, how far it goes: your defaults">
          <span className="set-row-value">Your defaults</span>
          <Button size="sm" variant="quiet" data-open-intake="prs" onClick={() => openIntakeAt("prs")}>
            Edit in Incoming ›
          </Button>
        </Row>
      )}
    </Card>
  );
}

function VerifyCard({ repo, get }: { repo: string; get: Get }) {
  const tracked = get("repository", "verify_repos");
  const on = Array.isArray(tracked) && tracked.some((r) => normalizeRepo(String(r)).toLowerCase() === normalizeRepo(repo).toLowerCase());
  const block = projectEntry(get("repository", "verify_repo_settings"), repo);
  const own = isObj(block) ? Object.entries(block).filter(([, v]) => said(v)) : [];
  const open = () => useUi.getState().openDialogFor("intake");
  return (
    <Card title="Verify" sub="Whether merged work is checked, and how" id="project-verify">
      <Row id="project-verify-on" setting="repository.verify_repos" label="Checked after it ships" help={on ? "Merged work in this project gets a check" : "This project is not on the list"} chips={chipFor(on, repo)}>
        <span className="set-row-value">{on ? "On" : "Off"}</span>
        <Button size="sm" variant="quiet" onClick={open}>
          Edit in Incoming ›
        </Button>
      </Row>
      {own.map(([key, value]) => (
        <Row key={key} id={"project-verify-" + key} setting="repository.verify_repo_settings" label={FIELD_WORDS["repository.verify_repo_settings"][key] || key} help="This project's own" chips={chipFor(true, repo)}>
          <span className="set-row-value">{key === "environments" && Array.isArray(value) ? value.length + " set" : said(value)}</span>
        </Row>
      ))}
    </Card>
  );
}

const LOCAL_PATH = /^(\/|~|[A-Za-z]:[\\/])/;
const folderName = (path: string) => path.replace(/[\\/]+$/, "").split(/[\\/]/).pop() || path;

/** The project's key as the server stores it (backend core/work_open
 * project_key: the GitHub owner/name, lowercased, else the folder's name).
 * A local folder is named by its folder here: its origin is not known on
 * this page (productionEntry finds an owner/name entry for it). Pure. */
export function projectSlug(repo: string): string {
  const r = repo.trim();
  if (LOCAL_PATH.test(r)) return folderName(r).toLowerCase();
  return (normalizeRepo(r) || r).toLowerCase();
}

/** The stored Verify block that holds the project's answer, and its key: the
 * entry under its own key, else, for a local folder, the owner/name entry of
 * a repo of the same name (a checkout of a GitHub repo). Pure. */
export function productionEntry(map: unknown, repo: string): { key: string; block: unknown } | null {
  if (!map || typeof map !== "object") return null;
  const m = map as Record<string, unknown>;
  const slug = projectSlug(repo);
  const keys = Object.keys(m);
  const own = keys.find((k) => k.trim().toLowerCase() === slug);
  if (own) return { key: own, block: m[own] };
  if (!LOCAL_PATH.test(repo.trim())) return null;
  const same = keys.find((k) => normalizeRepo(k) && normalizeRepo(k).split("/")[1].toLowerCase() === slug);
  return same ? { key: same, block: m[same] } : null;
}

/** Where the project runs once it's merged (wave 1.28): the same answer the
 * Needs you card "Where does it run once it's merged?" asks for, shown and
 * changed here (lib/workOpen; PUT /api/projects/production). */
function ProductionCard({ repo, get }: { repo: string; get: Get }) {
  // The key is the server's (GET /api/projects/production?repo=): never
  // worked out here. Only a server without that read falls back to the
  // stored map, looked up the server's way (projectSlug).
  const server = useProjectProduction(repo);
  const entry = server.missing ? productionEntry(get("repository", "verify_repo_settings"), repo) : null;
  const slug = server.data ? server.data.slug : entry ? entry.key.trim().toLowerCase() : server.missing ? projectSlug(repo) : "";
  const stored = server.data ? server.data.answer : storedAnswer(slug, entry?.block);
  const suggest = server.data?.suggest || null;
  const [editing, setEditing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const save = async (a: ProductionAnswer) => {
    setBusy(true);
    setSaid("");
    try {
      await saveProduction(a, repo);
      await queryClient.invalidateQueries({ queryKey: ["settings"] });
      setEditing(false);
      setSaid("Saved");
    } catch (e) {
      setSaid("Couldn't save it: " + errMsg(e));
      throw e;
    } finally {
      setBusy(false);
    }
  };
  const name = repoName(repo);
  return (
    <Card title="Where it runs" sub={productionQuestion(name)} id="project-production">
      <Row id="project-production-answer" label="Once it's merged" help={answerLine(stored)}>
        {!editing && (
          <span className="wc-set-acts">
            <Button size="sm" variant="secondary" onClick={() => setEditing(true)} disabled={busy || !slug}>
              {stored?.kind === "runs" ? "Change..." : PRODUCTION_WORDS.runs.label}
            </Button>
            {stored?.kind !== "nothing" && (
              <Button size="sm" variant="quiet" onClick={() => void save(defaultAnswer(slug, "nothing")).catch(() => undefined)} disabled={busy || !slug}>
                {PRODUCTION_WORDS.nothing.label}
              </Button>
            )}
          </span>
        )}
      </Row>
      {editing && (
        <div className="wc-set-form">
          <ProductionForm slug={slug} project={name} initial={stored} suggest={suggest} onSave={save} onCancel={() => setEditing(false)} />
        </div>
      )}
      {said && (
        <p className="wc-set-said" role="status">
          {said}
        </p>
      )}
    </Card>
  );
}

/** A list of short strings as rows, each with Remove, and one to add. */
function ListSetting({ id, setting, label, help, items, placeholder, onSave, repo }: { id: string; setting: string; label: string; help: string; items: string[]; placeholder: string; onSave(v: string[]): void; repo: string }) {
  const [draft, setDraft] = useState("");
  const add = () => {
    const v = draft.trim();
    if (!v) return;
    onSave([...items, v]);
    setDraft("");
  };
  return (
    <>
      <Row id={id} setting={setting} label={label} help={help} chips={chipFor(items.length > 0, repo)}>
        <Field
          className="set-text"
          value={draft}
          placeholder={placeholder}
          autoComplete="off"
          spellCheck={false}
          onChange={setDraft}
          onKeyDown={(e) => {
            if (e.key === "Enter") add();
          }}
        />
        <Button size="sm" variant="quiet" onClick={add} disabled={!draft.trim()}>
          Add
        </Button>
      </Row>
      {items.map((it, i) => (
        <Row key={i + it} label={<code className="set-code">{it}</code>} className="set-list-item">
          <Button size="sm" variant="quiet" onClick={() => onSave(items.filter((_, j) => j !== i))}>
            Remove
          </Button>
        </Row>
      ))}
    </>
  );
}

const DEPENDENCIES = [
  { value: "", label: "As the repo says" },
  { value: "install", label: "Install" },
  { value: "off", label: "Don't install" },
];

function WorktreeCard({ repo, get, save }: { repo: string; get: Get; save: Save }) {
  const map = get("repository", "worktree_setup");
  const own = projectEntry(map, repo);
  const block = isObj(own) ? own : {};
  const list = (k: string) => (Array.isArray(block[k]) ? (block[k] as unknown[]).map(String) : []);
  const set = (key: string, v: unknown) => void save("repository", "worktree_setup", withEntry(map, repo, withKey(block, key, v)));
  const dep = String(block.dependencies || "");
  return (
    <Card title="Worktree setup" sub="Before the agent starts in a new copy of this repo" id="project-worktree">
      <ListSetting
        id="repository.worktree_setup"
        setting="repository.worktree_setup"
        label="Setup commands"
        help="Run in order, after the repo's own .mindflock.toml ones"
        items={list("setup_commands")}
        placeholder="e.g. make dev-db"
        onSave={(v) => set("setup_commands", v)}
        repo={repo}
      />
      <ListSetting
        id="project-worktree-copy"
        setting="repository.worktree_setup"
        label="Files to copy"
        help="Untracked files the copy gets from your checkout, like .env"
        items={list("copy_untracked")}
        placeholder="e.g. .env.local"
        onSave={(v) => set("copy_untracked", v)}
        repo={repo}
      />
      <Row id="project-worktree-deps" setting="repository.worktree_setup" label="Install dependencies" help="Auto unless this project says otherwise" chips={chipFor(!!dep && dep !== "auto", repo)}>
        <Segment value={dep === "auto" ? "" : dep} options={DEPENDENCIES} onChange={(v) => set("dependencies", v)} />
      </Row>
    </Card>
  );
}

type Save = (group: string, field: string, value: unknown) => Promise<boolean> | Promise<unknown>;

/** The page: its cards in {@link PROJECT_CARDS} order. */
export function ProjectScreen({ repo }: { repo: string }) {
  const repos = useKnownRepos(true);
  const s = useSettings();
  const get: Get = (g, f) => s.get(g, f);
  const save: Save = (g, f, v) => s.saveField(g, f, v);
  const row = (repos.data || []).find((r) => r.repo === repo);
  // A per-project map is "changed" as soon as any repo has an entry: on
  // this page the Project chip says whose a value is, so no "changed".
  const outer = useContext(RowExtrasContext);
  const extras = useMemo<RowExtras | null>(
    () =>
      outer
        ? (key, own) => {
            const e = outer(key, own);
            return e ? { ...e, chips: e.chips.filter((c) => c !== CHANGED_CHIP) } : null;
          }
        : null,
    [outer],
  );
  const cards: Record<(typeof PROJECT_CARDS)[number], ReactNode> = {
    "looks-good": <LooksGoodCard key="looks-good" project={repo} />,
    branches: <BranchesCard key="branches" repo={repo} get={get} save={save} row={row} loading={repos.isLoading} />,
    route: <RouteCard key="route" repo={repo} get={get} save={save} />,
    agent: <AgentCard key="agent" repo={repo} get={get} />,
    incoming: <IncomingCard key="incoming" repo={repo} get={get} />,
    verify: <VerifyCard key="verify" repo={repo} get={get} />,
    production: <ProductionCard key="production" repo={repo} get={get} />,
    worktree: <WorktreeCard key="worktree" repo={repo} get={get} save={save} />,
  };
  return (
    <RowExtrasContext.Provider value={extras}>
      <div className="set-project" data-project={repo}>
        {PROJECT_CARDS.map((c) => cards[c])}
      </div>
    </RowExtrasContext.Provider>
  );
}
