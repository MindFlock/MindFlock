/** The list dialogs' header box ("Select every row shown") with no row on
 *  screen selects nothing: it is disabled then, not a box that ignores the
 *  press (the press-everything sweep, T-124, pressed it in an empty
 *  Recently closed and nothing happened). */

import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { SelectAllCheck } from "../components/dialogs/rowSelect";
import { src as source } from "./sourceText";

const box = (props: { disabled?: boolean }) =>
  renderToStaticMarkup(createElement(SelectAllCheck, { state: "none", onChange: () => {}, label: "Select every row shown", ...props }));

describe("Select every row shown", () => {
  it("is disabled when asked, enabled otherwise", () => {
    expect(box({ disabled: true })).toMatch(/<input[^>]*disabled=""/);
    expect(box({})).not.toMatch(/disabled/);
  });

  it("Recently closed disables it while no row is shown", () => {
    const src = source("components/dialogs/RecentDialog.tsx");
    const at = src.indexOf("<SelectAllCheck");
    expect(src.slice(at, at + 220)).toMatch(/disabled=\{!shown\.length\}/);
  });
});
