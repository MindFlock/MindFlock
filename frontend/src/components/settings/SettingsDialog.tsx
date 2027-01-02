/** Settings' registry: today's screens (SCREENS), the 1.0 sections that hold
 * them (SECTIONS, SPEC §9.3), and how a place in Settings is named in the URL
 * (`#settings/<section>[/<sub>]`, SPEC §9.1, §14.1). The page that draws it
 * is SettingsPage.tsx; its nav is SettingsNav.tsx.
 *
 * SCREENS are the screens as they are today, each a component under
 * screens/. Their keys are what deep links, the palette, the server's
 * Connections cards and `openSettings("<key>")` use, so they never change:
 * an old key lands on the section that holds its screen now, and the URL
 * then says the new form (`#settings/connections` → `#settings/health`,
 * `#settings/doctor` → `#settings/health/doctor`). screenKeys.ts maps the
 * older and feature-named keys onto SCREENS keys first.
 *
 * SECTIONS follow the settings registry (backend/config/settings_schema.py,
 * T-011): its ids, groups and ledes, so search and Changed from default name
 * the same places as the nav. A section shows its screens one under the
 * other; a `drill` screen is a row at the section's foot that opens on its own
 * (`#settings/health/logs`); a `bare` screen draws its own cards (ui/Card),
 * so it gets no head of its own. New work and Routes & checks draw their
 * cards from the registry (NewWork.tsx, RoutesChecks.tsx on SectionRows'
 * RegistryCard): live where a value is kept here, and a button to the place
 * that edits the rest (Incoming, the Routes page).
 *
 * Ticketing, PR review and issue handling used to be screens here. They moved
 * to the Intake dialog; their old screen keys still route: `gotoScreen(
 * "ticketing" | "repo" | "issues")` opens Intake on the matching tab
 * (LEGACY_SCREEN_TABS), which matters because the server hands those keys
 * back on Connections cards.
 *
 * Labels follow the shared glossary; the keys ("coding", "providers") never
 * change — palette/settingsSearch.ts, deep links and the server's
 * Connections rows use them. */

import type { IconName } from "../../icons";
import { isDevShell } from "../../lib/shell";
import { resolveScreenKey } from "./screenKeys";
import { General } from "./screens/General";
import { Appearance } from "./screens/Appearance";
import { Mobile } from "./screens/Mobile";
import { Voice } from "./screens/Voice";
import { VoiceWordsScreen } from "./screens/VoiceWords";
import { PronounceScreen } from "./screens/Pronounce";
import { PeerLinks } from "./screens/PeerLinks";
import { Connections } from "./screens/Connections";
import { Notifications } from "./screens/Notifications";
import { CodingCli } from "./screens/CodingCli";
import { Accounts } from "./screens/Accounts";
import { LocalModel } from "./screens/LocalModel";
import { AgentOrchestration } from "./screens/AgentOrchestration";
import { Workspace } from "./screens/Workspace";
import { Cleanup } from "./screens/Cleanup";
import { Ide } from "./screens/Ide";
import { Providers } from "./screens/Providers";
import { Security } from "./screens/Security";
import { Devices, DevicesRollout, DevicesSync } from "./screens/Devices";
import { DevicesReach } from "./screens/DevicesAnywhere";
import { DevicesSshScreen } from "./screens/DevicesSsh";
import { Doctor } from "./screens/Doctor";
import { SystemLogs } from "./screens/SystemLogs";
import { Advanced } from "./screens/Advanced";
import { Spending } from "./screens/Spending";
import { ThisComputer } from "./screens/ThisComputer";
import { Extensions } from "./screens/Extensions";
import { Experimental } from "./screens/Experimental";
import { Traffic } from "./screens/Traffic";
import { Keyboard } from "./screens/Keyboard";
import { NewWork } from "./screens/NewWork";
import { RoutesChecks } from "./screens/RoutesChecks";

export interface ScreenProps {
  active: boolean;
  /** Navigate within Settings — or, for a retired screen key, hand off to the
   * Intake dialog on the tab that replaced it. */
  gotoScreen(name: string): void;
  onOpenSysLogsPane(): void;
}

