/** The Stops shelf's regions and its catalog (docs/flights.md "Round 12" →
 * "The shelf"): the default blocks the shelf shows, the order the catalog
 * lists every kind in, the catalog's filter, and what a row's drag carries
 * (the same MIMEs as its chip on the shelf). Pure, so it is tested alone. */

import { STOP_MIME, SHIP_LANE_TITLES, type FlightPlan, type StepKindDef } from "./flights";
import { FLYWAY_MIME } from "./skyLayout";
import { kindName } from "../components/flights/StopParts";

/** The shelf's default blocks, after the Session chip, in this order. `you`
 * is shown as Perch. */
export const DEFAULT_KINDS = ["agent", "you", "ship", "verify", "wait", "loop"] as const;

/** The default blocks the server lists, in DEFAULT_KINDS order (a kind the
 * server does not list is skipped). */
export function defaultKinds<K extends Pick<StepKindDef, "kind">>(kinds: readonly K[]): K[] {
  const out: K[] = [];
  for (const k of DEFAULT_KINDS) {
    const def = kinds.find((d) => d.kind === k);
    if (def) out.push(def);
  }
  return out;
}

/** Every kind, for the catalog: the default blocks first (their order), then
 * the rest as the registry lists them. */
export function catalogKinds<K extends Pick<StepKindDef, "kind">>(kinds: readonly K[]): K[] {
  const first = defaultKinds(kinds);
  return [...first, ...kinds.filter((k) => !first.includes(k))];
}

/** The filter: every word of the query found (case-blind) in one of the
 * texts. An empty query matches everything. */
export function catalogMatch(query: string, ...texts: Array<string | undefined>): boolean {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const hay = texts.filter(Boolean).join("\n").toLowerCase();
  return words.every((w) => hay.includes(w));
}

/** The kinds the filter keeps: by the name the stop gets, label (Perch for
 * `you`), kind and summary; Push also by the names of where it carries the
 * work to (Commit, Open PR, a pull request, Merge when green). */
export function filterKinds<K extends Pick<StepKindDef, "kind" | "label" | "summary"> & { default_title?: string }>(kinds: readonly K[], query: string): K[] {
  return kinds.filter((k) => catalogMatch(query, k.default_title || "", kindName(k), k.label, k.kind, k.summary, k.kind === "ship" ? SHIP_LANE_WORDS : ""));
}

const SHIP_LANE_WORDS = Object.values(SHIP_LANE_TITLES).join("\n") + "\npull request\nopen a PR";

/** The place a search names for Push to carry the work to: "PR", "open PR",
 * "pull request" → "pr"; "commit" → "commit"; "merge" → "merge"; null when
 * it names none (or only "push"). The furthest one named wins. The card then
 * reads "Open PR" and adds a Push stop set to it (judge 7 newcomer 8). */
export function laneOfQuery(query: string): "commit" | "pr" | "merge" | null {
  const words = query.toLowerCase().split(/[^a-z]+/).filter(Boolean);
  const starts = (word: string) => words.some((w) => w.length >= 3 && word.startsWith(w));
  if (starts("merge")) return "merge";
  if (words.some((w) => w === "pr" || w === "prs") || starts("pull")) return "pr";
  if (starts("commit")) return "commit";
  return null;
}

/** A kind's name on its card: the name the stop gets once added (its
 * `default_title`, "Run the tests", "Second opinion", "Push"), so the stop
 * on the route reads as what was picked (newcomer judge 4, finding 10). */
export function stopCardName(def: Pick<StepKindDef, "kind" | "label"> & { default_title?: string }): string {
  const title = (def.default_title || "").trim();
  // A title that only repeats the label (an older server) reads as the
  // palette says the kind ("You" is "Wait for me").
  return title && title !== def.label ? title : kindName(def);
}

/** The saved stops the filter keeps: by name, description and their steps'
 * titles (a search for "push" finds the stops that push). */
export function filterPlans<P extends Pick<FlightPlan, "name" | "description"> & { steps?: FlightPlan["steps"] }>(plans: readonly P[], query: string): P[] {
  return plans.filter((p) => catalogMatch(query, p.name, p.description, ...(p.steps || []).map((s) => s.title)));
}

