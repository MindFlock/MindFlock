#!/usr/bin/env python3
"""Build MindFlock's docs as a small static site, and keep docs/llms.txt current.

Standard library only. Reads the README and ``docs/*.md`` (plus
``docs/reference/*.md``), and writes plain HTML pages to a build directory
(default ``build/docs-site/``, which git ignores). Next to each page it
writes the page's raw Markdown (``reference/install.html`` beside
``reference/install.md``), and at the root ``llms.txt``: an index of the pages
with one line each, for coding agents and other tools that read Markdown.

No hosting, no deploy step, no analytics, no JavaScript: open
``build/docs-site/index.html`` in a browser. Light and dark follow the
system setting (``prefers-color-scheme``).

    uv run python scripts/build_docs_site.py                # build the site
    uv run python scripts/build_docs_site.py --out /tmp/s   # somewhere else
    uv run python scripts/build_docs_site.py --llms         # only rewrite docs/llms.txt
    uv run python scripts/build_docs_site.py --check        # exit 1 if docs/llms.txt is stale

``tests/unit/test_docs_site.py`` builds the site into a temp dir and checks
that ``docs/llms.txt`` matches what this script generates.
"""

from __future__ import annotations

import argparse
import html
import re
import shutil
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
TEMPLATE = DOCS / "site" / "template.html"
LLMS = DOCS / "llms.txt"
DEFAULT_OUT = ROOT / "build" / "docs-site"
REPO_URL = "https://github.com/MindFlock/MindFlock/blob/main/"

#: Folders under docs/ that are working notes, not docs for readers.
SKIP_DIRS = ("site", "vision", "behaviors", "schemas")

#: Pages a newcomer reads first, in order (paths relative to docs/).
START_HERE = [
    "first-session.md",
    "coming-from.md",
    "reference/overview.md",
    "reference/install.md",
    "reference/usage.md",
    "reference/privacy.md",
    "reference/results.md",
    "reference/comparison.md",
    "reference/index.md",
]

#: Design notes and manual checks an agent can skip (llms.txt "Optional").
OPTIONAL = [
    "behaviors.md",
    "desktop-update-test.md",
    "flights-loop-agent-sky.md",
    "flights-loop-agent.md",
    "flights-reopen.md",
    "queue-waits-on-workers.md",
    "pr-review-rounds.md",
]