/** Today's screens, each a component under screens/. The nav draws SECTIONS
 * (below), which place these screens; a screen's key and label are what deep
 * links, the palette and the voice assistant (backend
 * voice_assistant_catalog.py, lib/assistantHost.ts) name it by. Every section
 * is always in the nav: there is no basic mode (SPEC §9.1, T-061). */
interface ScreenDef {
  key: string;
  label: string;
  /** One plain sentence under the screen's title: what the screen is for.
   * The screen's own intro (if any) follows it with the detail. */
  lede?: string;
  /** The precise name a programmer looks for, when the plain label hides it
   * (two layers, the usability study's E11: programmers wanted "GitHub &
   * trackers" and "Projects & git", non-programmers the plain names). It
   * rides the nav item's tooltip with the lede, so the label stays plain. */
  term?: string;
  el: (p: ScreenProps) => React.ReactNode;
}

export const SCREENS = [
  { key: "general", label: "General", lede: "How sessions behave day to day, and help.", el: (p) => <General {...p} /> },
  { key: "appearance", label: "Appearance", lede: "Light or dark, theme, accent, and motion.", el: (p) => <Appearance {...p} /> },
  { key: "notifications", label: "Notifications", lede: "Where alerts reach you, and which events send one.", el: (p) => <Notifications {...p} /> },
  { key: "coding", label: "Agents", lede: "The agent new sessions start with, and how many run at once.", el: (p) => <CodingCli {...p} /> },
  { key: "accounts", label: "Accounts", lede: "Run sessions under different logins or API keys, side by side.", el: (p) => <Accounts {...p} /> },
  // Per-session budget, plan-window budget, resume at a reset (SPEC §9.4):
  // under Accounts & limits since T-061 (they were in General's fold).
  { key: "spending", label: "Spending", lede: "What a session may cost, and what happens when usage comes back.", el: (p) => <Spending {...p} /> },
  { key: "providers", label: "Installed agents", lede: "Every agent MindFlock knows, and where each one runs from.", el: (p) => <Providers {...p} /> },
  { key: "localmodel", label: "Local model", lede: "Run an agent on a model on this computer: no key, nothing leaves it.", el: (p) => <LocalModel {...p} /> },
  { key: "orchestration", label: "Agent teams", lede: "Let agents see each other, send messages and start workers.", el: (p) => <AgentOrchestration {...p} /> },
  { key: "connections", label: "Connections", lede: "GitHub, your ticket tracker and your agent: what MindFlock talks to.", term: "GitHub & trackers", el: (p) => <Connections {...p} /> },
  // The two work sections (SPEC §8.6, §9.3, T-071): their own screens since
  // 1.0 (they were the registry's rows under a door card).
  { key: "newwork", label: "Tickets, ideas and schedule", lede: "Tickets, ideas, sending tasks and the schedule.", el: (p) => <NewWork {...p} /> },
  { key: "routeschecks", label: "Routes & checks", lede: "How far work goes by itself, and how it is checked.", el: (p) => <RoutesChecks {...p} /> },
  { key: "workspace", label: "Workspace", lede: "Folders, branches and shipping.", term: "Projects & git", el: (p) => <Workspace {...p} /> },
  { key: "ide", label: "Editor", lede: "The editor that opens a session's folder.", term: "IDE", el: (p) => <Ide {...p} /> },
  { key: "cleanup", label: "Disk cleanup", lede: "Free disk space: remove the copies of your projects (worktrees) that agents leave behind, only when no work would be lost.", term: "git worktrees", el: (p) => <Cleanup {...p} /> },
  // Other machines and other people. Keys stay "devices" / "mobile" / "peer"
  // (old deep links, the palette, docs) — screenKeys.ts maps the new names.
  { key: "voice", label: "Voice", lede: "Talk to your sessions and hear them answer, here and on your phone.", el: (p) => <Voice {...p} /> },
  // The shortcut editor (SPEC §9.3, T-070): the "?" sheet is read-only.
  { key: "keyboard", label: "Keyboard", lede: "Every shortcut, and your own.", el: (p) => <Keyboard {...p} /> },
  // Voice's and Your computers' drill-ins (SPEC §9.3, T-069): each opens on
  // its own page from a row at its section's foot.
  { key: "voicewords", label: "Voice words", lede: "The words that send, stop and start over, and the wake word.", el: (p) => <VoiceWordsScreen {...p} /> },
  { key: "pronounce", label: "Say it as", lede: "Words the voice gets wrong, respelled the way they should sound.", el: (p) => <PronounceScreen {...p} /> },
  { key: "devices", label: "Your computers", lede: "Your other computers: pair them, reach them, share settings.", el: (p) => <Devices {...p} /> },
  { key: "devicesync", label: "Settings sync", lede: "The same settings on every computer of yours.", el: (p) => <DevicesSync {...p} /> },
  { key: "devicereach", label: "Reach from anywhere", lede: "Tailscale, the private tunnel and one phone link for all your computers.", el: (p) => <DevicesReach {...p} /> },
  { key: "devicessh", label: "Add over SSH", lede: "Install MindFlock on a computer you can ssh into, and add it.", el: (p) => <DevicesSshScreen {...p} /> },
  { key: "devicerollout", label: "Update rollout", lede: "Update all your computers, one at a time.", el: (p) => <DevicesRollout {...p} /> },
  { key: "mobile", label: "Your phone", lede: "Use MindFlock from your phone.", el: (p) => <Mobile {...p} /> },
  { key: "peer", label: "People", lede: "Invite someone or join them, then share sessions, a folder or a feature.", el: (p) => <PeerLinks {...p} /> },
  { key: "security", label: "Access & security", lede: "The access token, and who may open MindFlock in a browser.", el: (p) => <Security {...p} /> },
  { key: "extensions", label: "Extensions", lede: "Add-ons that bring their own sidebar bar, dialogs and windows.", el: (p) => <Extensions {...p} /> },
  { key: "doctor", label: "Doctor", lede: "Check the tools MindFlock needs, and install what is missing.", el: (p) => <Doctor {...p} /> },
  { key: "logs", label: "System logs", lede: "The server's logs, for when something misbehaves.", el: (p) => <SystemLogs {...p} /> },
  // Keep awake, CPU room, helpers, idle sleep (SPEC §9.3 Health): from
  // General's fold since T-061.
  { key: "thiscomputer", label: "This computer", lede: "Sleep, CPU and memory on this machine.", el: (p) => <ThisComputer {...p} /> },
  { key: "advanced", label: "Updates", lede: "Updates, restarting the server, and uninstalling.", term: "Engine & updates", el: (p) => <Advanced {...p} /> },
  // Maintainer-only: MindFlock's own reach (stars, downloads, tracked-link
  // clicks), not something an end user's build needs — filtered out below
  // unless this is a --mindflock-dev shell.
  { key: "traffic", label: "Site traffic", lede: "MindFlock's own reach: stars, downloads and link clicks.", el: (p) => <Traffic {...p} /> },
  // The last section, always in the nav (SPEC §9.7, T-162): every
  // experiment, each off until turned on unless this computer used it.
  { key: "experimental", label: "Experimental", lede: "Advanced, rarely needed or unfinished. Each is off until you turn it on, unless you already used it.", el: (p) => <Experimental {...p} /> },
] as const satisfies readonly ScreenDef[];