/** What a saved chain is, by its size: "Saved chain · 3 stops" (the shelf
 * chip's title, the right-click search's hint). */
export function savedChainLabel(stops: number): string {
  return "Saved route · " + stops + (stops === 1 ? " stop" : " stops");
}

/** A saved stop's sub-steps as one line: "a → b → c". */
export function planPath(plan: Pick<FlightPlan, "steps">): string {
  return plan.steps.map((s) => s.title).join(" → ");
}

/** What a catalog row adds (Add, Enter) — the shape the board's drop takes. */
/** What a card adds: a stop of a kind (with settings the search picked, a
 * Push stop's `lane`), or a saved route. */
export type CatalogDrop = { kind: string; config?: Record<string, unknown> } | { planId: string };

/** The catalog's rows in the order ↑ / ↓ walk them: the kinds, then the
 * saved stops. */
export function catalogRows(kinds: readonly Pick<StepKindDef, "kind">[], plans: readonly Pick<FlightPlan, "id">[]): CatalogDrop[] {
  return [...kinds.map((k) => ({ kind: k.kind })), ...plans.map((p) => ({ planId: p.id }))];
}

/** What a stop chip's drag carries: the kind under STOP_MIME, and its name as
 * plain text for anything else it is dropped on. */
export function stopDragData(def: Pick<StepKindDef, "kind" | "label">): Array<[string, string]> {
  return [
    [STOP_MIME, def.kind],
    ["text/plain", kindName(def)],
  ];
}

/** What a saved stop's drag carries: its id under FLYWAY_MIME (the MIME the
 * canvas reads), its name as plain text. */
export function savedDragData(plan: Pick<FlightPlan, "id" | "name">): Array<[string, string]> {
  return [
    [FLYWAY_MIME, plan.id],
    ["text/plain", plan.name],
  ];
}

// --- What sits on the shelf (the owner's pick) ------------------------------

/** The browser key the pick lives under (per device, like the layout). */
export const SHELF_KEY = "mf_sky_shelf";

/** The blocks on the shelf: kinds, and saved stops by id. The default is the
 * five default blocks and NO multi-step block — those wait in the catalog. */
export interface ShelfPick {
  kinds: string[];
  plans: string[];
}

export const defaultShelf = (): ShelfPick => ({ kinds: [...DEFAULT_KINDS], plans: [] });

/** A stored pick, or the default when there is none or it is malformed. */
export function readShelf(raw: string | null | undefined): ShelfPick {
  if (!raw) return defaultShelf();
  try {
    const v = JSON.parse(raw) as Partial<ShelfPick> | null;
    const list = (x: unknown) => (Array.isArray(x) ? x.filter((k): k is string => typeof k === "string") : null);
    const kinds = list(v?.kinds);
    const plans = list(v?.plans);
    if (!kinds || !plans) return defaultShelf();
    return { kinds, plans };
  } catch {
    return defaultShelf();
  }
}

export const onShelf = (pick: ShelfPick, d: CatalogDrop): boolean => ("kind" in d ? pick.kinds.includes(d.kind) : pick.plans.includes(d.planId));

/** The pick with `d` put on or taken off (Take off the shelf / On the shelf). */
export function toggleShelf(pick: ShelfPick, d: CatalogDrop): ShelfPick {
  if ("kind" in d) {
    const on = pick.kinds.includes(d.kind);
    return { ...pick, kinds: on ? pick.kinds.filter((k) => k !== d.kind) : [...pick.kinds, d.kind] };
  }
  const on = pick.plans.includes(d.planId);
  return { ...pick, plans: on ? pick.plans.filter((k) => k !== d.planId) : [...pick.plans, d.planId] };
}

/** The shelf's kind chips: the pick's kinds the server lists, in the pick's
 * order (a kind the server dropped is skipped). */
export function shelfKinds<K extends Pick<StepKindDef, "kind">>(pick: ShelfPick, kinds: readonly K[]): K[] {
  const by = new Map(kinds.map((k) => [k.kind, k]));
  return pick.kinds.map((k) => by.get(k)).filter((k): k is K => !!k);
}

/** The shelf's saved stops: the ones picked, in the shelf's usual order. */
export function shelfPlans<P extends Pick<FlightPlan, "id">>(pick: ShelfPick, plans: readonly P[]): P[] {
  return plans.filter((p) => pick.plans.includes(p.id));
}