#: One line per page for llms.txt and the site's index. A page added later
#: without an entry here gets the first sentence of its first paragraph.
SUMMARIES: Dict[str, str] = {
    "first-session.md": "A ten-minute first session: install, start one agent session, read its diff, commit, clean up.",
    "coming-from.md": "Coming from Conductor or Claude Squad: how the concepts map and how to open the worktrees you already have.",
    "ui-rules.md": "Short rules for anyone (person or agent) changing MindFlock's UI: feedback by duration, honest copy, quiet Cancel, a review rubric.",
    "reference/overview.md": "What MindFlock is and the full feature list (moved from the README).",
    "reference/install.md": "Download buttons, first launch, Windows/macOS/Linux notes, every install route, requirements, updating, uninstalling, building from source.",
    "reference/usage.md": "Quick start, how the parts fit, running the server, the terminal commands, ticket intake, notifications and phone push, extensions, files on disk.",
    "reference/privacy.md": "Everything MindFlock itself sends over the network, the honest boundary (your agent's own vendor), and running on a local model.",
    "reference/results.md": "Measured results on one developer's repository, with the method, and what the ticket pipeline itself has run.",
    "reference/comparison.md": "How MindFlock compares with cloud ticket-to-PR tools and local agent orchestrators, and when another tool fits better.",
    "reference/index.md": "Index of every doc page, and where each README section moved.",
    "accounts.md": "Auth profiles: several logins for one agent CLI, which one a session runs under, hot-swap and per-account usage.",
    "architecture.md": "System overview: a session is a git worktree plus a tmux session running an agent CLI; components, data flow, files on disk.",
    "behaviors.md": "Design contract (2026-11-03) for showing Verify on the Canvas (formerly the Overview, before that the Sky); superseded in parts by Verify's own agent.",
    "cli.md": "The mindflock command: serve, init, doctor, update, uninstall, devices, and the session commands (new, ls, attach, msg, close, delete).",
    "configuration.md": "Where settings live (settings.json, config.toml, environment variables) and every key and variable.",
    "desktop-update-test.md": "A manual, about ten-minute check that the packaged desktop app updates itself.",
    "desktop-updates.md": "How the packaged desktop app updates itself and its engine.",
    "development.md": "Developer guide: setup with uv, the test suite, project layout, the preview tool, known issues.",
    "devices-anywhere.md": "Reaching your own computers without Tailscale.",
    "devices.md": "Your computers, your phone and other people: the two kinds of trust and where each is set.",
    "epics.md": "Starting a Shortcut epic with one lead agent that splits it into workers.",
    "extensions.md": "Extension seams: shell hooks, the /api/events WebSocket, in-process Python addons, and extensions with their own UI (Addon API v3).",
    "flights-loop-agent-sky.md": "Design notes: looping a route back to the agent, and easier loop wires on the Canvas.",
    "flights-loop-agent.md": "Design notes: a Loop stop that goes back to the session's agent.",
    "flights-reopen.md": "Design notes: what happens to a session's route when the session is closed and reopened.",
    "flights.md": "Routes: the stops a piece of work goes through until it is merged; using them, saved routes, and the contract the code is built on.",
    "followups.md": "Follow-ups: something you changed plus the question you need answered about it later, checked on a schedule.",
    "herdr.md": "Running sessions in herdr instead of tmux on Linux and macOS: the setting, what differs, how it works.",
    "ingestion-pipeline.md": "The ticket and PR intake pipeline: polling the trackers, filters, dedup state, provisioning, the test-cache refresher.",
    "mcp.md": "The MindFlock MCP server: 54 tools that let agents list, read, message and spawn other sessions, with scopes and a worked example.",
    "peer-link.md": "Peer links: pair-coding with another MindFlock user through a one-time code and a sandboxed shared folder.",
    "placement.md": "Placement: which of your computers runs a session — the capability report, scoring with a reason, Auto for every start, moving a running session, and the seam with fair-share.",
    "people.md": "People: who is behind a MindFlock server's credentials, and what each person may do.",
    "pr-review-rounds.md": "Design notes: how PR intake handles further rounds of review comments on your own PRs.",
    "providers.md": "Providers: how each agent CLI is launched, resumed and read, the 44 bundled CLIs, and adding one with a TOML file.",
    "queue-waits-on-workers.md": "Design notes: the prompt queue waits while an orchestrator's workers run.",
    "scheduling.md": "Scheduling on one machine: fair CPU share between sessions (heavy work steps back, new work gets room), soft memory caps, admission that follows measured headroom, and the seam with device placement.",
    "session-engine.md": "The session engine: lifecycle, git worktrees, tmux and PTY, provisioned workspaces, the launch gate.",
    "team-runs.md": "Team runs: several tickets or task lines at once, each carried as far as you choose (commit, push, PR, merge).",
    "vocabulary.md": "The words the UI, docs, voice and CLI use for people (session, route, stop, Needs you, the Canvas), one word for one thing.",
    "voice-assistant.md": "The voice assistant: talk to MindFlock itself to open screens, switch sessions and start work.",
    "voice-wake.md": 'The wake word: the desktop app and phone page listening for "MindFlock".',
    "web-api.md": "The HTTP and WebSocket API reference.",
    "web-ui.md": "The web UI guide: Terminals, Routes and the Canvas, Needs you, tiles and tabs, New and Incoming, Verify, Settings, the phone page and voice.",
    "windows.md": "MindFlock on native Windows: no WSL or tmux, ConPTY sessions and Git for Windows.",
}