/** A nav item's tooltip: its lede, and the precise term when the label is
 * the plain one ("Connections (GitHub & trackers) — GitHub, your ticket
 * tracker and your agent: …"). */
export function navTitle(s: { label: string; lede?: string; term?: string }): string | undefined {
  const head = s.term ? s.label + " (" + s.term + ")" : "";
  if (!s.lede) return head || undefined;
  return head ? head + " — " + s.lede : s.lede;
}

/** The head every screen opens with: the nav label as the screen's title
 * and one line saying what the screen is for. Screens used to open on
 * whatever came first — a small capitals section label that repeated the nav
 * ("ACCOUNTS"), a status line, or straight into a field (General) — so no
 * two screens started the same way. */
export function ScreenHead({ label, lede }: { label: string; lede?: string }) {
  return (
    <header className="set-screen-head">
      <div className="set-screen-title-row">
        <h3 className="set-screen-title">{label}</h3>
      </div>
      {lede ? <p className="set-screen-lede">{lede}</p> : null}
    </header>
  );
}


/** One of today's screens on the Settings page: its `data-screen` hook (help
 * places and tours point at it, so it is drawn here, beside the keys), what it
 * needs to work (data-caps-need), and its own head when its section stacks
 * more than one screen. */
export function ScreenSection({ screen, title, head, props }: { screen: string; title?: string; head: boolean; props: ScreenProps }) {
  const def = SCREENS.find((s) => s.key === screen);
  if (!def) return null;
  return (
    <section
      className="set-screen active"
      data-screen={def.key}
      data-part={def.key}
      data-caps-need={def.key === "workspace" ? "git" : undefined}
    >
      {head ? <ScreenHead label={title || def.label} lede={def.lede} /> : null}
      {def.el(props)}
    </section>
  );
}

