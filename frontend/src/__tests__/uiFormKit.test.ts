/** The form kit (T-007, SPEC §4.7): Button, Segment, Switch, Chip, Field,
 * Kbd, Empty, Card, Row, Picker and ChipPicker.
 *
 * What is pinned: the Picker's search (best match first: 'cod' leaves Codex
 * on top), its not-usable fold under the usable items ("Not installed · 38
 * more"), digits; the ChipPicker's digits (0 for the first chip); the
 * Segment's arrow steps; a Row's help with its default; the SSR markup of
 * each control (roles, ARIA, the Row naming its control, the Card's fold
 * hidden but in the page so a link can find a row in it); and the
 * stylesheet's contract with the tokens (no raw colours, a switch that is
 * on is the text colour, never the accent).
 * The vitest environment is node: components render through react-dom/server. */

import { createElement as h } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { AGENT_NAMES } from "../lib/agentNames";
import { Button, btnClass } from "../components/ui/Button";
import { Card, moreLabel } from "../components/ui/Card";
import { Chip } from "../components/ui/Chip";
import { ChipPicker, chipDigits } from "../components/ui/ChipPicker";
import { Empty } from "../components/ui/Empty";
import { Field } from "../components/ui/Field";
import { Kbd } from "../components/ui/Kbd";
import {
  Picker,
  PickerList,
  filterPicker,
  itemForDigit,
  pickerDigits,
  pickerEntries,
  pickerRank,
  unusableFoldLabel,
  type PickerItem,
} from "../components/ui/Picker";
import { Row, rowHelpText } from "../components/ui/Row";
import { Segment, segmentStep } from "../components/ui/Segment";
import { Switch } from "../components/ui/Switch";
import FORM_CSS from "../components/ui/form.css?raw";

const html = (el: ReturnType<typeof h>) => renderToStaticMarkup(el);
const noop = () => {};

const INSTALLED = ["claude", "codex", "gemini", "opencode", "aider", "goose"];
const agent = (id: string): PickerItem => ({ id, label: AGENT_NAMES[id], keywords: [id] });
const AGENTS_IN = INSTALLED.map(agent);
const AGENTS_OUT = Object.keys(AGENT_NAMES)
  .filter((id) => !INSTALLED.includes(id))
  .map(agent);
const UNUSABLE = { label: "Not installed", items: AGENTS_OUT, detail: "Install…" };

describe("Picker: search", () => {
  it("ranks a name that starts with the query, then a word, then anywhere", () => {
    const codex = agent("codex");
    expect(pickerRank(codex, "cod")).toBe(0);
    expect(pickerRank(agent("claude"), "cod")).toBe(1); // "Claude Code"
    expect(pickerRank(agent("opencode"), "cod")).toBe(2); // "OpenCode"
    expect(pickerRank(agent("gemini"), "cod")).toBe(-1);
    expect(pickerRank({ id: "x", label: "Other", keywords: ["yolo"] }, "yol")).toBe(3);
    expect(pickerRank(codex, "  ")).toBe(0);
  });

  it("typing 'cod' leaves Codex first, so Enter picks it", () => {
    const hits = filterPicker(AGENTS_IN, "cod").map((i) => i.id);
    expect(hits[0]).toBe("codex");
    expect(hits).toEqual(["codex", "claude", "opencode"]);
    const { entries } = pickerEntries(AGENTS_IN, UNUSABLE, "cod", false);
    expect(entries[0]).toMatchObject({ kind: "item", item: { id: "codex" } });
  });

  it("keeps the given order within a rank and with no query", () => {
    expect(filterPicker(AGENTS_IN, "").map((i) => i.id)).toEqual(INSTALLED);
    expect(filterPicker(AGENTS_IN, "zzz")).toEqual([]);
  });
});

describe("Picker: the not-usable section", () => {
  it("there are 44 agents: 6 installed here leave 38", () => {
    expect(AGENTS_IN.length + AGENTS_OUT.length).toBe(44);
    expect(unusableFoldLabel(UNUSABLE)).toBe("Not installed · 38 more");
  });

  it("folds below the usable items, then the footer action", () => {
    const { entries } = pickerEntries(AGENTS_IN, UNUSABLE, "", false, { label: "Add your own agent…", onSelect: noop });
    expect(entries.map((e) => e.kind)).toEqual(["item", "item", "item", "item", "item", "item", "expand", "foot"]);
  });

  it("unfolded, or searched, shows its rows under a group label", () => {
    const open = pickerEntries(AGENTS_IN, UNUSABLE, "", true);
    expect(open.unusableLabelAt).toBe(6);
    expect(open.entries.filter((e) => e.kind === "unusable")).toHaveLength(38);
    const q = pickerEntries(AGENTS_IN, UNUSABLE, "kimi", false);
    expect(q.entries).toEqual([{ kind: "unusable", item: expect.objectContaining({ id: "kimi" }) }]);
    expect(q.unusableLabelAt).toBe(0);
  });
});