# --------------------------------------------------------------------------- #
# Pages
# --------------------------------------------------------------------------- #


def doc_pages() -> List[str]:
    """Doc pages as paths relative to docs/, sorted."""
    out = []
    for p in sorted(DOCS.rglob("*.md")):
        rel = p.relative_to(DOCS)
        if rel.parts[0] in SKIP_DIRS or len(rel.parts) > 2:
            continue
        out.append(rel.as_posix())
    return out


def page_title(text: str, fallback: str) -> str:
    for line in text.splitlines():
        if line.startswith("# "):
            return strip_inline(line[2:].strip())
    return fallback


def first_sentence(text: str) -> str:
    """The first sentence of a page's first prose paragraph."""
    para: List[str] = []
    lines = text.splitlines()
    for line in lines[1:]:
        s = line.strip()
        if not para:
            if not s or s.startswith(("#", "```", "|", "<", "---", "- [", "!")):
                continue
        if para and not s:
            break
        para.append(s.lstrip("> ").strip())
    joined = strip_inline(" ".join(para))
    return re.split(r"(?<=[.!?])\s+(?=[A-Z`*])", joined)[0] if joined else ""


def strip_inline(text: str) -> str:
    """Markdown inline syntax → plain text (for titles and summaries)."""
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"[*_]{2}([^*_]+)[*_]{2}", r"\1", text)
    text = text.replace("`", "")
    return re.sub(r"\s+", " ", text).strip()


def summary(rel: str, text: str) -> str:
    return SUMMARIES.get(rel) or first_sentence(text) or page_title(text, rel)


def pitch() -> str:
    """The README's pitch sentence: its first bold line."""
    for line in (ROOT / "README.md").read_text(encoding="utf-8").splitlines():
        m = re.fullmatch(r"\*\*(.+)\*\*", line.strip())
        if m:
            return m.group(1)
    raise SystemExit("README.md has no bold pitch line")


def llms_txt() -> str:
    pages = doc_pages()
    texts = {rel: (DOCS / rel).read_text(encoding="utf-8") for rel in pages}

    def line(rel: str) -> str:
        return "- [%s](%s): %s" % (
            page_title(texts[rel], rel),
            rel,
            summary(rel, texts[rel]),
        )

    start = [r for r in START_HERE if r in texts]
    optional = [r for r in OPTIONAL if r in texts]
    rest = [r for r in pages if r not in start and r not in optional]
    out = [
        "# MindFlock",
        "",
        "> " + pitch(),
        "",
        "MindFlock runs coding-agent CLIs side by side on your own machine, each session in its own git",
        "worktree, steered from a desktop app, a browser, a phone page and voice. Paths below are relative to",
        "the repository's docs/ folder; every page is plain Markdown. Generated by scripts/build_docs_site.py.",
        "",
        "## Start here",
        "",
        *[line(r) for r in start],
        "",
        "## Docs",
        "",
        *[line(r) for r in rest],
        "",
        "## Optional",
        "",
        *[line(r) for r in optional],
        "",
    ]
    return "\n".join(out)


# --------------------------------------------------------------------------- #
# Markdown → HTML (the subset these docs use)
# --------------------------------------------------------------------------- #

_INLINE_TAGS = "a|b|br|code|del|details|div|em|i|img|ins|kbd|mark|p|picture|s|small|source|span|strong|sub|summary|sup|u"
_TAG_RE = re.compile(r"</?(?:%s)\b[^<>]*>" % _INLINE_TAGS, re.IGNORECASE)
_BLOCK_HTML = re.compile(
    r"^\s*</?(?:div|picture|details|summary|p|table|img|source|br|sub)\b", re.IGNORECASE
)


def slugify(text: str, seen: Dict[str, int]) -> str:
    """GitHub's heading anchor: lowercase, punctuation dropped, spaces → '-'."""
    s = strip_inline(re.sub(r"<[^>]+>", "", text)).lower()
    s = re.sub(r"[^\w\- ]", "", s, flags=re.UNICODE).replace(" ", "-")
    n = seen.get(s, 0)
    seen[s] = n + 1
    return s if n == 0 else "%s-%d" % (s, n)