/** A screen key of SCREENS. */
export type ScreenKey = (typeof SCREENS)[number]["key"];

/** The nav's five groups, in order (the registry's `groups`, less Projects:
 * the projects list is drawn from the repos MindFlock knows). */
export const SETTINGS_GROUPS = [
  { id: "you", label: "You" },
  { id: "agents", label: "Agents" },
  { id: "work", label: "Work" },
  { id: "devices", label: "Computers & people" },
  { id: "mindflock", label: "MindFlock" },
] as const;

export type SettingsGroupId = (typeof SETTINGS_GROUPS)[number]["id"];

/** One of today's screens inside a section. `title` heads it when the
 * section holds more than one; `drill` makes it a row at the section's foot
 * that opens on its own page. */
export interface SettingsPart {
  screen: ScreenKey;
  title?: string;
  drill?: boolean;
  /** Only in a --mindflock-dev shell (Site traffic). */
  dev?: boolean;
  /** The screen draws its own titled cards (ui/Card), so the section adds
   * no head over it. */
  bare?: boolean;
}

export interface SettingsSectionDef {
  id: string;
  group: SettingsGroupId;
  label: string;
  icon: IconName;
  lede: string;
  parts?: readonly SettingsPart[];
}

/** The sections (SPEC §9.3), in nav order. Ids, labels and ledes are the
 * registry's (docs/schemas/settings.registry.json). */
