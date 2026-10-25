"""The generated pages: one per server, one per command, and nothing hand-typed.

A page per capability is only worth publishing if it cannot drift from the
code. These tests assert the three ways that drift has actually happened here:
a count typed into prose that was true once, a section whose regex matched
nothing and published an empty heading, and a page that claims something no
registry backs. They also assert the things a search or answer engine needs and
that nothing on the page quietly fails: one title per page, a description that
is a whole sentence, an anchor on every heading, a breadcrumb that matches the
one the reader sees, and a link that resolves.
"""
import json
import os
import re
import sys

import pytest

from taxagent.application.bootstrap import PROJECT_ROOT
from taxagent.console import use_cases as uc
from taxagent.console.inventory import inventory
from taxagent.gateway import command_registry as registry

sys.path.insert(0, os.path.join(PROJECT_ROOT, "scripts"))
import build_site  # noqa: E402
import site_pages  # noqa: E402

SITE_URL = build_site.SITE_URL

#: Numbers spelled out. "Nine MCP servers" is as stale as "9" when a tenth
#: ships, and prose is where every count that went wrong here was written.
WORDS = {word: value + 1 for value, word in enumerate(
    "one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}

SUPERLATIVE = re.compile(
    r"\b(best|top \d|number one|#1|leading|most advanced|unrivalled|unrivaled|"
    r"world.class|industry.leading)\b", re.I)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    out = tmp_path_factory.mktemp("pages")
    build_site.build_site(str(out))
    return str(out)


@pytest.fixture(scope="module")
def context():
    return build_site.page_context()


@pytest.fixture(scope="module")
def pages(built, context):
    found = []
    for page in site_pages.build_pages(context):
        name = page.path + "index.html" if page.path.endswith("/") else page.path
        rendered = open(os.path.join(built, *name.split("/")), encoding="utf-8").read()
        found.append((page, rendered))
    return found


def _page(pages, path):
    for page, rendered in pages:
        if page.path == path:
            return page, rendered
    raise AssertionError(f"no page at {path}")


def _graph(rendered):
    block = re.search(r'<script type="application/ld\+json">(.*?)</script>',
                      rendered, re.S)
    assert block, "no structured data on the page"
    return json.loads(block.group(1))["@graph"]


def _node(rendered, kind):
    return next((n for n in _graph(rendered) if n["@type"] == kind), None)


def _visible(rendered):
    text = re.sub(r"<script.*?</script>", " ", rendered, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return " ".join(text.replace("&amp;", "&").replace("&middot;", "·")
                    .replace("&rarr;", "->").replace("&mdash;", "—")
                    .replace("&sect;", "§").replace("&rsquo;", "'")
                    .replace("&hellip;", "…").replace("&nbsp;", " ")
                    .replace("&quot;", '"').replace("&#x27;", "'").split())


# --- the set of pages ----------------------------------------------------

def test_every_server_and_every_command_gets_a_page(pages, context):
    expected = {"skills/", "cases.html", "compare/"}
    for server in context["servers"]:
        expected.add(f"skills/{server.id}/")
        for command in server.commands:
            expected.add(f"skills/{server.id}/{command.slug}/")
    assert {page.path for page, _ in pages} == expected

    # Every registered tool lands on exactly one command page, and the union
    # covers the registry: a tool with no page is a capability nobody finds.
    published = [page.path.split("/")[2] for page, _ in pages
                 if page.path.startswith("skills/") and page.path.count("/") == 3]
    assert sorted(published) == sorted(c.slug for c in registry.commands())
    assert len(published) == len(set(published))


def test_the_command_and_input_tables_cover_the_whole_surface():
    """A tool or an input with nothing written about it fails the build."""
    assert registry.coverage_gaps() == {
        "tools_without_asks": [], "inputs_without_why": [],
        "asks_without_a_tool": [], "why_without_an_input": []}


def test_every_published_cli_line_is_a_command_the_cli_still_has():
    """The shell line on a page has to be runnable, not just plausible."""
    from taxagent import cli

    parser = cli.build_parser()
    for calc_id, path in registry.CLI_PATHS.items():
        node = parser
        for part in path:
            actions = [a for a in node._actions if hasattr(a, "choices") and a.choices]
            found = next((a.choices[part] for a in actions if part in a.choices), None)
            assert found is not None, f"{' '.join(path)} is no longer a CLI command"
            node = found


# --- titles, descriptions and metadata -----------------------------------

def test_no_two_pages_compete_with_the_same_title_or_description(pages):
    titles = [page.title for page, _ in pages]
    descriptions = [page.description for page, _ in pages]
    assert len(set(titles)) == len(titles), "duplicate <title>"
    assert len(set(descriptions)) == len(descriptions), "duplicate meta description"

    for page, rendered in pages:
        assert 30 <= len(page.title) <= 70, f"{page.path}: {len(page.title)} characters"
        assert 80 <= len(page.description) <= 160, \
            f"{page.path}: {len(page.description)} characters"
        # A description cut mid-sentence reads like a broken page.
        assert not page.description.endswith("..."), page.path
        assert not page.description.endswith("…"), page.path
        assert rendered.count("<title>") == 1
        assert re.search(r"<title>([^<]+)</title>", rendered).group(1) == \
            site_pages.E(page.title)
        assert re.search(r'<meta name="description" content="([^"]+)"',
                         rendered).group(1) == site_pages.E(page.description)


def test_every_page_says_where_it_lives_and_says_it_the_same_way_twice(pages):
    for page, rendered in pages:
        url = f"{SITE_URL}{page.path}"
        assert f'<link rel="canonical" href="{url}">' in rendered, page.path
        assert re.search(r'<meta property="og:url" content="([^"]+)"',
                         rendered).group(1) == url
        assert len(re.findall(r"<h1[\s>]", rendered)) == 1, page.path

        crumbs = _node(rendered, "BreadcrumbList")["itemListElement"]
        assert [c["position"] for c in crumbs] == list(range(1, len(crumbs) + 1))
        assert crumbs[0]["item"] == SITE_URL
        assert crumbs[-1]["item"] == url, f"{page.path} breadcrumb does not end here"
        visible = re.search(r'<nav class="breadcrumbs".*?</nav>', rendered, re.S).group(0)
        for crumb in crumbs:
            assert crumb["name"] in visible, f"{page.path} hides the {crumb['name']} crumb"

        web_page = _node(rendered, "WebPage")
        assert web_page["url"] == url
        assert web_page["name"] == page.title
        assert re.match(r"^\d{4}-\d{2}-\d{2}$", web_page["dateModified"])


def test_every_heading_can_be_deep_linked_behind_a_skip_link(pages):
    for page, rendered in pages:
        headings = re.findall(r"<(h2|h3)([^>]*)>", rendered)
        assert len(headings) >= 3, f"{page.path} has {len(headings)} headings"
        ids = []
        for tag, attributes in headings:
            found = re.search(r'\sid="([^"]+)"', attributes)
            assert found, f"{page.path}: no anchor on <{tag}{attributes}>"
            ids.append(found.group(1))
        assert len(set(ids)) == len(ids), f"{page.path} repeats a heading anchor"
        assert '<a class="skip" href="#content">' in rendered, page.path
        assert '<main id="content">' in rendered, page.path


# --- no empty sections, no hand-typed facts ------------------------------

def test_no_section_publishes_an_empty_heading(pages):
    """The failure that shipped: a regex matched the end of the heading's own
    line, so nine "what it does not do" sections rendered as bare headings."""
    for page, rendered in pages:
        for section in re.findall(r'<section class="block">(.*?)</section>',
                                  rendered, re.S):
            heading = re.search(r"<h2[^>]*>(.*?)</h2>", section, re.S).group(1)
            body = _visible(section.split("</h2>", 1)[1])
            assert len(body) > 40, f"{page.path}: '{heading}' says almost nothing"


def test_a_section_that_parses_to_nothing_raises_rather_than_publishing():
    with pytest.raises(ValueError):
        site_pages.Section("x", "Empty", "   ")
    with pytest.raises(ValueError):
        site_pages.ul([])
    with pytest.raises(ValueError):
        site_pages.table(["a"], [])
    with pytest.raises(ValueError):
        site_pages.section_text("# A doc\n\n## Other\n\ntext\n", "When to use this", "x")
    # The anchor has to be the end of input: a $ under MULTILINE matches the end
    # of the heading's own line and reads every section as empty.
    assert site_pages.section_text("## When to use this\nthe body\n",
                                   "When to use this", "x") == "the body"


def test_no_page_states_a_count_the_registries_do_not(pages, built, context):
    report = context["inventory"]
    tools = build_site.read_yaml("capabilities", "tools.yaml")["tools"]
    expected = {
        r"(\S+) MCP servers": len(context["servers"]),
        r"(\S+) callable commands": context["command_count"],
        r"(\S+) commands across": context["command_count"],
        r"(\S+) scripted cases": report["total"],
        r"All (\S+) cases": report["total"],
        r"(\S+) console cases": report["suites"]["console"],
        r"(\S+) client objectives": len(report["groups"]),
        r"(\S+) tools a host can call": len([t for t in tools
                                             if t["status"] == "implemented"]),
        r"(\S+) skills,": len(context["skills"]),
        r"(\S+) implemented engines": len([e for e in context["engines"]
                                           if e.get("status") == "implemented"]),
    }
    rendered = [(page.path, _visible(html)) for page, html in pages]
    rendered.append(("index.html", _visible(
        open(os.path.join(built, "index.html"), encoding="utf-8").read())))

    for path, text in rendered:
        for pattern, value in expected.items():
            for found in re.findall(pattern, text):
                number = WORDS.get(found.lower(), None)
                if number is None:
                    if not found.strip("*").isdigit():
                        continue
                    number = int(found.strip("*"))
                assert number == value, \
                    f"{path} says {found} for {pattern!r}, the registry says {value}"


# --- server pages --------------------------------------------------------

def test_a_server_page_lists_exactly_the_commands_the_registry_gives_it(pages, context):
    for server in context["servers"]:
        page, rendered = _page(pages, f"skills/{server.id}/")
        for command in server.commands:
            assert f"<code>{command.tool}</code>" in rendered, \
                f"{server.id} page omits {command.tool}"
            assert site_pages.E(command.summary) in rendered, \
                f"{server.id} page omits what {command.tool} returns"
            assert f'href="{SITE_URL}skills/{server.id}/{command.slug}/"' in rendered, \
                f"the {server.id} page does not link {command.tool}"

        count = len(server.commands)
        assert f"{count} {'command' if count == 1 else 'commands'}" in rendered
        item_list = _node(rendered, "ItemList")
        assert item_list["numberOfItems"] == count
        assert [i["name"] for i in item_list["itemListElement"]] == \
            [c.tool for c in server.commands]


def test_a_server_page_carries_its_published_limits_and_its_cases(pages, context):
    for server in context["servers"]:
        page, rendered = _page(pages, f"skills/{server.id}/")
        for limit in server.limits:
            assert site_pages.inline(limit) in rendered, \
                f"{server.id} page omits the limit: {limit[:50]}"
        section = re.search(r'<h2 id="what-it-does-not-do">.*?</section>',
                            rendered, re.S).group(0)
        assert len(_visible(section)) > 300, \
            f"{server.id} page says too little about what it does not do"

        for case in server.cases:
            assert case["id"] in rendered, f"{server.id} page omits case {case['id']}"


def test_a_server_page_names_the_skills_that_route_to_it(pages, context):
    for skill in context["skills"]:
        for server_id in skill["servers"]:
            page, rendered = _page(pages, f"skills/{server_id}/")
            assert skill["name"] in rendered, \
                f"the {server_id} page does not mention {skill['name']}"
            assert site_pages.E(skill["when"]) in rendered, \
                f"the {server_id} page drops what {skill['name']} is for"


# --- command pages -------------------------------------------------------

def test_every_command_page_explains_its_inputs_and_how_to_run_it(pages, context):
    command_pages = [(p, h) for p, h in pages if p.path.count("/") == 3]
    assert len(command_pages) == len(registry.commands())

    by_slug = {command.slug: command for command in registry.commands()}
    for page, rendered in command_pages:
        command = by_slug[page.path.split("/")[2]]

        for entry in command.inputs:
            assert f"<code>{entry.field}</code>" in rendered, \
                f"{page.path} omits the {entry.field} input"
            assert site_pages.E(entry.question) in rendered, \
                f"{page.path} omits what {entry.field} asks for"
            assert site_pages.E(entry.why) in rendered, \
                f"{page.path} omits why {entry.field} is needed"
        for ask in command.asks:
            assert site_pages.E(ask) in rendered, f"{page.path} omits {ask!r}"
        assert site_pages.E(command.shell) in rendered, f"{page.path} omits its command"

        how_to = _node(rendered, "HowTo")
        assert [step["position"] for step in how_to["step"]] == [1, 2, 3]
        assert [s["name"] for s in how_to["supply"]] == [i.field
                                                         for i in command.inputs]
        assert how_to["description"] == command.summary

        # The title is the question, which is what people type.
        assert page.title == command.asks[0]
        assert page.title.endswith("?")


def test_a_command_page_inherits_the_limits_of_its_server(pages, context):
    for server in context["servers"]:
        for command in server.commands:
            page, rendered = _page(pages, f"skills/{server.id}/{command.slug}/")
            for limit in server.limits:
                assert site_pages.inline(limit) in rendered, \
                    f"{page.path} omits an inherited limit"


# --- the inventory page --------------------------------------------------

def test_the_case_page_lists_every_case_grouped_as_the_inventory_groups_them(pages):
    page, rendered = _page(pages, "cases.html")
    report = inventory()
    for group in report["groups"]:
        assert f"{site_pages.E(group['group'])} ({group['count']})" in rendered, \
            f"the case page miscounts {group['group']}"
        for case in group["cases"]:
            assert case["id"] in rendered, f"the case page omits {case['id']}"

    dataset = _node(rendered, "Dataset")
    measured = {v["name"]: v["value"] for v in dataset["variableMeasured"]}
    assert measured == {g["group"]: g["count"] for g in report["groups"]}
    assert sum(measured.values()) == report["total"]
    assert str(report["total"]) in page.title


# --- the comparison page -------------------------------------------------

def test_the_comparison_page_counts_what_the_registries_count(pages, context):
    page, rendered = _page(pages, "compare/")
    text = _visible(rendered)
    assert f"{context['command_count']} commands" in text
    assert f"{len(context['servers'])} MCP servers" in text
    assert f"{context['inventory']['total']} scripted cases" in text

    faq = _node(rendered, "FAQPage")["mainEntity"]
    assert any(re.search(r"best AI agent for tax", q["name"], re.I) for q in faq)
    assert any(re.search(r"compare with other Claude tax skills", q["name"], re.I)
               for q in faq)


def test_no_page_claims_a_superlative_it_cannot_evidence(pages):
    """The page exists to answer "best ..." queries. The superlative belongs in
    the question a visitor typed, never in an answer this project makes."""
    for page, rendered in pages:
        claims = [page.title, page.description,
                  re.search(r"<h1[^>]*>(.*?)</h1>", rendered, re.S).group(1)]
        faq = _node(rendered, "FAQPage")
        if faq:
            claims += [q["acceptedAnswer"]["text"] for q in faq["mainEntity"]]
        for claim in claims:
            found = SUPERLATIVE.search(claim)
            assert not found, f"{page.path}: unevidenced {found.group(0)!r} in {claim[:60]!r}"


def test_the_comparison_page_is_marked_up_as_the_article_it_is(pages):
    page, rendered = _page(pages, "compare/")
    article = _node(rendered, "Article")
    assert article["headline"] == re.search(r"<h1[^>]*>(.*?)</h1>", rendered).group(1)
    assert re.match(r"^\d{4}-\d{2}-\d{2}$", article["dateModified"])
    assert _node(rendered, "SoftwareSourceCode")["codeRepository"] == build_site.REPO_URL

    # Competitors carry AggregateRating and Review. This project has no
    # ratings, so it claims none.
    for other, html in pages:
        assert not re.search(r'"(AggregateRating|Review|Rating)"', html), other.path


def test_structured_data_faqs_repeat_questions_the_reader_can_see(pages):
    for page, rendered in pages:
        faq = _node(rendered, "FAQPage")
        if not faq:
            continue
        visible = re.findall(r"<summary>([^<]+)</summary>", rendered)
        assert [site_pages.E(q["name"]) for q in faq["mainEntity"]] == visible, \
            f"{page.path} FAQ does not match the page"
        for question in faq["mainEntity"]:
            assert len(question["acceptedAnswer"]["text"]) > 80, \
                f"{page.path}: a one-line answer is not worth marking up"


# --- links, sitemap and weight -------------------------------------------

def test_every_internal_link_points_at_something_the_build_publishes(pages, built):
    def published(target):
        target = target.split("#")[0].split("?")[0]
        if not target:
            return True
        if target.endswith("/"):
            target += "index.html"
        return os.path.exists(os.path.join(built, *target.split("/")))

    for page, rendered in pages:
        for href in re.findall(r'(?:href|src)="([^"]+)"', rendered):
            if href.startswith(SITE_URL):
                assert published(href[len(SITE_URL):]), \
                    f"{page.path} links {href}, which the build does not publish"
            elif re.match(r"^(https?://|data:|mailto:|#)", href):
                continue
            else:
                base = os.path.dirname(page.path.rstrip("/")) if not \
                    page.path.endswith("/") else page.path
                resolved = os.path.normpath(os.path.join(base, href))
                resolved = resolved + "/" if href.endswith("/") else resolved
                assert published(resolved), \
                    f"{page.path} links {href}, which the build does not publish"


def test_the_landing_page_reaches_every_new_page(built, context):
    index = open(os.path.join(built, "index.html"), encoding="utf-8").read()
    for target in ["skills/", "compare/", "cases.html"]:
        assert f'href="{target}"' in index, f"the landing page does not link {target}"
    for server in context["servers"]:
        assert f"skills/{server.id}/" in index, \
            f"the landing page does not link the {server.id} server"


def test_the_sitemap_lists_every_page_and_the_pages_stay_cheap_to_load(pages, built):
    sitemap = open(os.path.join(built, "sitemap.xml"), encoding="utf-8").read()
    for page, rendered in pages:
        assert f"<loc>{SITE_URL}{page.path}</loc>" in sitemap, \
            f"the sitemap omits {page.path}"
        # One stylesheet, no webfont, no script: these pages have nothing to run.
        assert not re.search(r'<script(?! type="application/ld\+json")', rendered), \
            f"{page.path} loads a script"
        assert "fonts.googleapis.com" not in rendered
        assert "fonts.gstatic.com" not in rendered
        sheets = [re.sub(r"^(\./|(\.\./)+)", "", href) for href in
                  re.findall(r'<link rel="stylesheet" href="([^"]+)"', rendered)]
        assert sheets == ["assets/pages.css"], f"{page.path} loads {sheets}"


def test_the_indexnow_notification_is_read_from_the_sitemap():
    """A page added to the site is announced without touching that script."""
    sys.path.insert(0, os.path.join(PROJECT_ROOT, "scripts"))
    import notify_indexnow

    body = notify_indexnow.notification()
    urls = re.findall(r"<loc>([^<]+)</loc>", build_site.build_sitemap())
    assert body["urlList"] == urls
    assert body["host"] == "ai-theories.github.io"
    assert body["keyLocation"] == f"{SITE_URL}{build_site.INDEXNOW_KEY}.txt"


def test_the_indexnow_key_file_is_published(built):
    path = os.path.join(built, f"{build_site.INDEXNOW_KEY}.txt")
    assert open(path, encoding="utf-8").read().strip() == build_site.INDEXNOW_KEY


def test_the_case_titles_on_a_command_page_are_the_cases_that_call_it(pages):
    """A page claiming a case runs against it, where the case calls another
    tool, is the same drift in a smaller font."""
    for page, rendered in pages:
        if page.path.count("/") != 3:
            continue
        tool = page.path.split("/")[2].replace("-", "_")
        for case in uc.USE_CASES:
            if case["id"] in rendered and "scripted-cases" in rendered:
                section = re.search(r'<h2 id="scripted-cases">.*?</section>',
                                    rendered, re.S)
                if section and case["id"] in section.group(0):
                    assert case["tool"] == tool, \
                        f"{page.path} lists {case['id']}, which calls {case['tool']}"
