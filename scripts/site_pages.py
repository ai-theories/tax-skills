#!/usr/bin/env python3
"""The pages the site publishes besides the landing page.

One page per MCP server, one per callable command beneath it, an index of the
servers, the scripted case inventory, and a page comparing this plugin with
other Claude tax skills.

Every page is assembled from ``command_registry``, the capability YAML, the
rule packs and the case inventory, so a server, a tool or a case added to the
code appears on the site with no page to write and nothing to remember.
Nothing here is typed by hand except layout and section wording: if a registry
stops carrying something a page is built from, the build raises rather than
publishing a heading with nothing under it.

``build_pages(context)`` returns the pages, which ``build_site.py`` writes out
and lists in the sitemap.
"""
from __future__ import annotations

import html
import json
import os
import re
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "src"))

from taxagent.gateway.command_registry import CAPABILITY_RATIONALE  # noqa: E402

SITE_URL = "https://ai-theories.github.io/tax-skills/"
REPO_URL = "https://github.com/ai-theories/tax-skills"
ORG_URL = "https://github.com/ai-theories"
LICENSE_URL = "https://www.apache.org/licenses/LICENSE-2.0"

E = html.escape

#: How each server is written in prose. A server with no entry here fails the
#: build rather than appearing under its bare registry id.
DISPLAY = {
    "federal": "Federal income tax",
    "estate": "Estate and gift tax",
    "international": "Cross-border tax",
    "business": "Business entity tax",
    "compliance": "Penalties and safe harbours",
    "muni": "Municipal bonds",
    "salt": "State and local tax",
    "portfolio": "Portfolio lots and harvesting",
    "household": "Household and UMA coordination",
}

#: What every result carries, in the words the engines use. Said once here and
#: reused, so no page invents its own version of the guarantee.
RESULT_PROMISE = ("Every result carries the method it used, the rule pack it was pinned "
                  "to, what is still missing and whether coverage was complete, for a "
                  "licensed professional to review.")


def display(server_id: str) -> str:
    if server_id not in DISPLAY:
        raise KeyError(f"the {server_id} server has no display name for its page title")
    return DISPLAY[server_id]


# --- text ----------------------------------------------------------------

def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", html.unescape(str(text)).lower()).strip("-")


def sentence_case(text: str) -> str:
    text = text.strip().rstrip(".")
    return text[:1].upper() + text[1:] if text else text


def joined(items: Sequence[str]) -> str:
    items = list(items)
    if len(items) <= 1:
        return items[0] if items else ""
    return f"{', '.join(items[:-1])} and {items[-1]}"


def compose(sentences: Sequence[Optional[str]], limit: int = 158) -> str:
    """A meta description built from whole sentences: take them while they fit.

    Search engines cut a description around 160 characters, and a sentence cut
    mid-word reads like a broken page. A sentence that does not fit is skipped
    rather than ending the description, because a shorter one further down
    still can.
    """
    description = ""
    for nxt in [s for s in sentences if s]:
        candidate = f"{description} {nxt}".strip()
        if len(candidate) <= limit:
            description = candidate
    if not description:
        head = (sentences[0] or "")[:40] if sentences else ""
        raise ValueError(f"no sentence short enough for a meta description: {head}")
    return description


def section_text(markdown: str, heading: str, source: str) -> str:
    """The prose under a ``## heading``, as one flat paragraph.

    Deliberately anchored on ``\\Z``: a ``$`` under re.MULTILINE matches the end
    of the heading's own line, which once rendered nine "what it does not do"
    sections as empty headings and published them without complaint.
    """
    pattern = rf"(?:^|\n)## {re.escape(heading)}[^\n]*\n(.*?)(?=\n## |\Z)"
    found = re.search(pattern, markdown, re.S)
    body = " ".join(found.group(1).split()) if found else ""
    if not body:
        raise ValueError(f"{source} has no readable '{heading}' section for its page")
    return body


def paragraph(markdown: str, heading: str, source: str) -> str:
    """The first paragraph under a heading, which is the part worth quoting."""
    body = section_text(markdown, heading, source)
    first = body.split("Do not use for")[0].strip()
    return first or body


MARKUP = (
    (re.compile(r"`([^`]+)`"), r"<code>\1</code>"),
    (re.compile(r"\*\*([^*]+)\*\*"), r"<strong>\1</strong>"),
)


def inline(text: str) -> str:
    """Escaped text with the backtick and bold markup the registries use."""
    out = E(str(text))
    for pattern, replacement in MARKUP:
        out = pattern.sub(replacement, out)
    return out


def ul(items: Sequence[str]) -> str:
    items = [i for i in items if i]
    if not items:
        raise ValueError("a list with no items would publish an empty bullet list")
    return "<ul>\n" + "\n".join(f"<li>{inline(i)}</li>" for i in items) + "\n</ul>"


def table(headers: Sequence[str], rows: Sequence[Sequence[str]]) -> str:
    if not rows:
        raise ValueError("a table with no rows would publish an empty heading")
    head = "".join(f"<th>{E(h)}</th>" for h in headers)
    body = "\n".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>"
                     for row in rows)
    return (f"<table>\n<thead><tr>{head}</tr></thead>\n<tbody>\n{body}\n"
            "</tbody></table>")