describe("Picker and ChipPicker: digits", () => {
  it("numbers the usable items 1–9 then 0, skipping dimmed ones; an item's own digit wins", () => {
    const items: PickerItem[] = [
      { id: "a", label: "A" },
      { id: "b", label: "B", disabled: "offline" },
      { id: "c", label: "C", digit: 1 },
      { id: "d", label: "D" },
    ];
    const d = pickerDigits(items, true);
    expect([...d.entries()]).toEqual([
      ["c", 1],
      ["a", 2],
      ["d", 3],
    ]);
    expect(itemForDigit(items, d, "3")?.id).toBe("d");
    expect(itemForDigit(items, d, "x")).toBeUndefined();
    expect(pickerDigits(items, false).size).toBe(1);
  });

  it("the chips count from 0: Just the agent is 0, the starred routes 1, 2, 3", () => {
    const chips = [{ id: "none", label: "Just the agent" }, { id: "ship", label: "Ship it" }, { id: "t", label: "Ticket to merge" }];
    expect([...chipDigits(chips).values()]).toEqual([0, 1, 2]);
    expect(chipDigits(chips, false).size).toBe(0);
  });
});

describe("Segment", () => {
  const opts = [{ value: "a", label: "A" }, { value: "b", label: "B", disabled: "no" }, { value: "c", label: "C" }];
  it("arrow keys step over a dimmed option and wrap", () => {
    expect(segmentStep(opts, 0, 1)).toBe(2);
    expect(segmentStep(opts, 2, 1)).toBe(0);
    expect(segmentStep(opts, 0, -1)).toBe(2);
  });

  it("is a radio group with one Tab stop on the chosen option", () => {
    const out = html(h(Segment, { label: "Density", value: "c", onChange: noop, options: opts }));
    expect(out).toContain('role="radiogroup"');
    expect(out).toContain('aria-label="Density"');
    expect(out.match(/role="radio"/g)).toHaveLength(3);
    expect(out).toMatch(/aria-checked="true" tabindex="0"[^>]*class="ui-seg-opt is-on">C</);
    expect(out).toMatch(/disabled=""[^>]*title="no"/);
  });
});

describe("Button", () => {
  it("quiet draws the ghost tier; sizes 24 / 28 / 36", () => {
    expect(btnClass("quiet")).toBe("btn btn-ghost");
    expect(btnClass("primary", "lg")).toBe("btn btn-primary btn-lg");
    expect(btnClass("secondary", "sm")).toBe("btn btn-secondary btn-sm");
  });

  it("an icon, the words, then its key; icon-only is square", () => {
    const out = html(h(Button, { variant: "primary", icon: "check", kbd: "Enter" }, "Start"));
    expect(out).toMatch(/^<button type="button" class="btn btn-primary"><svg[^>]*data-icon="check"[^]*Start<kbd class="ui-kbd" aria-hidden="true">Enter<\/kbd><\/button>$/);
    expect(html(h(Button, { variant: "quiet", icon: "more", "aria-label": "More" }))).toContain('class="btn btn-ghost btn-icon"');
  });
});