// --- The catalog's cards (round 13; the palette's too since round 14) ---------------

// --- Families (round 15: docs/flights.md "As built: round 15 palette-groups") ---

/** The families the palette and the catalog group the kinds by, in this order
 * (`GET /api/flights/kinds` rows' `family`). */
export const familyOrder = ["work", "ship", "outside", "people"] as const;

/** A family's label row: Work · Ship · Outside · People; a family the frontend
 * doesn't know reads as itself, capitalised; none is Other. */
export function familyLabel(family: string | undefined): string {
  const f = (family || "").trim();
  if (!f) return "Other";
  return f.charAt(0).toUpperCase() + f.slice(1);
}

/** One family's kinds, under its label. Flat (no kind has a family: an older
 * server) is one group with family and label "". */
export interface FamilyGroup<T> {
  family: string;
  label: string;
  items: T[];
}

/** Does the server group its kinds? Only when some kind says its family. */
export const hasFamilies = (kinds: readonly Pick<StepKindDef, "family">[]): boolean => kinds.some((k) => !!k.family);

/** The kinds by family: `familyOrder` first, then any other family as first
 * seen, then the kinds with none (Other); each keeps the order given. Only
 * non-empty groups (a filter hides the ones it empties). `grouped` false (an
 * older server, decided over ALL the kinds, not the filtered ones) gives one
 * flat group, or none when there is nothing. */
export function familyGroups<K extends Pick<StepKindDef, "family">>(kinds: readonly K[], grouped = hasFamilies(kinds)): FamilyGroup<K>[] {
  if (!grouped) return kinds.length ? [{ family: "", label: "", items: [...kinds] }] : [];
  const by = new Map<string, K[]>(familyOrder.map((f) => [f, []]));
  const other: K[] = [];
  for (const k of kinds) {
    const f = (k.family || "").trim();
    if (!f || f === "other") other.push(k);
    else by.set(f, [...(by.get(f) || []), k]);
  }
  const out = [...by].map(([family, items]) => ({ family, label: familyLabel(family), items }));
  return [...out, { family: "other", label: "Other", items: other }].filter((g) => g.items.length);
}

/** A kind's card: its icon, name, a robot / you badge, its summary. */
export interface KindCard<K> {
  section: "blocks";
  key: string;
  drop: { kind: string; config?: Record<string, unknown> };
  name: string;
  perch: boolean;
  def: K;
}

/** A saved stop's card: its step boxes, name, built-in badge, "a → b → c". */
export interface PlanCard<P> {
  section: "multi";
  key: string;
  drop: { planId: string };
  name: string;
  builtin: boolean;
  path: string;
  plan: P;
}

export type CatalogCard<K, P> = KindCard<K> | PlanCard<P>;

/** The catalog's cards for a filter: Blocks (every kind, the defaults first;
 * `groups`: by family when the server says them, else one flat group),
 * Multi-step (the saved stops, in the order given), and `all` in the order
 * the arrows walk them (the groups' order). */
export function catalogCards<K extends Pick<StepKindDef, "kind" | "label" | "summary" | "actor" | "family"> & { default_title?: string }, P extends Pick<FlightPlan, "id" | "name" | "description" | "builtin" | "steps">>(
  kinds: readonly K[],
  plans: readonly P[],
  query: string
): { blocks: KindCard<K>[]; groups: FamilyGroup<KindCard<K>>[]; grouped: boolean; multi: PlanCard<P>[]; all: Array<CatalogCard<K, P>> } {
  const grouped = hasFamilies(kinds);
  const lane = laneOfQuery(query);
  const card = (def: K): KindCard<K> =>
    def.kind === "ship" && lane
      ? { section: "blocks", key: "kind:" + def.kind, drop: { kind: def.kind, config: { lane } }, name: SHIP_LANE_TITLES[lane], perch: false, def }
      : { section: "blocks", key: "kind:" + def.kind, drop: { kind: def.kind }, name: stopCardName(def), perch: def.actor === "you", def };
  const groups = familyGroups(filterKinds(catalogKinds(kinds), query), grouped).map((g) => ({
    ...g,
    items: g.items.map(card),
  }));
  const blocks = groups.flatMap((g) => g.items);
  const multi = filterPlans(plans, query).map(
    (plan): PlanCard<P> => ({ section: "multi", key: "plan:" + plan.id, drop: { planId: plan.id }, name: plan.name, builtin: !!plan.builtin, path: planPath(plan), plan })
  );
  return { blocks, groups, grouped, multi, all: [...blocks, ...multi] };
}