def faq_block(questions: Sequence[Tuple[str, str]]) -> str:
    if not questions:
        raise ValueError("a FAQ section with no questions would publish an empty heading")
    return "\n".join(f"<details><summary>{E(q)}</summary><p>{inline(a)}</p></details>"
                     for q, a in questions)


def quoted(text: str) -> str:
    """A request in quotation marks, with real quote characters.

    Written as &ldquo; this reached escaped output as literal markup on the
    page, so the characters themselves are used.
    """
    return f"“{text}”"


# --- layout --------------------------------------------------------------

@dataclass
class Section:
    id: str
    heading: str
    html: str

    def __post_init__(self) -> None:
        if not self.html.strip():
            raise ValueError(f"the '{self.heading}' section rendered empty")


@dataclass
class Page:
    path: str
    title: str
    description: str
    html: str
    keywords: str = ""


def _home(path: str) -> str:
    """The relative route back to the site root from a page's own URL."""
    parts = [p for p in path.split("/") if p]
    depth = len(parts) if path.endswith("/") else max(len(parts) - 1, 0)
    return "../" * depth or "./"


def head_meta(title: str, description: str, url: str, *, keywords: str,
              og_title: Optional[str] = None, og_description: Optional[str] = None,
              og_type: str = "website") -> str:
    """The head every page shares.

    Social previews once pointed at an SVG, which X, LinkedIn, Facebook and
    Slack do not render, so every share produced a blank card. The image is a
    PNG at the 1200x630 those platforms expect, declared with its dimensions so
    a crawler need not fetch it to lay the card out.
    """
    flat = " ".join(description.split())
    return f"""<title>{E(title)}</title>
<meta name="description" content="{E(flat)}">
<meta name="keywords" content="{E(keywords)}">
<meta name="robots" content="index, follow, max-snippet:-1, max-image-preview:large,
 max-video-preview:-1">
<link rel="canonical" href="{url}">
<link rel="icon" href="{FAVICON}">
<meta name="theme-color" content="#17181a">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="Tax Agent">
<meta property="og:locale" content="en_US">
<meta property="og:title" content="{E(og_title or title)}">
<meta property="og:description" content="{E(og_description or flat)}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{SITE_URL}og-image.png">
<meta property="og:image:type" content="image/png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="Tax Agent: Claude skills for US investment tax
 analysis, backed by a deterministic engine">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{E(og_title or title)}">
<meta name="twitter:description" content="{E(og_description or flat)}">
<meta name="twitter:image" content="{SITE_URL}og-image.png">
<link rel="alternate" type="text/plain" href="{SITE_URL}llms.txt"
 title="Summary for language models">
<link rel="alternate" type="text/plain" href="{SITE_URL}llms-full.txt"
 title="Full text for language models">"""


#: One favicon for every page, inline so it costs no request.
FAVICON = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' "
           "viewBox='0 0 64 64'%3E%3Crect width='64' height='64' rx='12' "
           "fill='%2317181a'/%3E%3Ctext x='32' y='45' font-size='34' "
           "text-anchor='middle' fill='%236cc08a' "
           "font-family='Helvetica,Arial'%3E%C2%A7%3C/text%3E%3C/svg%3E")