describe("Switch, Chip, Kbd, Field, Empty", () => {
  it("Switch is a role=switch button with its state", () => {
    const out = html(h(Switch, { checked: true, onChange: noop, label: "Sound" }));
    expect(out).toBe('<button type="button" role="switch" aria-checked="true" class="ui-switch" aria-label="Sound"><span class="ui-switch-knob" aria-hidden="true"></span></button>');
  });

  it("Chip: a span, or a pressable button; selected and outline looks; a remove ×", () => {
    expect(html(h(Chip, { outline: true }, "This browser"))).toBe('<span class="ui-chip is-outline"><span class="ui-chip-label">This browser</span></span>');
    const b = html(h(Chip, { selected: true, onClick: noop, n: 1 }, "Ship it"));
    expect(b).toContain('class="ui-chip is-sel" aria-pressed="true"');
    expect(b).toContain('<span class="ui-chip-n" aria-hidden="true">1</span>');
    expect(html(h(Chip, { onRemove: noop, removeLabel: "Remove web" }, "web"))).toContain('class="ui-chip-x" aria-label="Remove web"');
  });

  it("Kbd: one chip, or one per key", () => {
    expect(html(h(Kbd, null, "Esc"))).toBe('<kbd class="ui-kbd" aria-hidden="true">Esc</kbd>');
    expect(html(h(Kbd, { keys: ["⌘", "K"], label: "Command K" }))).toBe(
      '<span class="ui-kbds" role="img" aria-label="Command K"><kbd class="ui-kbd">⌘</kbd><kbd class="ui-kbd">K</kbd></span>',
    );
  });

  it("Field: icon, input, end; invalid says so", () => {
    const out = html(h(Field, { value: "99999", onChange: noop, label: "Port", invalid: true, icon: "port", end: "min" }));
    expect(out).toMatch(/^<label class="ui-field is-invalid"><svg[^]*<input type="text" class="ui-field-input" aria-invalid="true" aria-label="Port" value="99999"\/><span class="ui-field-end">min<\/span><\/label>$/);
  });

  it("Empty: the flock or an icon, a title, a line, one button", () => {
    const out = html(h(Empty, { flock: true, title: "Nothing needs you", line: "When an agent asks, it shows up here.", action: { label: "Open", onClick: noop } }));
    expect(out).toContain('data-icon="flock"');
    expect(out).toContain('<h3 class="ui-empty-title">Nothing needs you</h3>');
    expect(out).toContain('class="btn btn-secondary"');
  });
});

describe("Row and Card", () => {
  it("the help line carries the default", () => {
    expect(rowHelpText("Minutes with no output", 60)).toBe("Minutes with no output · Default: 60");
    expect(rowHelpText(undefined, "15")).toBe("Default: 15");
    expect(rowHelpText("Help")).toBe("Help");
  });

  it("a Row names the control inside it with its label and help", () => {
    const out = html(h(Row, { id: "s-sleep", label: "Sleep idle sessions", help: "Frees memory", chips: ["This browser"] }, h(Switch, { checked: false, onChange: noop })));
    const label = /<span id="([^"]+)" class="ui-row-label">Sleep idle sessions<\/span>/.exec(out)![1];
    const help = /<p id="([^"]+)" class="ui-row-help"/.exec(out)![1];
    expect(out).toContain(`aria-labelledby="${label}" aria-describedby="${help}"`);
    expect(out).toContain('id="s-sleep" class="ui-row"');
    expect(out).toContain('<span class="ui-chip is-outline"><span class="ui-chip-label">This browser</span></span>');
  });

  it("a Card: the title outside; the More options fold hidden but in the page", () => {
    const out = html(
      h(
        Card,
        { title: "Sessions", sub: "How sessions start", more: { count: 1, summary: "Environment", children: h(Row, { id: "s-env", label: "Environment" }) } },
        h(Row, { label: "Sleep" }),
      ),
    );
    expect(out.indexOf('class="ui-card-title"')).toBeLessThan(out.indexOf('class="ui-card"'));
    expect(out).toMatch(/class="ui-card-more" aria-expanded="false" aria-controls="([^"]+)"[^]*id="\1" class="ui-card-fold" hidden=""/);
    expect(out).toContain('id="s-env"');
    expect(out).toContain("More options · 1");
    expect(out).toContain("· Environment");
    expect(moreLabel()).toBe("More options");
  });

  it("a Card held open from outside shows its fold", () => {
    const out = html(h(Card, { title: "Route", moreOpen: true, more: { children: h(Row, { label: "Scheduled" }) } }));
    expect(out).toContain('aria-expanded="true"');
    expect(out).not.toContain('hidden=""');
  });
});

