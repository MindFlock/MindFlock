/** T-170 (OD-82): a changed file's facts on the Diff tab, and the Map's tree
 * behind Settings › Experimental › Code tree.
 *
 * What is pinned: the two facts' words and tooltips (SPEC §5.4), which
 * sessions' diff stats make the facts reload, the Code tree's first value
 * (on for a browser that opened a Map in the last 30 days, written down so
 * it never flips later), and the wiring: no Map tab and no Map warm-up with
 * the switch off, the Map tab back with it on, and the rules' own links
 * still landing on the Map panel. The environment is node, so the view goes
 * through react-dom/server and the wiring through the source text. */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { Instance } from "../api/types";
import { code } from "./sourceText";

const store: Record<string, string> = {};
vi.stubGlobal("localStorage", {
  getItem: (k: string) => (k in store ? store[k] : null),
  setItem: (k: string, v: string) => {
    store[k] = String(v);
  },
  removeItem: (k: string) => {
    delete store[k];
  },
});

const { DiffFacts, alsoText, alsoTip, importsText, nameList, factsByPath, repoStamp } = await import(
  "../components/grid/DiffFacts"
);
const { codeTreeState, codeTreeOn, setCodeTree, usedRecently, resetCodeTreeForTests, USED_WITHIN_S, CODE_TREE_HELP, CodeTreeRow } =
  await import("../components/settings/experimental/CodeTree");