/** The card picked first for a search: Push when the search names where it
 * carries the work ("PR" picks Open PR, not the Agent card whose summary
 * says "prompt"), so Enter adds what was asked for; else the first. */
export function firstPick(all: ReadonlyArray<{ key: string }>, query: string): number {
  return laneOfQuery(query) ? Math.max(0, all.findIndex((c) => c.key === "kind:ship")) : 0;
}

/** The arrows over the cards, laid out as one grid per section (`sizes`, in
 * order) `cols` wide: ← / → step through them all; ↓ / ↑ go a row down / up,
 * from a section's last row into the next section's first (and back), keeping
 * the column where the row is long enough. Nothing past either end. -1 when
 * there are no cards; a key it doesn't know leaves `at` where it is. */
export function gridMove(at: number, key: string, sizes: readonly number[], cols: number): number {
  const n = sizes.reduce((a, b) => a + b, 0);
  if (!n) return -1;
  if (at < 0 || at >= n) return 0;
  const c = Math.max(1, Math.floor(cols) || 1);
  if (key === "ArrowRight") return Math.min(at + 1, n - 1);
  if (key === "ArrowLeft") return Math.max(at - 1, 0);
  if (key !== "ArrowDown" && key !== "ArrowUp") return at;
  const starts: number[] = [];
  sizes.reduce((s, size) => (starts.push(s), s + size), 0);
  let s = 0;
  while (at >= starts[s] + sizes[s]) s++;
  const i = at - starts[s];
  const col = i % c;
  const row = Math.floor(i / c);
  if (key === "ArrowDown") {
    if (row < Math.floor((sizes[s] - 1) / c)) return starts[s] + Math.min(i + c, sizes[s] - 1);
    for (let t = s + 1; t < sizes.length; t++) if (sizes[t]) return starts[t] + Math.min(col, sizes[t] - 1);
    return at;
  }
  if (row > 0) return at - c;
  for (let t = s - 1; t >= 0; t--) {
    if (!sizes[t]) continue;
    const last = Math.floor((sizes[t] - 1) / c) * c;
    return starts[t] + Math.min(last + col, sizes[t] - 1);
  }
  return at;
}

/** Can the server rename this saved stop? Every stored one, built-ins too; a
 * built-in's depth cut (`builtin:ticket@push`) is virtual and can't be edited. */
export const renamable = (plan: Pick<FlightPlan, "id">): boolean => !/^builtin:[a-z]+@/.test(plan.id);

export type CardMenuKey = "rename" | "edit" | "takeoff" | "shelf" | "export" | "reset" | "delete";

/** A saved-stop card's ⋯: Rename (when the server allows it), Edit in Routes
 * (`opts.edit`: the host can open the route editor — the shelf chip's, so
 * a saved route that isn't on the shelf can be edited too), What
 * starts it… (the shelf chip's, so the palette alone still reaches it), On the
 * shelf (★ when it is, ☆ when not — a toggle), Export to a file (to hand to
 * someone else: lib/routeFiles), then Reset to default (a built-in) or Delete
 * (yours). */
export function cardMenu(plan: Pick<FlightPlan, "id" | "builtin">, shelved: boolean, opts: { edit?: boolean } = {}): Array<{ key: CardMenuKey; label: string; danger?: boolean }> {
  return [
    ...(renamable(plan) ? [{ key: "rename" as const, label: "Rename" }] : []),
    ...(opts.edit ? [{ key: "edit" as const, label: "Edit in Routes" }] : []),
    { key: "takeoff", label: "What starts it…" },
    { key: "shelf", label: shelved ? "Take off the shelf" : "Put on the shelf" },
    { key: "export", label: "Export to a file" },
    plan.builtin ? { key: "reset", label: "Reset to default" } : { key: "delete", label: "Delete", danger: true },
  ];
}