describe("Picker and ChipPicker markup", () => {
  it("the field shows the value, opens a listbox", () => {
    const out = html(h(Picker, { label: "Agent", items: AGENTS_IN, value: "codex", onChange: noop }));
    expect(out).toMatch(/^<button type="button" class="ui-picker" aria-haspopup="listbox" aria-expanded="false" aria-label="Codex, Agent">/);
    // The value carries an id: in a row the field is named by this value
    // and then the row's label, its name starting with the words on it
    // (SPEC §15.1, label in name; the voice screen's test).
    expect(out).toMatch(/<span id="[^"]+" class="ui-picker-value">Codex<\/span>/);
    expect(html(h(Picker, { items: AGENTS_IN, value: null, onChange: noop, placeholder: "Choose an agent" }))).toMatch(
      /<span id="[^"]+" class="ui-picker-value is-empty">Choose an agent<\/span>/,
    );
  });

  it("the open list: search first, the usable rows, the fold, the footer", () => {
    const out = html(
      h(PickerList, {
        label: "Agent",
        items: AGENTS_IN,
        unusable: UNUSABLE,
        footer: { label: "Add your own agent…", icon: "plus", onSelect: noop },
        value: "claude",
        numbered: true,
        searchPlaceholder: "Find an agent…",
        anchor: { point: { x: 0, y: 0 } },
        onPick: noop,
        onClose: noop,
      }),
    );
    const order = ['role="combobox"', ">Claude Code<", ">Goose<", ">Not installed · 38 more<", ">Add your own agent…<"].map((s) => out.indexOf(s));
    expect(order.every((i) => i > 0)).toBe(true);
    expect([...order].sort((a, b) => a - b)).toEqual(order);
    expect(out).toContain('role="listbox" aria-label="Agent"');
    expect(out.match(/role="option"/g)).toHaveLength(8);
    // The current value is checked, and the active row on open.
    expect(out).toMatch(/aria-selected="true" class="mf-mrow is-active is-checked"[^>]*aria-label="Claude Code"/);
    expect(out).toContain('<kbd class="mf-mrow-key" aria-hidden="true">1</kbd>');
  });

  it("ChipPicker: a radio group of chips with digits, then More", () => {
    const out = html(
      h(ChipPicker, {
        label: "Route",
        chips: [{ id: "none", label: "Just the agent" }, { id: "ship", label: "Ship it", icon: "route" }],
        more: [{ id: "bug", label: "Fix a bug" }],
        value: "ship",
        onChange: noop,
        preview: "5 stops · asks you once, at green CI",
      }),
    );
    expect(out).toContain('role="radiogroup" class="ui-chips" aria-label="Route"');
    expect(out).toMatch(/role="radio" aria-checked="true" aria-keyshortcuts="1" tabindex="0"[^>]*class="ui-chip is-sel"/);
    expect(out).toMatch(/aria-haspopup="listbox" aria-expanded="false" aria-label="More routes"/);
    expect(out).toContain('<p class="ui-cpick-preview">5 stops · asks you once, at green CI</p>');
    // A value from More shows on the More chip, selected.
    const picked = html(h(ChipPicker, { label: "Route", chips: [{ id: "none", label: "Just the agent" }], more: [{ id: "bug", label: "Fix a bug" }], value: "bug", onChange: noop }));
    expect(picked).toMatch(/class="ui-chip is-sel" aria-haspopup="listbox"[^>]*><span class="ui-chip-label">Fix a bug<\/span>/);
  });
});

describe("form.css: tokens only", () => {
  const css = FORM_CSS.replace(/\/\*[\s\S]*?\*\//g, "");
  it("no raw colour and no raw font size", () => {
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(css).not.toMatch(/rgba?\(/);
    expect(css).not.toMatch(/font-size:\s*\d/);
  });

  it("a switch that is on is the text colour, not the accent", () => {
    const on = /\.ui-switch\[aria-checked="true"\]\s*\{([^}]*)\}/.exec(css)![1];
    expect(on).toContain("background: var(--text)");
    expect(css).not.toMatch(/\.ui-switch[^{]*\{[^}]*--accent/);
  });

  it("the spec's sizes: field 32, chip 22 (radius 4), card radius 12, large button 36", () => {
    expect(css).toMatch(/\.ui-field \{[^}]*height: var\(--ui-field-h, var\(--field-h\)\)/);
    expect(css).toMatch(/\.ui-chip \{[^}]*height: calc\(var\(--s5\) - var\(--s1\) \/ 2\)[^}]*border-radius: var\(--r4\)/);
    expect(css).toMatch(/\.ui-card \{[^}]*border-radius: var\(--r12\)/);
    expect(css).toMatch(/\.btn\.btn-lg \{[^}]*min-height: var\(--button-h-lg\)/);
  });

  it("Compact tightens the kit under data-density", () => {
    expect(css).toMatch(/\[data-density="compact"\] \.ui-card-wrap/);
  });
});
