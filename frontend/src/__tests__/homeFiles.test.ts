// A picture sent from Home's field (its Shared files code in the words,
// `file:2wt2`) shows in the thread as its chip where the code stands: its
// small picture and its name, opening it; never the bare code.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { codeParts, TextWithFiles } from "../components/home/HomeFiles";
import { EntryView } from "../components/home/HomeThread";
import type { HomeEntry } from "../components/home/homeApi";
import type { HubItem } from "../lib/hub";

const PIC: HubItem = {
  id: "2wt2",
  ref: "file:2wt2",
  name: "login-error.png",
  kind: "image",
  mime: "image/png",
  size: 48_000,
  sha256: "",
  by: "you",
  by_name: "",
  added: 0,
  used: 0,
  note: "",
  pinned: false,
  textual: false,
  preview: "",
  path: "/x/login-error.png",
  expires: null,
};

function withHub(node: ReturnType<typeof createElement>, items: HubItem[] = [PIC], guest = false): string {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
  client.setQueryData(["config"], { guest });
  client.setQueryData(["hub"], { items });
  client.setQueryData(["hub-devices"], { devices: [] });
  return renderToStaticMarkup(createElement(QueryClientProvider, { client }, node));
}

function entry(text: string, files: HomeEntry["files"] = []): HomeEntry {
  return {
    id: "h1",
    at: 1_798_572_502,
    from: { computer: "laptop", this_computer: true, via: "home" },
    text,
    mode: "ask",
    files,
    legs: [],
    reply: null,
    state: "working",
  };
}

describe("a picture in Home's thread", () => {
  it("cuts the words at each code, either prefix, a device part kept; file:line stays words", () => {
    expect(codeParts("why does this fail file:2wt2 on login?")).toEqual([
      { text: "why does this fail " },
      { text: "file:2wt2", code: "file:2wt2" },
      { text: " on login?" },
    ]);
    expect(codeParts("see file@mac-mini:K7M2").map((p) => p.code)).toEqual([undefined, "file@mac-mini:k7m2"]);
    expect(codeParts("open file:line and a/file:2wt2")).toEqual([{ text: "open file:line and a/file:2wt2" }]);
  });

  it("draws the chip where the code stands: its picture, its name, opening it; never the bare code", () => {
    const html = withHub(createElement(EntryView, { entry: entry("why does this fail file:2wt2 on login?") }));
    expect(html).toContain('class="home-chip"');
    expect(html).toContain('src="/api/hub/items/2wt2/raw"');
    expect(html).toContain(">login-error.png<");
    expect(html).toContain('href="/api/hub/items/2wt2/raw"');
    expect(html).not.toMatch(/>[^<]*file:2wt2[^<]*</); // the code is not shown as text
    const at = html.indexOf("home-chip");
    expect(html.indexOf("why does this fail")).toBeLessThan(at);
    expect(html.indexOf(" on login?")).toBeGreaterThan(at);
  });

  it("has its name from the entry when Shared files can't be read here (a guest)", () => {
    const html = withHub(
      createElement(TextWithFiles, { text: "file:2wt2", files: [{ name: "login-error.png", path: "", code: "file:2wt2", kind: "image" }] }),
      [],
      true,
    );
    expect(html).toContain(">login-error.png<");
    expect(html).not.toContain("<img");
    expect(html).not.toContain("<a ");
  });

  it("says so when it is no longer in Shared files", () => {
    const html = withHub(createElement(TextWithFiles, { text: "file:9zzz" }), []);
    expect(html).toContain("home-chip is-unknown");
    expect(html).toContain("file:9zzz · not in Shared files");
  });

  it("a code's file is not listed twice: the path list keeps only files without a code", () => {
    const html = withHub(
      createElement(EntryView, {
        entry: entry("file:2wt2", [
          { name: "login-error.png", path: "/x/login-error.png", code: "file:2wt2", kind: "image" },
          { name: "notes.txt", path: "/x/notes.txt" },
        ]),
      }),
    );
    expect(html.match(/login-error\.png/g)?.length).toBe(2); // the chip's name and its title only
    expect(html).toContain("home-files");
    expect(html).toContain("notes.txt");
  });

  it("words with no code render plain, with nothing fetched (no provider needed)", () => {
    expect(renderToStaticMarkup(createElement(TextWithFiles, { text: "how is api-auth doing?" }))).toBe("how is api-auth doing?");
  });
});