export const SECTIONS = [
  { id: "general", group: "you", label: "General", icon: "gear", lede: "Help, sessions and start-up.", parts: [{ screen: "general", bare: true }] },
  { id: "appearance", group: "you", label: "Appearance", icon: "moon", lede: "How MindFlock looks, on all your computers.", parts: [{ screen: "appearance", bare: true }] },
  { id: "notifications", group: "you", label: "Notifications", icon: "bell", lede: "Where alerts go and what sends one.", parts: [{ screen: "notifications" }] },
  {
    id: "voice",
    group: "you",
    label: "Voice",
    icon: "mic",
    lede: "Talk to your sessions and hear them back.",
    parts: [
      { screen: "voice", bare: true },
      { screen: "voicewords", title: "Voice words", drill: true },
      { screen: "pronounce", title: "Say it as", drill: true },
    ],
  },
  { id: "keyboard", group: "you", label: "Keyboard", icon: "keyboard", lede: "Every shortcut, and your own.", parts: [{ screen: "keyboard", bare: true }] },
  {
    id: "agents",
    group: "agents",
    label: "Agents",
    icon: "agent",
    lede: "Which agent starts and how new sessions begin.",
    parts: [
      { screen: "coding", title: "Default agent", bare: true },
      { screen: "providers", title: "Installed agents", bare: true },
      { screen: "localmodel", title: "Local model", drill: true },
    ],
  },
  {
    id: "accounts",
    group: "agents",
    label: "Accounts & limits",
    icon: "account",
    lede: "Your accounts, what happens at a limit, and spending.",
    parts: [{ screen: "accounts", bare: true }, { screen: "spending", title: "Spending", bare: true }],
  },
  { id: "agent-teams", group: "agents", label: "Agent teams", icon: "flock", lede: "Workers that sessions start, and the tools they share.", parts: [{ screen: "orchestration", bare: true }] },
  { id: "new-work", group: "work", label: "Incoming", icon: "incoming", lede: "Tickets, ideas, sending tasks and the schedule.", parts: [{ screen: "newwork", bare: true }] },
  { id: "routes", group: "work", label: "Routes & checks", icon: "route", lede: "How far work goes by itself, and how it is checked.", parts: [{ screen: "routeschecks", bare: true }] },
  {
    id: "projects-git",
    group: "work",
    label: "Projects & git",
    icon: "branch",
    lede: "Folders, branches, your editor and commits.",
    parts: [
      { screen: "workspace", title: "Folders and branches", bare: true },
      { screen: "ide", title: "Editor" },
    ],
  },
  // Its own page, where a newcomer looks for "Connect GitHub" (newcomer
  // judge 5, finding 7: nobody looked under Health). Old links to
  // health/connections land here (resolvePlace).
  { id: "connections", group: "work", label: "Connections", icon: "pr", lede: "GitHub, your ticket tracker and your agents: what MindFlock talks to.", parts: [{ screen: "connections", bare: true }] },
  { id: "cleanup", group: "work", label: "Disk cleanup", icon: "trash", lede: "When copies of your repos are put away in Left over.", parts: [{ screen: "cleanup", bare: true }] },
  {
    id: "computers",
    group: "devices",
    label: "Your computers",
    icon: "device",
    lede: "This computer, your other computers, and what moves between them.",
    parts: [
      { screen: "devices", bare: true },
      { screen: "devicesync", title: "Settings sync", drill: true },
      { screen: "devicereach", title: "Reach from anywhere", drill: true },
      { screen: "devicessh", title: "Add over SSH", drill: true },
      { screen: "devicerollout", title: "Update rollout", drill: true },
    ],
  },
  { id: "phone", group: "devices", label: "Your phone", icon: "phone", lede: "Get MindFlock on your phone.", parts: [{ screen: "mobile", bare: true }] },
  { id: "people", group: "devices", label: "People", icon: "shared", lede: "Connections to other people's MindFlock.", parts: [{ screen: "peer", bare: true }] },
  // The registry's id is "security" (backend settings_schema.py, the CLI's
  // `--section security`, the prototype); `#settings/access` (SPEC §14.1)
  // lands here through SECTION_ALIASES.
  { id: "security", group: "devices", label: "Access & security", icon: "k-permission", lede: "Who may open MindFlock, and with what.", parts: [{ screen: "security", bare: true }] },
  {
    id: "health",
    group: "mindflock",
    label: "Health",
    icon: "ci",
    lede: "The tools MindFlock needs, and how this computer copes.",
    parts: [
      { screen: "doctor", title: "Tools on this computer", bare: true },
      { screen: "thiscomputer", title: "This computer", bare: true },
      { screen: "logs", title: "System logs", drill: true },
    ],
  },
  { id: "updates", group: "mindflock", label: "Updates", icon: "update", lede: "How this computer takes a new version.", parts: [{ screen: "advanced", bare: true }] },
  {
    id: "extensions",
    group: "mindflock",
    label: "Extensions",
    icon: "popout",
    lede: "Extra windows and commands.",
    parts: [
      { screen: "extensions", bare: true },
      { screen: "traffic", title: "Site traffic", drill: true, dev: true },
    ],
  },
  // Always in the nav, last (SPEC §9.7, OD-82, T-162).
  { id: "experimental", group: "mindflock", label: "Experimental", icon: "idea", lede: "Advanced, rarely needed or unfinished.", parts: [{ screen: "experimental", bare: true }] },
] as const satisfies readonly SettingsSectionDef[];

export type SettingsSectionId = (typeof SECTIONS)[number]["id"];

/** What `openSettings` takes: a section, or one of today's screen keys (it
 * lands on the section that holds it). A typo fails tsc. */
export type SettingsScreen = ScreenKey | SettingsSectionId;

/** Other names a section is linked by: SPEC §14.1's words, and the
 * prototype's. */
