"""scripts/build_docs_site.py: stdlib only, builds a plain static site, and
docs/llms.txt matches what it generates.

The build goes to a temp dir here; the real output dir (build/docs-site/) is
gitignored and never committed.
"""

from __future__ import annotations

import ast
import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "build_docs_site.py"


def _load():
    spec = importlib.util.spec_from_file_location("build_docs_site", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules["build_docs_site"] = mod
    spec.loader.exec_module(mod)
    return mod


SITE = _load()


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("site") / "docs-site"
    SITE.build(out)
    return out


# --- llms.txt --------------------------------------------------------------- #


def test_committed_llms_txt_is_current():
    committed = (ROOT / "docs" / "llms.txt").read_text(encoding="utf-8")
    assert (
        committed == SITE.llms_txt()
    ), "docs/llms.txt is stale: run `uv run python scripts/build_docs_site.py --llms`"


def test_check_flag_passes_on_a_clean_tree():
    assert SITE.main(["--check"]) == 0


def test_llms_txt_lists_every_page_once_with_a_summary():
    text = SITE.llms_txt()
    links = re.findall(r"^- \[[^\]]+\]\(([^)]+)\): (.+)$", text, re.MULTILINE)
    paths = [p for p, _ in links]
    assert sorted(paths) == sorted(SITE.doc_pages())
    assert len(paths) == len(set(paths))
    for path, summary in links:
        assert (ROOT / "docs" / path).is_file(), path
        assert len(summary) > 15, path


def test_llms_txt_leads_with_the_readme_pitch_verbatim():
    text = SITE.llms_txt()
    assert text.startswith("# MindFlock\n\n> ")
    pitch = "A private flock of AI coding agents — started by your ticket queue, merged by you."
    assert "> " + pitch + "\n" in text
    assert "**" + pitch + "**" in (ROOT / "README.md").read_text(encoding="utf-8")


def test_no_summary_names_a_missing_page():
    pages = set(SITE.doc_pages())
    stale = [
        p
        for p in list(SITE.SUMMARIES) + SITE.START_HERE + SITE.OPTIONAL
        if p not in pages
    ]
    assert stale == []


# --- the script itself ------------------------------------------------------ #


def test_script_imports_only_the_standard_library():
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    names.discard("__future__")
    assert names <= set(sys.stdlib_module_names), names - set(sys.stdlib_module_names)


def test_template_is_plain_and_follows_the_system_theme():
    tpl = (ROOT / "docs" / "site" / "template.html").read_text(encoding="utf-8")
    assert "prefers-color-scheme: dark" in tpl
    assert "<script" not in tpl.lower()
    assert not re.search(
        r"https?://", tpl
    ), "the template loads nothing from the network"
    for slot in ("{{title}}", "{{nav}}", "{{content}}", "{{raw}}", "{{root}}"):
        assert slot in tpl


# --- the built site --------------------------------------------------------- #


def test_every_page_is_built_with_its_raw_markdown(built):
    assert (built / "index.html").is_file()
    assert (built / "llms.txt").read_text(encoding="utf-8") == SITE.llms_txt()
    for rel in SITE.doc_pages():
        assert (built / (rel[:-3] + ".html")).is_file(), rel
        assert (built / rel).read_text(encoding="utf-8") == (
            ROOT / "docs" / rel
        ).read_text(encoding="utf-8")


def test_built_pages_have_no_scripts_or_trackers(built):
    for page in built.rglob("*.html"):
        html = page.read_text(encoding="utf-8").lower()
        assert "<script" not in html, page.name
        assert "<iframe" not in html, page.name


def _ids(html: str) -> set:
    return set(re.findall(r'\bid="([^"]+)"', html))


def test_internal_links_and_anchors_resolve(built):
    """Every link between site pages, on every page (README and all of
    docs/), lands on a page that exists, and on a heading that exists when it
    names one. The site's heading ids follow GitHub's, so a link that breaks
    here is broken on GitHub too."""
    cache = {}
    broken = []
    for page in sorted(built.rglob("*.html")):
        html = page.read_text(encoding="utf-8")
        cache[page] = html
        for href in re.findall(r'\bhref="([^"]+)"', html):
            if re.match(r"^[a-z][a-z0-9+.-]*:", href) or href.startswith("//"):
                continue
            path, _, frag = href.partition("#")
            target = (page.parent / path).resolve() if path else page
            if not target.exists():
                broken.append("%s -> %s" % (page.relative_to(built), href))
                continue
            if frag and target.suffix == ".html":
                if target not in cache:
                    cache[target] = target.read_text(encoding="utf-8")
                if frag not in _ids(cache[target]):
                    broken.append(
                        "%s -> %s (no such heading)" % (page.relative_to(built), href)
                    )
    assert broken == []


def test_every_in_page_link_in_docs_lands_on_a_heading():
    """A `[text](#anchor)` link in any Markdown file under docs/ (the pages
    the site skips too) names a heading of its own page, by GitHub's anchor,
    or an explicit `<a id>`. Two in web-ui.md once pointed at a Schedule
    heading that had moved."""
    broken = []
    for md in sorted((ROOT / "docs").rglob("*.md")):
        text = re.sub(r"```.*?```", "", md.read_text(encoding="utf-8"), flags=re.S)
        seen: dict = {}
        ids = {
            SITE.slugify(h, seen)
            for h in re.findall(r"^#{1,6}\s+(.+?)\s*#*\s*$", text, re.M)
        }
        ids |= set(re.findall(r'<a\s+(?:id|name)="([^"]+)"', text))
        for anchor in re.findall(r"\]\(#([^)\s]+)\)", text):
            if anchor not in ids:
                broken.append("%s -> #%s" % (md.relative_to(ROOT), anchor))
    assert broken == []


def test_images_are_copied(built):
    html = (built / "index.html").read_text(encoding="utf-8")
    for src in re.findall(r'\bsrc(?:set)?="([^"\s]+)"', html):
        if src.startswith("http"):
            continue
        assert (built / src).is_file(), src


# --- the Markdown converter ------------------------------------------------- #


def _render(md: str, rel: str = "x.md") -> str:
    return SITE.Renderer(rel, "docs", set(SITE.doc_pages())).render(md)


def test_headings_get_github_anchors():
    html = _render(
        "# Hello, World!\n\n## Configuration & state\n\n## Configuration & state\n"
    )
    assert 'id="hello-world"' in html
    assert 'id="configuration--state"' in html
    assert 'id="configuration--state-1"' in html


def test_code_is_escaped_and_tables_render():
    html = _render(
        "```bash\necho <hi> && x\n```\n\n| a | b |\n|---|---|\n| `x\\|y` | <sub>s</sub> |\n"
    )
    assert "echo &lt;hi&gt; &amp;&amp; x" in html
    assert "<table>" in html and "<td><code>x|y</code></td>" in html
    assert "<sub>s</sub>" in html


def test_links_between_docs_become_html_and_others_go_to_github():
    html = _render(
        "[a](mcp.md#the-tools) [b](../backend/cli.py) [c](https://example.com)",
        "reference/x.md",
    )
    assert 'href="../mcp.html#the-tools"' in html
    assert (
        'href="https://github.com/MindFlock/MindFlock/blob/main/backend/cli.py"' in html
    )
    assert 'href="https://example.com"' in html


def test_text_that_looks_like_a_tag_is_escaped():
    assert "&lt;title&gt;" in _render("Send it to <title> now.")


def test_nested_lists():
    html = _render("- one\n  - inner\n- two\n\n1. first\n2. second\n")
    assert html.count("<ul>") == 2 and "<ol>" in html
    assert "<li>inner</li>" in html