def layout(context: Dict[str, Any], *, path: str, title: str, description: str,
           keywords: str, heading: str, intro: str, sections: Sequence[Section],
           trail: Sequence[Tuple[str, str]], extra: Sequence[Dict[str, Any]] = (),
           og_type: str = "website") -> str:
    """One page, with the metadata engines read and a JSON-LD graph whose
    breadcrumb matches the trail the reader can see."""
    url = f"{SITE_URL}{path}"
    home = _home(path)
    crumbs = [("Tax Agent", "")] + list(trail)
    if not sections:
        raise ValueError(f"{path} would publish a page with no sections")

    graph: List[Dict[str, Any]] = [
        {"@type": "Organization", "@id": f"{SITE_URL}#organization",
         "name": "ai-theories", "url": ORG_URL, "sameAs": [ORG_URL, REPO_URL]},
        {"@type": "WebSite", "@id": f"{SITE_URL}#website", "name": "Tax Agent",
         "url": SITE_URL, "inLanguage": "en", "license": LICENSE_URL,
         "publisher": {"@id": f"{SITE_URL}#organization"}},
        {"@type": "WebPage", "@id": f"{url}#webpage", "url": url, "name": title,
         "description": description, "inLanguage": "en",
         "dateModified": context["lastmod"],
         "isPartOf": {"@id": f"{SITE_URL}#website"},
         "breadcrumb": {"@id": f"{url}#breadcrumbs"},
         "primaryImageOfPage": {"@type": "ImageObject", "url": f"{SITE_URL}og-image.png",
                                "width": 1200, "height": 630}},
        {"@type": "BreadcrumbList", "@id": f"{url}#breadcrumbs",
         "itemListElement": [
             {"@type": "ListItem", "position": index + 1, "name": name,
              "item": f"{SITE_URL}{where}"}
             for index, (name, where) in enumerate(crumbs)]},
        *extra,
    ]
    data = json.dumps({"@context": "https://schema.org", "@graph": graph},
                      ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")

    body = "\n".join(
        f'<section class="block">\n<h2 id="{E(section.id)}">{E(section.heading)}</h2>\n'
        f"{section.html}\n</section>" for section in sections)

    nav = "\n    ".join(
        f'<span aria-current="page">{E(name)}</span>' if index == len(crumbs) - 1
        else f'<a href="{SITE_URL}{where}">{E(name)}</a> <span class="sep">/</span>'
        for index, (name, where) in enumerate(crumbs))

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{head_meta(title, description, url, keywords=keywords, og_type=og_type)}
<link rel="stylesheet" href="{home}assets/pages.css">
<script type="application/ld+json">{data}</script>
</head>
<body>
<a class="skip" href="#content">Skip to contents</a>
<div class="wrap">
<header class="site-header">
  <a class="brand" href="{home}"><span class="brand-mark">&sect;</span> Tax Agent</a>
  <nav class="header-nav" aria-label="Site">
    <a href="{home}skills/">Servers and commands</a>
    <a href="{home}cases.html">Scripted cases</a>
    <a href="{home}compare/">How it compares</a>
    <a href="{REPO_URL}">GitHub</a>
  </nav>
</header>
<nav class="breadcrumbs" aria-label="Breadcrumb">
    {nav}
</nav>
<main id="content">
<h1>{E(heading)}</h1>
{intro}
{body}
</main>
<footer>
  Apache-2.0 &middot; v{E(context['version'])} &middot; Not tax, investment or legal
  advice.<br>
  Prepared for review by a licensed professional, who remains responsible for the
  advice.<br>
  <a href="{REPO_URL}">GitHub</a> &middot;
  <a href="{SITE_URL}llms.txt">llms.txt</a> &middot;
  <a href="{SITE_URL}llms-full.txt">llms-full.txt</a> &middot;
  <a href="https://ai-theories.github.io/">Part of ai-theories</a>
</footer>
</div>
</body>
</html>
"""


# --- shared fragments ----------------------------------------------------

def command_rows(commands: Sequence[Any], href: Callable[[Any], str]) -> str:
    rows = []
    for command in commands:
        required = [i.field for i in command.inputs if i.required]
        needs = (", ".join(f"<code>{E(f)}</code>" for f in required) if required
                 else '<span class="muted">nothing required</span>')
        rows.append([
            f'<a href="{href(command)}"><code>{E(command.tool)}</code></a>',
            E(command.summary),
            needs,
        ])
    return table(["Command", "What it returns", "What it needs"], rows)


def input_rows(command: Any) -> str:
    rows = []
    for entry in command.inputs:
        options = (f' <span class="muted">one of '
                   f'{", ".join(f"<code>{E(o)}</code>" for o in entry.options)}</span>'
                   if entry.options else "")
        rows.append([
            f"<code>{E(entry.field)}</code>",
            E(entry.question) + options,
            E(entry.why),
            f'<span class="chip info">{E(entry.fallback)}</span>',
        ])
    return table(["Input", "What it asks for", "Why it matters", "If you omit it"], rows)


def case_rows(cases: Sequence[Dict[str, Any]]) -> str:
    rows = [[f"<code>{E(case['id'])}</code>", E(case["title"]), E(case["shows"]),
             f'<span class="chip ok">{E(case["expect"])}</span>']
            for case in cases]
    return table(["Case", "What it asks", "What it shows", "Outcome"], rows)


def pack_questions(server: Any) -> List[Tuple[str, str]]:
    """Questions this server answers, in the words people ask them.

    Answered from the registry: the command's own summary, the inputs it
    requires and why the first one matters. These feed the page's FAQPage data,
    so an answer engine can quote a command without the page claiming anything
    the code does not do.
    """
    questions = []
    for command in server.commands[:6]:
        required = [i for i in command.inputs if i.required]
        needs = (f" It needs {joined([i.field for i in required])}."
                 if required else " Nothing is required to start: every input has a "
                                  "declared default the result reports.")
        why = f" {required[0].why}" if required else ""
        questions.append((
            command.asks[0],
            f"{command.summary}{needs}{why} Call {command.tool} on "
            f"{server.name} over MCP. {RESULT_PROMISE}",
        ))
    return questions


# --- pages ---------------------------------------------------------------

def command_page(command: Any, server: Any, context: Dict[str, Any]) -> Page:
    """A page for one command: what it needs and why, the requests it answers,
    the line that runs it, and the limits of the server it lives on."""
    path = f"skills/{server.id}/{command.slug}/"
    required = [i for i in command.inputs if i.required]
    title = command.asks[0]
    description = compose([
        command.summary if len(command.summary) <= 150 else
        _first_clause(command.summary),
        f"Call {command.tool} over MCP or run it locally.",
        (f"It needs {joined([i.field for i in required])}." if required
         else "Every input has a declared default."),
        "Open source, Apache-2.0.",
    ])

    steps = [
        ("Gather what it needs",
         f"Have {joined([i.field for i in required])} to hand. The command asks for "
         "anything missing rather than assuming a value."
         if required else
         "Nothing is required to start. Every input has a declared default, and the "
         "result reports the figures it used."),
        ("Run the command", f"Run {command.shell}"),
        ("Review the result",
         "Read the figures alongside the method, the rule pack and the stated "
         "limitations that come back with them, and route anything that affects a "
         "client to a licensed professional."),
    ]

    sections = [
        Section("what-it-needs", "What it needs, and why",
                ("<p>Every input is checked before anything is calculated. "
                 + (f"{joined([f'<code>{E(i.field)}</code>' for i in required])} "
                    f"{'is' if len(required) == 1 else 'are'} required; the rest refine "
                    "the answer.</p>" if required else
                    "Nothing is required to start, and a field left blank means "
                    "<em>do not apply this</em> rather than zero.</p>")
                 + "\n" + input_rows(command))
                if command.inputs else
                ("<p>This command takes no arguments: it reports what the server "
                 f"covers. {E(command.summary)} {E(CAPABILITY_RATIONALE)}</p>")),
        Section("requests-it-answers", "Requests it answers",
                ul([quoted(ask) for ask in command.asks])
                + "<p>An agent with these skills loaded picks the command from phrasing "
                  "like that, asks for whatever input is missing, and reports the "
                  "figures with the method that produced them.</p>"),
        Section("run-it", "Run it",
                f"<pre><code>{E(command.shell)}</code></pre>"
                + (f"<p>The same command is exposed by <code>{E(server.name)}</code>, so "
                   "Claude, Claude Code, Codex, Cursor and any other MCP client can call "
                   f"it directly. {E(server.instructions)}</p>")
                + ("<p class=\"muted\">Also exposed by "
                   + ", ".join(f"<code>taxagent-{E(other)}</code>, which describes it as: "
                               f"{E(text)}" for other, text in command.alternates)
                   + "</p>" if command.alternates else "")),
    ]

    if command.cases:
        sections.append(Section(
            "scripted-cases", "Scripted cases that exercise it",
            f"<p>{len(command.cases)} of the "
            f"{context['inventory']['suites']['console']} console cases call this "
            "command on a real server over JSON-RPC and assert the outcome. Every one "
            f"runs on every build, and all of them are listed on the "
            f"<a href=\"{SITE_URL}cases.html\">case inventory</a>.</p>\n"
            + case_rows(command.cases)))

    sections.append(Section(
        "limits", f"Limits it inherits from {server.name}",
        ul(server.limits)
        + f"<p>The server, its other {len(server.commands) - 1} "
          f"{'command' if len(server.commands) == 2 else 'commands'} and what it "
          f"deliberately leaves alone are on the "
          f"<a href=\"{SITE_URL}skills/{server.id}/\">{E(display(server.id))} page</a>."
          "</p>"))

    return Page(
        path=path, title=title, description=description,
        keywords=", ".join([command.tool, *command.asks, "Claude skill", "MCP tool",
                            "open source tax agent"]),
        html=layout(
            context, path=path, title=title, description=description,
            keywords=", ".join([command.tool, *command.asks, "Claude skill", "MCP tool"]),
            heading=sentence_case(command.headline),
            intro='<p class="lead">One command on the '
                  f'<a href="{SITE_URL}skills/{server.id}/">{E(display(server.id))}</a> '
                  f'server, callable over MCP as <code>{E(command.tool)}</code>'
                  + (f', filed in the registry as <strong>{E(command.label)}</strong>'
                     if command.label not in (command.tool, command.headline) else "")
                  + f'. {E(RESULT_PROMISE)}</p>',
            trail=[("Servers and commands", "skills/"),
                   (display(server.id), f"skills/{server.id}/"),
                   (command.tool, path)],
            sections=sections,
            og_type="article",
            extra=[{
                "@type": "HowTo", "@id": f"{SITE_URL}{path}#howto",
                "name": f"How to run {command.tool}",
                "description": command.summary, "totalTime": "PT1M",
                "supply": [{"@type": "HowToSupply", "name": i.field}
                           for i in command.inputs],
                "step": [{"@type": "HowToStep", "position": index + 1, "name": name,
                          "text": text} for index, (name, text) in enumerate(steps)],
            }]))


def _first_clause(text: str) -> str:
    return " ".join(text.split()).split(". ")[0].rstrip(".") + "."


def server_page(server: Any, context: Dict[str, Any], others: Sequence[Any],
                href: Callable[[Any], str]) -> Page:
    name = display(server.id)
    title = f"{name} commands for Claude and AI agents"
    count = len(server.commands)
    description = compose([
        f"{count} {name.lower()} commands for Claude, Claude Code and any MCP client, "
        "each backed by tested Python.",
        f"Includes {joined([c.tool for c in server.commands[:2]])}.",
        "Analysis only.",
    ])
    questions = pack_questions(server)
    skills = context["skills_by_server"].get(server.id, ())

    sections = [
        Section("commands", f"What {server.name} computes",
                f"<p>{count} {'command' if count == 1 else 'commands'}, every one "
                f"callable over MCP. {E(RESULT_PROMISE)}</p>\n"
                + command_rows(server.commands, href)),
        Section("when-to-use-it", "When to use it",
                f"<p>{E(server.summary)} "
                + ("This server carries an authenticated principal: an account named "
                   "in an argument is a request to read it, never a grant.</p>"
                   if server.needs_identity else
                   "It holds no client data: every figure arrives in the call and "
                   "nothing is stored.</p>")
                + "<p>Requests it answers:</p>\n"
                + ul([quoted(ask) for command in server.commands
                      for ask in command.asks[:1]])
                + (("<p>Skills that route here, each with the moment it applies:</p>\n"
                    + "\n".join(
                        f'<article class="card"><h3 id="{slug(skill["name"])}">'
                        f'<code>{E(skill["name"])}</code></h3><p>{E(skill["when"])}</p>'
                        f'<p class="muted">{E(skill["description"])}</p></article>'
                        for skill in skills))
                   if skills else "")),
        Section("what-it-does-not-do", "What it does not do",
                "<p>Named here because leaving it out is how an agent ends up "
                "asserting something the code never computed. Each line is the "
                "registry's own wording, not a summary of it.</p>\n"
                + ul(server.limits)),
    ]

    if server.authorities:
        sections.append(Section(
            "rule-authorities", "Where the figures come from",
            f"<p>{len(server.authorities)} rules in the pack this server reads, each "
            "carrying its authority and legal effective date. The engines read from the "
            "pack, and a constant reappearing in the calculation path fails the "
            "build.</p>\n"
            + table(["Rule", "Authority"],
                    [[f"<code>{E(rule)}</code>", E(authority)]
                     for rule, authority in server.authorities])))

    if server.engines:
        sections.append(Section(
            "engine-coverage", "Engine coverage, and what each engine will not claim",
            f"<p>{len(server.engines)} "
            f"{'engine' if len(server.engines) == 1 else 'engines'} behind these "
            "commands, straight from <code>capabilities/engines.yaml</code>. An engine "
            "with no passing reference test may not be advertised as implemented.</p>\n"
            + table(["Engine", "Status", "Scopes", "Tax years", "Claims optimality"],
                    [[f"<code>{E(engine['engine_id'])}</code>",
                      f'<span class="chip '
                      f'{"ok" if engine.get("status") == "implemented" else "warn"}">'
                      f'{E(engine.get("status", ""))}</span>',
                      E(", ".join(engine.get("scopes") or [])),
                      E(", ".join(str(y) for y in (engine.get("tax_years") or []))),
                      "yes" if engine.get("claims_optimality") else "no"]
                     for engine in server.engines])))

    if server.cases:
        groups = context["group_of_case"]
        objectives = sorted({groups[case["id"]] for case in server.cases})
        sections.append(Section(
            "case-coverage", "Scripted case coverage",
            f"<p>{len(server.cases)} of the "
            f"{context['inventory']['suites']['console']} console cases call this "
            f"server over JSON-RPC on every build, across {len(objectives)} of the "
            f"{len(context['inventory']['groups'])} client objectives the "
            f"<a href=\"{SITE_URL}cases.html\">case inventory</a> groups by: "
            f"{E(joined(objectives))}.</p>\n"
            + case_rows(server.cases)))

    sections.append(Section("questions-it-answers", "Questions it answers",
                            faq_block(questions)))
    if not others:
        raise ValueError("a server page with no siblings would publish an empty list")
    sections.append(Section(
        "other-servers", "The other servers",
        "<ul>\n" + "\n".join(
            f'<li><a href="{SITE_URL}skills/{other.id}/">{E(display(other.id))}</a>: '
            f"{E(other.summary)}</li>" for other in others) + "\n</ul>"))

    return Page(
        path=f"skills/{server.id}/", title=title, description=description,
        keywords=", ".join([f"{name.lower()} Claude skill", f"{server.name} MCP server",
                            "Claude tax skills", "MCP tax server",
                            "open source tax agent"]),
        html=layout(
            context, path=f"skills/{server.id}/", title=title, description=description,
            keywords=", ".join([f"{name.lower()} Claude skill",
                                f"{server.name} MCP server", "Claude tax skills",
                                "MCP tax server", "open source tax agent"]),
            heading=f"{name}: Claude skills backed by tested code",
            intro=f'<p class="lead">{E(server.instructions)}</p>',
            trail=[("Servers and commands", "skills/"),
                   (name, f"skills/{server.id}/")],
            sections=sections,
            extra=[
                {"@type": "FAQPage", "@id": f"{SITE_URL}skills/{server.id}/#faq",
                 "mainEntity": [
                     {"@type": "Question", "name": question,
                      "acceptedAnswer": {"@type": "Answer", "text": answer}}
                     for question, answer in questions]},
                {"@type": "ItemList", "@id": f"{SITE_URL}skills/{server.id}/#commands",
                 "name": f"{server.name} commands", "numberOfItems": count,
                 "itemListElement": [
                     {"@type": "ListItem", "position": index + 1, "name": command.tool,
                      "description": command.summary,
                      "url": f"{SITE_URL}skills/{server.id}/{command.slug}/"}
                     for index, command in enumerate(server.commands)]},
            ]))


def servers_index_page(servers: Sequence[Any], context: Dict[str, Any]) -> Page:
    commands = sum(len(server.commands) for server in servers)
    skills = context["skills"]
    title = "Claude skills and MCP servers for US tax"
    description = compose([
        f"The {len(servers)} MCP servers in Tax Agent, {commands} callable commands in "
        f"all, and the {len(skills)} skills that route to them.",
        "Every figure comes from tested Python.",
    ])

    cards = "\n".join(
        f'<article class="card"><h3 id="{slug(server.id)}">'
        f'<a href="{SITE_URL}skills/{server.id}/">{E(display(server.id))}</a></h3>'
        f"<p>{E(server.summary)}</p>"
        f'<p class="muted">{len(server.commands)} '
        f"{'command' if len(server.commands) == 1 else 'commands'}: "
        + ", ".join(f"<code>{E(command.tool)}</code>" for command in server.commands)
        + "</p></article>" for server in servers)

    return Page(
        path="skills/", title=title, description=description,
        keywords="Claude tax skills, Claude Code tax agent, MCP tax server, SKILL.md, "
                 "agent skills for tax, open source tax agent",
        html=layout(
            context, path="skills/", title=title, description=description,
            keywords="Claude tax skills, Claude Code tax agent, MCP tax server, "
                     "SKILL.md, agent skills for tax, open source tax agent",
            heading="Claude skills and MCP servers for US tax analysis",
            intro=f'<p class="lead">A skill is a <code>SKILL.md</code> file telling an '
                  f"agent when a workflow applies and which tools to call; the tools "
                  f"are {commands} commands across {len(servers)} MCP servers, and the "
                  f"figures come from tested Python rather than from the model. "
                  f"{E(RESULT_PROMISE)}</p>",
            trail=[("Servers and commands", "skills/")],
            sections=[
                Section("the-servers", "The servers", cards),
                Section("the-skills", "The skills that use them",
                        f"<p>{len(skills)} skills, each read from its own "
                        "<code>SKILL.md</code> frontmatter at build time.</p>\n"
                        + table(["Skill", "What it is for", "Server"],
                                [[f"<code>{E(skill['name'])}</code>",
                                  E(skill["description"]),
                                  ", ".join(
                                      f'<a href="{SITE_URL}skills/{server_id}/">'
                                      f"{E(display(server_id))}</a>"
                                      for server_id in skill["servers"])]
                                 for skill in skills])),
                Section("how-to-use-them", "How to use them",
                        "<p>Install the plugin and the servers are registered from "
                        f"<code>.mcp.json</code>. Each one starts on its own, so a "
                        "deployment runs only what it needs and a server that is not "
                        "installed cannot be called by mistake.</p>\n"
                        f"<pre><code>git clone {REPO_URL}\n"
                        "cd tax-skills/tax-agent\n"
                        "python3 -m pytest tests/ -q          # the whole suite, "
                        "no network needed\n"
                        "python3 scripts/serve_dashboard.py   # the console on "
                        "127.0.0.1:4180</code></pre>"
                        f"<p>{context['internal_count']} further operations are real "
                        "code but run only as steps inside a workflow template, and are "
                        "declared internal rather than offered as tools: telling a host "
                        "it can call something it cannot is the failure the registry "
                        "exists to prevent.</p>"),
                      ],
            extra=[{
                "@type": "ItemList", "@id": f"{SITE_URL}skills/#servers",
                "name": "Tax Agent MCP servers", "numberOfItems": len(servers),
                "itemListElement": [
                    {"@type": "ListItem", "position": index + 1,
                     "name": display(server.id), "description": server.summary,
                     "url": f"{SITE_URL}skills/{server.id}/"}
                    for index, server in enumerate(servers)]}]))


def cases_page(context: Dict[str, Any]) -> Page:
    """Every scripted case, grouped by what the client is trying to achieve.

    The console at 127.0.0.1:4180 can run these; a static page cannot, and says
    so rather than replaying a recorded answer and calling it a result. What
    this page is for is the part that needs no backend: seeing the whole surface
    at once, and getting from a case to the file that defines it.
    """
    report = context["inventory"]
    suites = report["suites"]
    title = f"Every scripted case: {report['total']} tested tax scenarios"
    description = compose([
        f"All {report['total']} scripted cases in the Tax Agent suite, grouped by what "
        "the client is trying to achieve.",
        f"{suites['console']} run live against the MCP servers.",
    ])

    sections = [Section(
        "what-is-in-here", "What is in here",
        f"<p>{report['total']} cases run on every build. {suites['console']} speak "
        "JSON-RPC to the shipped servers, "
        f"{suites['rule']} pin figures in the rule packs, and {suites['conformance']} "
        "are optimizer invariants recomputed from the snapshot. Nothing executes on "
        "this page: it is a listing, and every case links to the file that defines "
        "it.</p>\n"
        + "<ul>\n" + "\n".join(
            f"<li><strong>{E(group['group'])}</strong> {group['count']} cases: "
            f"{E(group['lead'])}</li>" for group in report["groups"]) + "\n</ul>")]

    for group in report["groups"]:
        rows = []
        for case in group["cases"]:
            chip = "info" if case["runnable"] else "warn"
            label = "runs live" if case["runnable"] else case["suite"]
            source = case["source"]
            rows.append([
                f"<code>{E(case['id'])}</code>",
                E(case["pins"]),
                f'<span class="chip {chip}">{E(label)}</span>',
                f'<a href="{REPO_URL}/blob/main/{E(source)}" rel="nofollow">'
                f"<code>{E(source.rsplit('/', 1)[-1])}</code></a>",
            ])
        sections.append(Section(
            slug(group["group"]), f"{group['group']} ({group['count']})",
            f"<p>{E(group['lead'])}</p>\n"
            + table(["Case", "What it pins", "Suite", "Defined in"], rows)))

    return Page(
        path="cases.html", title=title, description=description,
        keywords="tax test cases, tax loss harvesting test cases, wash sale test "
                 "cases, scripted tax scenarios, open source tax agent",
        html=layout(
            context, path="cases.html", title=title, description=description,
            keywords="tax test cases, tax loss harvesting test cases, wash sale test "
                     "cases, scripted tax scenarios, open source tax agent",
            heading="Every scripted case",
            intro=f'<p class="lead">All <strong>{report["total"]}</strong> cases that '
                  f"run on every build, grouped by what the client is trying to "
                  f"achieve. To run them, clone the repository and start the console "
                  f"&mdash; <code>python3 scripts/serve_dashboard.py</code> &mdash; "
                  f"where the {suites['console']} console cases spawn a real server and "
                  f"speak the protocol.</p>",
            trail=[("Every scripted case", "cases.html")],
            sections=sections,
            extra=[{
                "@type": "Dataset", "@id": f"{SITE_URL}cases.html#dataset",
                "name": "Tax Agent scripted case inventory",
                "description": description, "url": f"{SITE_URL}cases.html",
                "license": LICENSE_URL, "isAccessibleForFree": True,
                "dateModified": context["lastmod"],
                "creator": {"@id": f"{SITE_URL}#organization"},
                "distribution": [{"@type": "DataDownload", "name": "inventory.py",
                                  "encodingFormat": "text/x-python",
                                  "contentUrl": f"{REPO_URL}/blob/main/src/taxagent/"
                                                "console/inventory.py"}],
                "variableMeasured": [
                    {"@type": "PropertyValue", "name": group["group"],
                     "value": group["count"], "unitText": "cases",
                     "description": " ".join(group["lead"].split())}
                    for group in report["groups"]],
            }]))


def comparison_page(context: Dict[str, Any], servers: Sequence[Any]) -> Page:
    report = context["inventory"]
    commands = context["command_count"]
    engines = [e for e in context["engines"] if e.get("status") == "implemented"]
    title = "How Tax Agent compares with other Claude tax skills"
    description = compose([
        "What separates agent skills for tax is where the figures come from: "
        f"{commands} commands across {len(servers)} MCP servers.",
        f"{report['total']} scripted cases run on every build.",
    ])

    questions = [
        ("What is the best AI agent for tax?",
         "That depends on the work, and no honest answer is a single name. The question "
         "worth asking is where the figures come from: a skill that leaves arithmetic to "
         "a language model will be confidently wrong eventually, and the output gives a "
         f"reviewer nothing to check. Here {commands} commands across "
         f"{len(servers)} MCP servers run tested Python, every figure is pinned to a "
         f"versioned rule pack that carries its authority, and {report['total']} "
         "scripted cases run on every build."),
        ("How does this compare with other Claude tax skills and MCP servers?",
         "Most published tax skills are prompt files: a SKILL.md that tells the model how "
         "to reason and leaves the arithmetic to the model. Here the arithmetic is code, "
         f"exposed as {commands} MCP tools across {len(servers)} servers, with "
         f"{len(engines)} engines that each publish what they will not claim. Four "
         "things are uncommon: wash-sale screening that spans accounts and UMA sleeves "
         "and catches a purchase a manager has planned but not placed; retirement "
         "account replacements modelled under Rev. Rul. 2008-5, where the loss is "
         "destroyed rather than deferred; selection that reports optimal only when the "
         "search provably exhausted, and a measured gap when it did not; and refusals "
         "that are the designed outcome rather than an error."),
        ("Is it safe to let an agent run these calculations for a client?",
         "The plugin prepares work; it does not act. There is no execute_trade or "
         "file_return tool, every result carries execution_authorized: false, and the "
         "servers that read client data carry an authenticated principal, so an account "
         "named in an argument is a request rather than a grant. Unknown cost basis "
         "blocks a lot instead of defaulting to zero. A licensed professional still "
         "reviews the output."),
        ("What does Tax Agent not do?",
         "It computes no tax owed at return level, no state's own income tax, and places "
         "no trades. Municipal bonds are priced on their own server and stay outside "
         "every portfolio engine. Options, K-1 partnerships, digital assets and equity "
         "compensation are out of scope and the registry refuses them rather than "
         f"approximating. Each of the {len(servers)} servers publishes its own "
         "boundaries, rule by rule, on its page."),
        ("Is it free and open source?",
         "Yes, Apache-2.0 licensed, with no account to create and no API key. The "
         "servers run locally over stdio, no client data leaves the machine, and the "
         f"whole suite runs offline. Version {context['version']} is current."),
    ]

    rows = [
        ["Calculations",
         f"{commands} commands in tested Python, run locally"],
        ["Agent interface",
         f"{len(servers)} MCP servers over stdio, plus a CLI for the federal surface"],
        ["Engines",
         f"{len(engines)} implemented engines, each publishing what it will not claim"],
        ["Rules",
         f"Versioned packs; {context['authority_count']} rules carrying an authority "
         "and a legal effective date"],
        ["Evidence",
         "Every run pins the snapshot hash, rule bundle and hash, engine manifest and "
         "input hashes, and replays to an identical digest"],
        ["Tested",
         f"{report['total']} scripted cases, {report['suites']['console']} of them "
         "against live servers over JSON-RPC"],
        ["Refusals",
         "A designed outcome with a code: UNSUPPORTED_SCOPE, WRONG_RULE_YEAR, "
         "MISSING_BASIS, INFEASIBLE_CONSTRAINTS"],
        ["Execution", "None. No tool places an order, moves money or files a return"],
        ["Licence and cost", "Apache-2.0, free, no account"],
    ]

    return Page(
        path="compare/", title=title, description=description,
        keywords="best tax agent for Claude, best AI tax agent, Claude tax skills "
                 "comparison, open source tax agent, MCP tax server comparison, "
                 "tax loss harvesting agent",
        html=layout(
            context, path="compare/", title=title, description=description,
            keywords="best tax agent for Claude, best AI tax agent, Claude tax skills "
                     "comparison, open source tax agent, MCP tax server comparison",
            heading="How Tax Agent compares with other Claude tax skills",
            intro='<p class="lead">There are a lot of agent skills for tax now, and most '
                  "of the difference between them comes down to one question: when the "
                  "answer is a number, where did the number come from? This page lays "
                  "out what this plugin does, in checkable terms, and what it refuses to "
                  "do.</p>",
            trail=[("How it compares", "compare/")],
            og_type="article",
            sections=[
                Section("what-is-actually-in-the-box", "What is actually in the box",
                        table(["What", "Tax Agent"],
                              [[E(label), text] for label, text in rows])),
                Section("the-difference-that-matters", "The difference that matters",
                        "<p>A prompt-only skill and an engine-backed one look identical "
                        "in a demo. They diverge when a client asks how a figure was "
                        "reached. A capital loss carryforward produced by a language "
                        "model reading a prompt cannot be traced; one produced by "
                        "<code>calculate_loss</code> comes from a rule pack that cites "
                        "IRC section 1211(b), states the limit it applied, and names "
                        "what it ignored.</p>"
                        "<p>The same applies to the gaps. Every server publishes its own "
                        "boundaries on its page and in "
                        f"<a href=\"{SITE_URL}llms.txt\">llms.txt</a>, because an agent "
                        "that does not know a tool's boundary will walk straight past "
                        "it.</p>"),
                Section("questions-people-ask", "Questions people ask",
                        faq_block(questions)),
                Section("see-for-yourself", "See for yourself",
                        f'<p>The <a href="{SITE_URL}skills/">servers and commands</a> '
                        "are listed with every input they ask for and the reason they ask "
                        f"for it, and the <a href=\"{SITE_URL}cases.html\">case "
                        f"inventory</a> lists all {report['total']} scripted cases with "
                        "the file that defines each one. The code is on "
                        f'<a href="{REPO_URL}">GitHub</a>, and '
                        f'<a href="{SITE_URL}llms-full.txt">llms-full.txt</a> is the '
                        "whole documentation set in one file if you would rather hand it "
                        "to an agent.</p>"),
            ],
            extra=[
                {"@type": "Article", "@id": f"{SITE_URL}compare/#article",
                 "headline": title, "description": description,
                 "author": {"@id": f"{SITE_URL}#organization"},
                 "publisher": {"@id": f"{SITE_URL}#organization"},
                 "dateModified": context["lastmod"], "isAccessibleForFree": True,
                 "mainEntityOfPage": {"@id": f"{SITE_URL}compare/#webpage"}},
                {"@type": "SoftwareSourceCode", "@id": f"{SITE_URL}#source",
                 "name": "tax-skills", "codeRepository": REPO_URL,
                 "programmingLanguage": "Python", "runtimePlatform": "Python 3.11+",
                 "license": LICENSE_URL,
                 "author": {"@id": f"{SITE_URL}#organization"}},
                {"@type": "FAQPage", "@id": f"{SITE_URL}compare/#faq",
                 "mainEntity": [
                     {"@type": "Question", "name": question,
                      "acceptedAnswer": {"@type": "Answer", "text": answer}}
                     for question, answer in questions]},
            ]))


# --- the set -------------------------------------------------------------

def build_pages(context: Dict[str, Any]) -> List[Page]:
    """Every page besides the landing page, ready to write out."""
    servers = context["servers"]
    owner = {command.tool: server
             for server in servers for command in server.commands}

    def href(command: Any) -> str:
        return f"{SITE_URL}skills/{owner[command.tool].id}/{command.slug}/"

    pages = [servers_index_page(servers, context)]
    for server in servers:
        others = [other for other in servers if other.id != server.id]
        pages.append(server_page(server, context, others, href))
    for server in servers:
        for command in server.commands:
            pages.append(command_page(command, server, context))
    pages.append(cases_page(context))
    pages.append(comparison_page(context, servers))

    titles = [page.title for page in pages]
    if len(set(titles)) != len(titles):
        clash = sorted({t for t in titles if titles.count(t) > 1})
        raise ValueError(f"generated pages share a title, so they compete: {clash}")
    descriptions = [page.description for page in pages]
    if len(set(descriptions)) != len(descriptions):
        clash = sorted({d for d in descriptions if descriptions.count(d) > 1})
        raise ValueError(f"generated pages share a meta description: {clash}")
    return pages