export const SECTION_ALIASES: Readonly<Record<string, SettingsSectionId>> = {
  access: "security",
  teams: "agent-teams",
  "routes-checks": "routes",
  keys: "keyboard",
  shortcuts: "keyboard",
  "your-computers": "computers",
  incoming: "new-work",
};

/** Screens that left the section an old link names for one of their own:
 * `<old section>/<screen>` lands where they are now. */
const MOVED_SCREENS: ReadonlySet<string> = new Set(["connections"]);

/** The sections this build shows, each with only its live parts (Site
 * traffic only in a dev shell). */
export function liveSections(dev: boolean = isDevShell()): SettingsSectionDef[] {
  return SECTIONS.map((s) => {
    const parts = "parts" in s ? s.parts.filter((p: SettingsPart) => dev || !p.dev) : undefined;
    return parts ? { ...s, parts } : { ...s };
  });
}

/** The screens a section shows one under the other (not its drill-ins). */
export function stackedParts(s: SettingsSectionDef): SettingsPart[] {
  return (s.parts || []).filter((p) => !p.drill);
}

/** A place in Settings. `sub` is one of the section's screens ("" for its
 * top): a drill-in shows alone, a stacked one is scrolled to. */
export type SettingsPlace =
  | { kind: "section"; section: string; sub: string }
  | { kind: "project"; repo: string }
  | { kind: "changed" };

/** What a Settings target ("health", "health/doctor", "connections",
 * "projects/acme/api", "changed", an old or feature-named key) names, or
 * null for nothing we know. Pure, for the test. */
export function resolvePlace(target: string | null | undefined, sections: readonly SettingsSectionDef[]): SettingsPlace | null {
  const t = String(target || "").trim();
  if (!t) return null;
  if (t === "changed") return { kind: "changed" };
  const slash = t.indexOf("/");
  const head = slash < 0 ? t : t.slice(0, slash);
  const rest = slash < 0 ? "" : t.slice(slash + 1);
  // `projects/<repo>` is that project's page; a bare `projects` is where
  // every project's folders and branches are set.
  if (head === "projects") return rest ? { kind: "project", repo: rest } : { kind: "section", section: "projects-git", sub: "" };
  const screens = sections.flatMap((s) => (s.parts || []).map((p) => p.screen as string));
  const sid = SECTION_ALIASES[head] || head;
  const section = sections.find((s) => s.id === sid);
  if (section) {
    const sub = rest ? resolveScreenKey(rest, screens) : "";
    const part = (section.parts || []).find((p) => p.screen === sub);
    // A screen that moved to another section (health/connections, from
    // before Connections had its own page): where it is now. Any other sub
    // the section does not hold is just the section.
    if (sub && !part && MOVED_SCREENS.has(sub)) {
      const home = sections.find((s) => (s.parts || []).some((p) => p.screen === sub));
      if (home) return { kind: "section", section: home.id, sub: home.parts?.[0]?.screen === sub ? "" : sub };
    }
    return { kind: "section", section: section.id, sub: part && part !== section.parts?.[0] ? part.screen : "" };
  }
  // One of today's screen keys: the section that holds it now.
  const key = resolveScreenKey(head, screens);
  if (!key) return null;
  const home = sections.find((s) => (s.parts || []).some((p) => p.screen === key));
  if (!home) return null;
  return { kind: "section", section: home.id, sub: home.parts?.[0]?.screen === key ? "" : key };
}

/** A place, said as the target the URL carries (`#settings/<target>`). */
export function placeTarget(p: SettingsPlace): string {
  if (p.kind === "changed") return "changed";
  if (p.kind === "project") return "projects/" + p.repo;
  return p.sub ? p.section + "/" + p.sub : p.section;
}

/** The screen key a place shows first (what "where you were" remembers,
 * and what other code reads as the open screen), or "" for none. */
export function placeScreen(p: SettingsPlace, sections: readonly SettingsSectionDef[]): string {
  if (p.kind !== "section") return "";
  if (p.sub) return p.sub;
  return sections.find((s) => s.id === p.section)?.parts?.[0]?.screen || "";
}