class Renderer:
    """Renders one page. ``rel`` is its path in the site ('reference/x.md');
    ``src_dir`` is the Markdown file's own folder relative to the repo root,
    used to resolve its relative links."""

    def __init__(self, rel: str, src_dir: str, site_pages: set):
        self.rel = rel
        self.src_dir = src_dir
        self.site_pages = site_pages
        self.seen: Dict[str, int] = {}
        self.headings: List[Tuple[int, str, str]] = []
        self._stash: List[str] = []

    # -- links ---------------------------------------------------------- #
    def href(self, url: str) -> str:
        if (
            re.match(r"^[a-z][a-z0-9+.-]*:", url)
            or url.startswith("#")
            or url.startswith("//")
        ):
            return url
        path, _, frag = url.partition("#")
        # Resolve against the source file's folder, relative to the repo root.
        parts: List[str] = [p for p in self.src_dir.split("/") if p]
        for seg in path.split("/"):
            if seg in ("", "."):
                continue
            if seg == "..":
                if parts:
                    parts.pop()
                continue
            parts.append(seg)
        target = "/".join(parts)
        frag = ("#" + frag) if frag else ""
        if target == "README.md":
            site_target = "index.html"
        elif target.startswith("docs/") and target[5:] in self.site_pages:
            site_target = target[5:-3] + ".html"
        elif target.startswith("docs/") and target.rstrip("/") == "docs/schemas":
            return REPO_URL + target + frag  # the folder has no page of its own
        elif (
            target.startswith("docs/")
            and (DOCS / target[5:]).is_file()
            and not target.endswith(".md")
        ):
            site_target = target[5:]  # an image or other asset copied into the site
        else:
            return REPO_URL + target + frag  # outside the site: the file on GitHub
        return relpath(site_target, self.rel) + frag

    # -- inline --------------------------------------------------------- #
    def inline(self, text: str) -> str:
        out: List[str] = []
        pos = 0
        for m in re.finditer(r"(`+)(.+?)\1", text):
            out.append(self._inline_text(text[pos : m.start()]))
            out.append("<code>%s</code>" % html.escape(m.group(2).strip(), quote=False))
            pos = m.end()
        out.append(self._inline_text(text[pos:]))
        return "".join(out)

    def _inline_text(self, text: str) -> str:
        # One stash per page, so link text that already holds a stashed tag
        # (a nested call) restores from the same list.
        stash = self._stash

        def keep(s: str) -> str:
            stash.append(s)
            return "\x00%d\x00" % (len(stash) - 1)

        text = _TAG_RE.sub(lambda m: keep(self._html_tag(m.group(0))), text)
        text = re.sub(
            r"!\[([^\]]*)\]\(([^)\s]+)\)",
            lambda m: keep(
                '<img alt="%s" src="%s">'
                % (html.escape(m.group(1)), html.escape(self.href(m.group(2))))
            ),
            text,
        )
        text = re.sub(
            r"\[([^\]]+)\]\(([^)\s]+)\)",
            lambda m: keep(
                '<a href="%s">%s</a>'
                % (html.escape(self.href(m.group(2))), self._inline_text(m.group(1)))
            ),
            text,
        )
        text = re.sub(
            r"<(https?://[^>\s]+)>",
            lambda m: keep('<a href="%s">%s</a>' % (m.group(1), m.group(1))),
            text,
        )
        text = html.escape(text, quote=False)
        text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
        text = re.sub(
            r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", text
        )
        text = re.sub(r"(?<![\w_])_(?!\s)(.+?)(?<!\s)_(?![\w_])", r"<em>\1</em>", text)
        text = re.sub(r"~~(.+?)~~", r"<del>\1</del>", text)
        while "\x00" in text:
            text = re.sub(r"\x00(\d+)\x00", lambda m: stash[int(m.group(1))], text)
        return text

    def _html_tag(self, tag: str) -> str:
        """Pass an allowed tag through, with its src/srcset/href rewritten."""
        return re.sub(
            r'\b(src|srcset|href)="([^"]+)"',
            lambda m: '%s="%s"' % (m.group(1), html.escape(self.href(m.group(2)))),
            tag,
        )

    # -- blocks --------------------------------------------------------- #
    def render(self, text: str) -> str:
        return self.blocks(text.replace("\t", "    ").splitlines())

    def blocks(self, lines: List[str]) -> str:
        out: List[str] = []
        i = 0
        n = len(lines)
        while i < n:
            line = lines[i]
            s = line.strip()
            if not s:
                i += 1
                continue
            fence = re.match(r"^(\s*)(`{3,}|~{3,})\s*([\w+-]*)", line)
            if fence:
                marker, lang = fence.group(2), fence.group(3)
                body: List[str] = []
                i += 1
                while i < n and not lines[i].strip().startswith(marker):
                    body.append(
                        lines[i][len(fence.group(1)) :]
                        if lines[i].startswith(fence.group(1))
                        else lines[i]
                    )
                    i += 1
                i += 1
                cls = ' class="language-%s"' % lang if lang else ""
                out.append(
                    "<pre><code%s>%s</code></pre>"
                    % (cls, html.escape("\n".join(body), quote=False))
                )
                continue
            h = re.match(r"^(#{1,6})\s+(.*?)\s*#*\s*$", line)
            if h:
                level = len(h.group(1))
                anchor = slugify(h.group(2), self.seen)
                self.headings.append((level, anchor, strip_inline(h.group(2))))
                out.append(
                    '<h%d id="%s">%s</h%d>'
                    % (level, anchor, self.inline(h.group(2)), level)
                )
                i += 1
                continue
            if re.match(r"^\s*([-*_])(\s*\1){2,}\s*$", line):
                out.append("<hr>")
                i += 1
                continue
            if (
                s.startswith("|")
                and i + 1 < n
                and re.match(r"^\s*\|?\s*:?-{2,}", lines[i + 1])
            ):
                rows = [line]
                i += 2
                while i < n and lines[i].strip().startswith("|"):
                    rows.append(lines[i])
                    i += 1
                out.append(self.table(rows))
                continue
            if s.startswith(">"):
                quote: List[str] = []
                while i < n and lines[i].strip().startswith(">"):
                    quote.append(re.sub(r"^\s*>\s?", "", lines[i]))
                    i += 1
                out.append("<blockquote>%s</blockquote>" % self.blocks(quote))
                continue
            if re.match(r"^\s*([-*+]|\d+[.)])\s+", line):
                i = self.list_block(lines, i, out)
                continue
            if _BLOCK_HTML.match(line):
                chunk: List[str] = []
                while i < n and lines[i].strip():
                    chunk.append(lines[i])
                    i += 1
                out.append(self._inline_html_block("\n".join(chunk)))
                continue
            para: List[str] = []
            while i < n and lines[i].strip() and not self._starts_block(lines, i):
                para.append(lines[i].strip())
                i += 1
            if not para:  # a line that looked like a block but was not one
                para.append(lines[i].strip())
                i += 1
            out.append("<p>%s</p>" % self.inline("\n".join(para)))
        return "\n".join(out)

    def _inline_html_block(self, chunk: str) -> str:
        """An HTML block: tags pass through, text between them is Markdown."""
        parts = re.split(r"(<[^<>]+>)", chunk)
        return "".join(
            (
                self._html_tag(p)
                if p.startswith("<") and _TAG_RE.fullmatch(p)
                else self.inline(p) if p.strip() else p
            )
            for p in parts
        )

    def _starts_block(self, lines: List[str], i: int) -> bool:
        line = lines[i]
        s = line.strip()
        return bool(
            re.match(r"^(#{1,6})\s", line)
            or re.match(r"^\s*(`{3,}|~{3,})", line)
            or s.startswith(">")
            or re.match(r"^\s*([-*+]|\d+[.)])\s+", line)
            or (
                s.startswith("|")
                and i + 1 < len(lines)
                and re.match(r"^\s*\|?\s*:?-{2,}", lines[i + 1])
            )
            or _BLOCK_HTML.match(line)
        )

    def list_block(self, lines: List[str], i: int, out: List[str]) -> int:
        first = re.match(r"^(\s*)([-*+]|\d+[.)])\s+", lines[i])
        assert first
        base = len(first.group(1))
        ordered = first.group(2)[0].isdigit()
        items: List[List[str]] = []
        n = len(lines)
        while i < n:
            m = re.match(r"^(\s*)([-*+]|\d+[.)])(\s+)(.*)$", lines[i])
            if m and len(m.group(1)) == base and (m.group(2)[0].isdigit()) == ordered:
                content_indent = len(m.group(1)) + len(m.group(2)) + len(m.group(3))
                item = [m.group(4)]
                i += 1
                while i < n:
                    nxt = lines[i]
                    if not nxt.strip():
                        # A blank line ends the item unless the next line is indented under it.
                        j = i + 1
                        if (
                            j < n
                            and lines[j].strip()
                            and len(lines[j]) - len(lines[j].lstrip()) >= content_indent
                        ):
                            item.append("")
                            i += 1
                            continue
                        break
                    ind = len(nxt) - len(nxt.lstrip())
                    if ind >= content_indent:
                        item.append(nxt[content_indent:])
                    elif re.match(r"^\s*([-*+]|\d+[.)])\s+", nxt) or self._starts_block(
                        lines, i
                    ):
                        break
                    else:
                        item.append(nxt.strip())  # lazy continuation
                    i += 1
                items.append(item)
                # A blank line between items keeps the list going.
                if i < n and not lines[i].strip():
                    j = i + 1
                    if j < n:
                        m2 = re.match(r"^(\s*)([-*+]|\d+[.)])\s+", lines[j])
                        if m2 and len(m2.group(1)) == base:
                            i = j
                            continue
                continue
            break
        tag = "ol" if ordered else "ul"
        rendered = []
        for item in items:
            body = self.blocks(item)
            if body.startswith("<p>") and body.count("<p>") == 1:
                body = body[3:].replace("</p>", "", 1)
            rendered.append("<li>%s</li>" % body)
        out.append("<%s>\n%s\n</%s>" % (tag, "\n".join(rendered), tag))
        return i

    def table(self, rows: List[str]) -> str:
        def cells(row: str) -> List[str]:
            row = row.strip()
            if row.startswith("|"):
                row = row[1:]
            if row.endswith("|") and not row.endswith("\\|"):
                row = row[:-1]
            out, cur, tick = [], "", False
            k = 0
            while k < len(row):
                c = row[k]
                if c == "\\" and k + 1 < len(row) and row[k + 1] == "|":
                    cur += "|"
                    k += 2
                    continue
                if c == "`":
                    tick = not tick
                if c == "|" and not tick:
                    out.append(cur.strip())
                    cur = ""
                else:
                    cur += c
                k += 1
            out.append(cur.strip())
            return out

        head = "".join("<th>%s</th>" % self.inline(c) for c in cells(rows[0]))
        body = "\n".join(
            "<tr>%s</tr>" % "".join("<td>%s</td>" % self.inline(c) for c in cells(r))
            for r in rows[1:]
        )
        return (
            "<table>\n<thead><tr>%s</tr></thead>\n<tbody>\n%s\n</tbody>\n</table>"
            % (head, body)
        )