describe("a changed file's facts", () => {
  it("names the other session, and says why it matters in the tooltip", () => {
    expect(alsoText(["billing-export"])).toBe("also changed by billing-export");
    expect(alsoTip(["billing-export"])).toBe(
      "billing-export changed this file too. Whichever is merged second has to be redone on top of the first"
    );
    expect(nameList(["a", "b"])).toBe("a and b");
    expect(nameList(["a", "b", "c"])).toBe("a, b and c");
    expect(nameList(["a", "b"], 3)).toBe("a, b and 3 more");
  });

  it("counts the files that import it, singular and plural", () => {
    expect(importsText(1)).toBe("1 file imports it");
    expect(importsText(3)).toBe("3 files import it");
  });

  it("draws both facts, the overlap amber with the merge icon", () => {
    const html = renderToStaticMarkup(
      createElement(DiffFacts, {
        fact: { path: "src/billing/export_csv.py", also_changed_by: ["billing-export"], imported_by: 3 },
      })
    );
    expect(html).toContain('class="diff-fact diff-fact-also"');
    expect(html).toContain("also changed by billing-export");
    expect(html).toContain("3 files import it");
    expect(html).toMatch(/mf-icon[^"]*"[^>]*>|merge/);
  });

  it("draws nothing for a file nobody else changed and nothing imports", () => {
    expect(renderToStaticMarkup(createElement(DiffFacts, { fact: { path: "a.py", also_changed_by: [], imported_by: 0 } }))).toBe("");
    expect(renderToStaticMarkup(createElement(DiffFacts, { fact: undefined }))).toBe("");
    const onlyImports = renderToStaticMarkup(createElement(DiffFacts, { fact: { path: "a.py", imported_by: 1 } }));
    expect(onlyImports).toContain("1 file imports it");
    expect(onlyImports).not.toContain("also changed by");
  });

  it("keys the server's answer by path", () => {
    const m = factsByPath({ files: [{ path: "a.py", imported_by: 2 }, { path: "", imported_by: 9 }] });
    expect([...m.keys()]).toEqual(["a.py"]);
    expect(factsByPath(null).size).toBe(0);
  });

  it("reloads when any session of the same repo moves its diff stats, and only then", () => {
    const row = (title: string, repo: string, files: number) =>
      ({ title, repo, diff_stat: { files, additions: files, deletions: 0 } }) as unknown as Instance;
    const rows = [row("csv-export", "acme", 1), row("billing-export", "acme", 2), row("other", "elsewhere", 5)];
    const a = repoStamp("billing-export", rows);
    // the other repo moving changes nothing here
    expect(repoStamp("billing-export", [rows[0], rows[1], row("other", "elsewhere", 6)])).toBe(a);
    // csv-export ending a turn with an edit does
    expect(repoStamp("billing-export", [row("csv-export", "acme", 2), rows[1], rows[2]])).not.toBe(a);
    // a session joining the repo does
    expect(repoStamp("billing-export", [...rows, row("new", "acme", 0)])).not.toBe(a);
    expect(repoStamp("billing-export", undefined)).toBe("");
  });
});

describe("Settings › Experimental › Code tree", () => {
  const now = 1_800_000_000;
  beforeEach(() => {
    for (const k of Object.keys(store)) delete store[k];
    resetCodeTreeForTests();
  });

  it("is off on a new install, and that is written down", () => {
    expect(codeTreeState(now)).toBe("off");
    expect(store.mf_code_tree).toBe("off");
    expect(codeTreeOn()).toBe(false);
  });

  it("is on for a browser that opened a Map in the last 30 days, marked as used", () => {
    store.mf_codemap_seen = JSON.stringify({ "csv-export": now - 3 * 24 * 3600 });
    expect(codeTreeState(now)).toBe("used");
    expect(store.mf_code_tree).toBe("used");
    expect(codeTreeOn()).toBe(true);
    const html = renderToStaticMarkup(createElement(CodeTreeRow));
    expect(html).toContain("On: you used it before");
    expect(html).toContain('aria-checked="true"');
  });

  it("stays off for a Map opened longer ago than 30 days", () => {
    store.mf_codemap_seen = JSON.stringify({ old: now - USED_WITHIN_S - 60 });
    expect(codeTreeState(now)).toBe("off");
    expect(usedRecently({ a: now - 10 }, now)).toBe(true);
    expect(usedRecently(null, now)).toBe(false);
    expect(usedRecently({ a: "x" }, now)).toBe(false);
  });

  it("never flips by itself once decided", () => {
    store.mf_codemap_seen = JSON.stringify({ a: now - 10 });
    expect(codeTreeState(now)).toBe("used");
    resetCodeTreeForTests();
    // 40 days later the record is old, but the decision holds
    expect(codeTreeState(now + 40 * 24 * 3600)).toBe("used");
  });

  it("a flip is kept, and a turned-on switch no longer says 'you used it before'", () => {
    setCodeTree(true);
    expect(store.mf_code_tree).toBe("on");
    const html = renderToStaticMarkup(createElement(CodeTreeRow));
    expect(html).not.toContain("you used it before");
    expect(html).toContain("This browser");
    setCodeTree(false);
    expect(codeTreeOn()).toBe(false);
    expect(renderToStaticMarkup(createElement(CodeTreeRow))).toContain('aria-checked="false"');
  });

  it("its help line fits the row grammar", () => {
    expect(CODE_TREE_HELP.length).toBeLessThanOrEqual(80);
  });
});

describe("the wiring", () => {
  const pane = code("components/grid/Pane.tsx");
  const diff = code("components/grid/DiffTab.tsx");

  it("no pane warms the Map ahead of a click", () => {
    expect(pane).not.toContain("prefetchCodeMap");
    expect(pane).not.toContain("MAP_PREFETCH_MS");
  });

  it("the Map arrives only with the Code tree on", () => {
    expect(pane).toContain("const codeTree = useCodeTree().on;");
    expect(pane).toMatch(/const arrived = codeTree && mapSituation\(/);
  });

  it("with it on, a default head has the Map tab back", () => {
    expect(pane).toContain("mapArrived: !!arrived || (codeTree && paneHeader === null),");
    expect(pane).toContain('id === "queue" ? queueBusy : id === "map" ? codeTree : id === "flight" ? !!inst.flight : true;');
  });

  it("with it off the head has no Map tab, except while you are on it", () => {
    expect(pane).toMatch(
      /const items =\s*codeTree \|\| tab === "map" \? itemsAll : \{ \.\.\.itemsAll, tabs: itemsAll\.tabs\.filter\(\(id\) => id !== "map"\) \};/
    );
    // the rules' links still open the Map panel: the body is drawn for a git session
    expect(pane).toContain('<CodeMapTab title={title} active={tab === "map"} />');
  });

  it("the Diff tab shows each file's facts, and its Map button only with the Code tree on", () => {
    expect(diff).toContain("const facts = useDiffFacts(title, active, stamp + \" \" + live);");
    expect(diff).toContain("<DiffFacts fact={facts.get(seg.file)} />");
    expect(diff).toContain("<DiffFacts fact={facts.get(file)} />");
    expect(diff).toContain("{codeTree && <MapButton path={seg.file} onClick={() => showOnMap(seg.file)} />}");
    expect(diff).toContain("{codeTree && <MapButton path={file} onClick={() => showOnMap(file)} />}");
    expect(diff).toContain('.closest(".sd-file, .diff-file-map, .diff-facts, .diff-file-editor")');
  });

  it("asks the server's facts route", () => {
    expect(code("components/grid/DiffFacts.tsx")).toContain('instApi<DiffFactsPayload>(title, "/diff/facts")');
  });

  it("Settings has the Experimental section, always in the nav, holding the switch", () => {
    const dlg = code("components/settings/SettingsDialog.tsx");
    expect(dlg).toMatch(/\{ key: "experimental", label: "Experimental", lede: "[^"]+", el: \(p\) => <Experimental \{\.\.\.p\} \/> \}/);
    // T-162: the Code tree row sits in Experimental's "Sessions and routes" card.
    const exp = code("components/settings/screens/Experimental.tsx");
    expect(exp).toMatch(/<Card title="Sessions and routes">[^]*?<CodeTreeRow \/>[^]*?<\/Card>/);
  });
});