def relpath(target: str, from_page: str) -> str:
    """``target`` (site path) as seen from the page at ``from_page``."""
    depth = from_page.count("/")
    return "../" * depth + target


# --------------------------------------------------------------------------- #
# Site
# --------------------------------------------------------------------------- #


def build(out: Path) -> List[Path]:
    template = TEMPLATE.read_text(encoding="utf-8")
    pages = doc_pages()
    site_pages = set(pages)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    written: List[Path] = []
    texts = {rel: (DOCS / rel).read_text(encoding="utf-8") for rel in pages}
    entries = [
        ("index.md", "README.md", (ROOT / "README.md").read_text(encoding="utf-8"), "")
    ]
    entries += [
        (
            rel,
            "docs/" + rel,
            texts[rel],
            "docs/" + rel.rsplit("/", 1)[0] if "/" in rel else "docs",
        )
        for rel in pages
    ]

    def nav(current: str) -> str:
        groups = [
            ("Start here", ["index.md"] + [r for r in START_HERE if r in site_pages]),
            ("Docs", [r for r in pages if r not in START_HERE and r not in OPTIONAL]),
            ("Notes", [r for r in OPTIONAL if r in site_pages]),
        ]
        parts = []
        for name, rels in groups:
            items = []
            for r in rels:
                title = "MindFlock" if r == "index.md" else page_title(texts[r], r)
                cur = ' aria-current="page"' if r == current else ""
                items.append(
                    '<li><a href="%s"%s>%s</a></li>'
                    % (relpath(r[:-3] + ".html", current), cur, html.escape(title))
                )
            parts.append("<h2>%s</h2>\n<ul>\n%s\n</ul>" % (name, "\n".join(items)))
        return "\n".join(parts)

    for rel, src, text, src_dir in entries:
        r = Renderer(rel, src_dir if rel != "index.md" else "", site_pages)
        body = r.render(text)
        title = (
            "MindFlock"
            if rel == "index.md"
            else page_title(text, rel) + " · MindFlock docs"
        )
        raw_name = rel.rsplit("/", 1)[-1]
        page = (
            template.replace("{{title}}", html.escape(title))
            .replace("{{root}}", relpath("", rel))
            .replace("{{nav}}", nav(rel))
            .replace("{{raw}}", raw_name)
            .replace("{{source}}", REPO_URL + src)
            .replace("{{content}}", body)
        )
        dest = out / (rel[:-3] + ".html")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(page, encoding="utf-8")
        (out / rel).write_text(text, encoding="utf-8")  # the raw Markdown beside it
        written.append(dest)

    # Images and other assets the pages point at.
    for asset in DOCS.rglob("*"):
        rel_a = asset.relative_to(DOCS)
        if (
            asset.is_file()
            and asset.suffix.lower()
            in (".png", ".gif", ".jpg", ".jpeg", ".svg", ".webp")
            and rel_a.parts[0] not in SKIP_DIRS
        ):
            dest = out / rel_a
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(asset, dest)
    # The published JSON Schemas (scripts/gen_schemas.py).
    for schema in sorted((DOCS / "schemas").glob("*.json")):
        dest = out / "schemas" / schema.name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(schema, dest)
    (out / "llms.txt").write_text(llms_txt(), encoding="utf-8")
    return written


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(
        description="Build MindFlock's docs as static HTML (stdlib only)."
    )
    ap.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help="build directory (default: build/docs-site)",
    )
    ap.add_argument("--llms", action="store_true", help="only rewrite docs/llms.txt")
    ap.add_argument(
        "--check", action="store_true", help="exit 1 if docs/llms.txt is stale"
    )
    args = ap.parse_args(argv)
    text = llms_txt()
    if args.check:
        if not LLMS.exists() or LLMS.read_text(encoding="utf-8") != text:
            print(
                "docs/llms.txt is stale: run `uv run python scripts/build_docs_site.py --llms`",
                file=sys.stderr,
            )
            return 1
        return 0
    if LLMS.read_text(encoding="utf-8") != text if LLMS.exists() else True:
        LLMS.write_text(text, encoding="utf-8")
        print("wrote docs/llms.txt")
    if args.llms:
        return 0
    written = build(args.out)
    print("built %d pages in %s" % (len(written), args.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
