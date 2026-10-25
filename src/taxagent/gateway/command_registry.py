"""Every command this plugin exposes, assembled from the registries that define it.

The site needs one record per callable tool: what it returns, what it asks the
caller for and why, the requests it answers, and the limits of the server it
lives on. None of that is new information — it is spread across
``capabilities/tools.yaml`` (what exists), ``tax/calculators.py`` (the
calculation surface), the portfolio and household dispatchers (the workflow
surface), ``calculator_dispatcher.BOUNDARIES`` (what each calculation server
refuses), ``capabilities/engines.yaml`` (what each engine will not claim) and
``console/use_cases.py`` (the scripted cases that prove a tool runs). This
module joins them.

Two things are authored here rather than derived, because nothing in the code
records them yet:

``ASKS``
    The questions a person actually types, per tool. A page title built from a
    truncated summary reads like a database row; built from the question
    someone asks, it reads like the answer they were looking for.

``WHY``
    Why a command needs each input. The schemas say what a field is; they do
    not say what changes when it is wrong, which is the sentence a reviewer
    needs.

Both are keyed to things the code defines, and ``coverage_gaps()`` reports a
tool or input that has no entry and an entry that matches nothing, so the
tables cannot quietly drift from the surface they describe. A caller that
needs a complete set uses ``commands()``, which raises on any gap.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence, Tuple

import yaml

from ..application.bootstrap import PROJECT_ROOT
from ..console import use_cases as uc
from ..tax import calculators
from .calculator_dispatcher import BOUNDARIES
from .domain_dispatchers import (_SHARED_TOOLS, HouseholdDispatcher,
                                 PortfolioDispatcher)
from .server_registry import IDENTITY_ENV, SERVERS

CAPABILITIES_DIR = os.path.join(PROJECT_ROOT, "capabilities")

#: What people type, per tool. The first entry is the question the page is
#: titled with, so it is written to stand on its own in a search result.
ASKS: Dict[str, Tuple[str, ...]] = {
    "calculate_federal": (
        "What will I owe in federal tax on this income?",
        "How much does a long-term gain add to my federal tax?",
    ),
    "calculate_capgains": (
        "What rate will my long-term capital gain be taxed at?",
        "Can one gain be taxed at two different rates?",
    ),
    "calculate_niit": (
        "Do I have to pay the 3.8% investment income surtax?",
        "How much of my investment income does the surtax reach?",
    ),
    "calculate_amt": (
        "Will the alternative minimum tax apply to me?",
        "Does AMT reprice a long-term capital gain?",
    ),
    "calculate_qbi": (
        "How large is my section 199A deduction?",
        "Does the wage limit cut my pass-through deduction?",
    ),
    "calculate_loss": (
        "How much of a capital loss can I deduct this year?",
        "What happens to the rest of a capital loss?",
    ),
    "calculate_estate_tax": (
        "How much federal estate tax would be due?",
        "Do lifetime gifts use up the estate tax exclusion?",
    ),
    "calculate_gift_exclusion": (
        "How much can I give before a gift return is due?",
        "Does gift splitting double the annual exclusion?",
    ),
    "calculate_fiduciary_tax": (
        "What tax does a trust pay on income it keeps?",
        "Why does a trust reach the top rate so quickly?",
    ),
    "calculate_feie": (
        "How much foreign earned income can be excluded?",
        "What does the housing amount add to the exclusion?",
    ),
    "calculate_foreign_gift": (
        "Must I report a gift from family overseas?",
        "When does a foreign gift cross the Form 3520 line?",
    ),
    "calculate_section_179": (
        "How much equipment can I expense under section 179?",
        "Does heavy spending phase out the section 179 limit?",
    ),
    "calculate_entity_comparison": (
        "Would a C corporation cost less tax than an LLC?",
        "How do distributions change the C corporation answer?",
    ),
    "calculate_filing_penalty": (
        "What is the penalty for filing and paying late?",
        "Do the late filing and late payment penalties stack?",
    ),
    "calculate_entity_penalty": (
        "What does a late partnership return cost?",
        "Is the penalty charged per partner or per return?",
    ),
    "calculate_safe_harbour": (
        "What must I pay to avoid an underpayment penalty?",
        "Does the prior-year safe harbour rise with income?",
    ),
    "calculate_salt_cap": (
        "How much state and local tax can I deduct?",
        "Does a high income phase down the SALT deduction?",
    ),
    "calculate_state_coverage": (
        "Which states' own income tax can this compute?",
        "Is any state tax calculated here at all?",
    ),
    "calculate_muni_yield": (
        "What taxable yield matches this municipal bond?",
        "Does state tax change a muni's equivalent yield?",
    ),
    "calculate_muni_discount": (
        "Is my discount bond's accretion ordinary income?",
        "Where is the de minimis line on a discount bond?",
    ),
    "calculate_muni_premium": (
        "Must I amortize a municipal bond premium?",
        "Is there a loss at maturity on a premium bond?",
    ),
    "get_federal_capabilities": (
        "What federal tax can this server actually compute?",
        "What does the federal server refuse to calculate?",
    ),
    "get_estate_capabilities": (
        "What estate and gift tax does this server cover?",
        "Does it decide what belongs in the gross estate?",
    ),
    "get_international_capabilities": (
        "What cross-border tax does this server cover?",
        "Does it decide whether someone qualifies abroad?",
    ),
    "get_business_capabilities": (
        "What business tax does this server compute?",
        "Will it tell me which entity to choose?",
    ),
    "get_compliance_capabilities": (
        "Which penalties can this server compute?",
        "Does it work out the interest on late tax?",
    ),
    "get_muni_capabilities": (
        "What municipal bond tax does this server cover?",
        "Does it look up whether a bond is private activity?",
    ),
    "get_salt_capabilities": (
        "What does this server know about state tax?",
        "Which state packs are bound in this deployment?",
    ),
    "check_holdings": (
        "Which lots cannot support a tax calculation?",
        "What is missing from this holdings export?",
    ),
    "review_rebalance": (
        "How do I rebalance without realizing a big gain?",
        "Will rebalancing wash a loss I just harvested?",
    ),
    "review_lots": (
        "What gains and losses are sitting in this account?",
        "Which of my lots are long-term right now?",
    ),
    "optimize_harvest": (
        "Can this harvest be proven the lowest-tax one?",
        "Is there a selection that raises the cash for less tax?",
    ),
    "review_harvest": (
        "Which losses can I harvest to raise cash?",
        "How do I raise cash while capping realized gains?",
    ),
    "resolve_subject": (
        "Which accounts am I allowed to analyse?",
        "Which tax unit does this account belong to?",
    ),
    "get_run_status": (
        "Did that tax analysis actually finish?",
        "Is a completed run a complete answer?",
    ),
    "get_scenario": (
        "Where is the evidence behind that result?",
        "Which rule pack produced these figures?",
    ),
    "get_capabilities": (
        "What does this server cover, and what does it decline?",
        "Which engine answered, and what does it not claim?",
    ),
    "optimize_household": (
        "How should a whole household harvest together?",
        "Can a household-wide harvest be proven optimal?",
    ),
    "coordinate_household": (
        "How do I share one gain budget across accounts?",
        "How do UMA sleeves avoid washing each other's losses?",
    ),
}

#: Why a command needs an input. Keyed by field name, or by ``tool.field``
#: where the same name means different things on different commands.
WHY: Dict[str, str] = {
    "status": "Every band, threshold and exemption in the calculation is set by filing "
              "status.",
    "income": "Ordinary income fills the bands first, which decides where anything "
              "stacked on top of it lands.",
    "gain": "Long-term gain is taxed on its own schedule, so it is counted apart from "
            "ordinary income.",
    "calculate_federal.gain": "Long-term gain is stacked on top of ordinary income and "
                              "taxed on the preferential schedule, so it is supplied "
                              "separately.",
    "calculate_capgains.gain": "This is the gain being analysed: where it falls across "
                               "the 0, 15 and 20 per cent bands is the answer.",
    "calculate_amt.gain": "A capital gain inside AMTI keeps its preferential rate. "
                          "Taxing it at 26 or 28 per cent would overstate the liability "
                          "substantially.",
    "nii": "The surtax applies to the lesser of net investment income and the excess "
           "over the threshold, so neither figure implies the other.",
    "deduction": "Taxable income, and every band above it, moves with the deduction. "
                 "Left blank, the standard deduction is used.",
    "ordinary": "A gain is stacked on ordinary taxable income, so the same gain falls "
                "in different bands at different incomes.",
    "calculate_niit.magi": "The surtax reaches only income above a MAGI threshold, so "
                           "the excess is measured here rather than against taxable "
                           "income.",
    "calculate_salt_cap.magi": "The cap phases down with modified AGI above a "
                               "threshold, 30 cents per dollar, to a floor rather than "
                               "to nothing.",
    "amti": "The alternative calculation runs on its own base, which is not taxable "
            "income.",
    "regular_tax": "AMT is the excess of the tentative minimum over regular tax, so "
                   "both are needed before it can be said to apply at all.",
    "qbi": "The deduction starts as a percentage of qualified business income, before "
           "any limit is applied.",
    "taxable_income": "The wage and property limit and the service-business phase-out "
                      "both key off taxable income.",
    "wages": "Above the phase-in the deduction is capped by W-2 wages, so the cap "
             "cannot be computed without them.",
    "ubia": "Qualified property raises the wage cap, which is the alternative limb of "
            "the same limit.",
    "sstb": "A specified service business loses the deduction entirely above the "
            "phase-out, so this changes whether there is an answer, not just its size.",
    "loss": "Only part of a net capital loss is deductible in a year; this figure "
            "decides the split between now and the carryforward.",
    "gross_estate": "The rate schedule is applied to the taxable estate, which starts "
                    "from the gross figure.",
    "deductions": "Marital, charitable and debt deductions come off before the "
                  "schedule, so they change the bracket and not only the total.",
    "lifetime_taxable_gifts": "Lifetime gifts are added back and consume the same "
                              "unified credit, which is the part most often missed.",
    "dsue_amount": "A deceased spouse's unused exclusion is portable and adds to the "
                   "credit where portability was elected.",
    "gift_amount": "The exclusion is applied to the amount actually given, per "
                   "recipient.",
    "recipients": "The annual exclusion is per recipient, so the same total spread "
                  "over more recipients is treated differently.",
    "donors": "Two donors electing to split a gift double the exclusion available to "
              "it.",
    "noncitizen_spouse": "A gift to a non-citizen spouse has its own, much larger "
                         "figure instead of the unlimited marital deduction.",
    "ordinary_income": "The compressed fiduciary brackets apply to ordinary income, "
                       "and reach the top rate far sooner than an individual's would.",
    "long_term_gain": "Gains keep their preferential rates inside a trust, so they are "
                      "not taxed on the compressed schedule.",
    "foreign_earned_income": "The exclusion is capped, so how much of the income it "
                             "reaches depends on the income.",
    "qualifying_days": "The exclusion and the housing amount are both prorated over "
                       "the days the taxpayer qualified.",
    "housing_expenses": "The housing amount is the excess over a base figure, up to a "
                        "cap tied to the exclusion.",
    "amount_received": "The reporting threshold is a dollar figure, and whether it is "
                       "crossed is the whole question.",
    "source": "The threshold for a foreign corporation or partnership is far lower "
              "than for an individual or an estate.",
    "cost_placed_in_service": "The dollar limit falls one-for-one with spending above "
                              "the phase-out, so total cost sets the ceiling.",
    "elected_amount": "Expensing is an election. Left blank, the whole eligible cost "
                      "is treated as elected.",
    "business_taxable_income": "A second limit caps the deduction at business income "
                               "and carries the rest forward. Left blank, that limit "
                               "is skipped rather than guessed.",
    "business_income": "Both routes are computed on the same income, which is what "
                       "makes the comparison mean anything.",
    "owner_marginal_rate": "The pass-through route is taxed at the owner's rate, which "
                           "this calculation never guesses.",
    "distribution_fraction": "A C corporation is taxed twice only on what it "
                             "distributes, so the fraction drives the second layer.",
    "qualified_dividend_rate": "Distributed profit is taxed again at the dividend rate "
                               "the owner actually faces.",
    "passthrough_deduction": "A section 199A deduction applies to the pass-through "
                             "side alone, so it has to be supplied to compare fairly.",
    "unpaid_tax": "Both additions to tax are percentages of the tax that was not paid "
                  "on time.",
    "days_late": "Both penalties accrue monthly and a part month counts as a whole "
                 "one, so days rather than months decide the count.",
    "filed": "The late filing penalty is ten times the late payment one, so whether "
             "the return went in on time dominates the result.",
    "entity_type": "A partnership and an S corporation carry different per-owner "
                   "monthly figures.",
    "owners": "The penalty is charged per partner or shareholder, which is why it "
              "grows with the owner count rather than with the tax.",
    "months_late": "The charge is per month and capped, so the count sets both the "
                   "total and whether the cap bites.",
    "prior_year_tax": "One of the two safe harbours is a percentage of last year's "
                      "tax.",
    "current_year_projected_tax": "The other safe harbour is a percentage of this "
                                  "year's tax, and the smaller of the two is what has "
                                  "to be paid.",
    "prior_year_agi": "Above an AGI threshold the prior-year route rises from 100 to "
                      "110 per cent.",
    "withholding_and_payments": "What has already been paid in is subtracted from the "
                                "requirement to say what is still owed.",
    "state_and_local_tax_paid": "The deduction cannot exceed what was actually paid, "
                                "so the cap only bites above it.",
    "state": "Coverage is declared per state, and no state's own tax is computed in "
             "this deployment.",
    "municipal_yield": "The equivalent yield is this yield grossed up by the taxes the "
                       "exemption avoids.",
    "federal_rate": "The gross-up uses the marginal rate the next dollar of interest "
                    "would otherwise have faced.",
    "state_rate": "In-state interest escapes state tax as well. The standard formula "
                  "leaves this out and understates the equivalent yield by over a "
                  "point.",
    "state_exempt": "Out-of-state interest is taxed by the holder's own state, so the "
                    "same bond is worth less to them.",
    "niit_applies": "Exempt interest escapes the 3.8 per cent surtax too, which adds "
                    "to the equivalent yield.",
    "private_activity": "Interest on a private activity bond is an AMT preference "
                        "item, so the exemption is not complete.",
    "amt_applies": "The private activity adjustment only matters to a taxpayer who is "
                   "actually in AMT.",
    "issue_year": "Some treatments turn on when the bond was issued. Left blank, the "
                  "result says what it could not apply rather than assuming a year.",
    "purchase_price": "Discount and premium are both measured from what was paid "
                      "against the redemption price.",
    "redemption_price": "The other end of that measurement, which is not assumed to be "
                        "par.",
    "years_to_maturity": "The de minimis threshold and the amortization schedule are "
                         "both a function of the remaining term.",
    "subject_ref": "The account or household the analysis is scoped to. Naming one is "
                   "a request to read it, never a grant.",
    "document_ref": "Account metadata, lots and basis come from the export, and "
                    "nothing resolves until one has been read.",
    "as_of": "Holding periods and the 30-day wash-sale window are both measured from "
             "the analysis date.",
    "prices": "A gain cannot be computed without a price per security, and no price is "
              "ever fetched or guessed here.",
    "idempotency_key": "Repeating the key returns the first run instead of running "
                       "again, so a retry cannot spend a gain budget twice.",
    "target_weights": "Targets are supplied by the advisor. Inferring them from the "
                      "current holdings would make the portfolio its own benchmark.",
    "tolerance": "Drift below the tolerance is left alone, so small deviations do not "
                 "generate trades.",
    "gain_budget": "A cap on realized gains is a decision rather than a default, and "
                   "supplying one requires saying how it is measured.",
    "netting_basis": "Gross and net readings of the same budget give different "
                     "answers, so the server will not pick one for you.",
    "period": "A budget belongs to a tax period, and gains already realized in that "
              "period consume the allowance.",
    "cash_target": "The objective is proceeds by a date. The gain budget is the "
                   "constraint on reaching it, not the goal.",
    "withdrawal_account": "Cash is raised from a named account, which decides whose "
                          "lots are sold and whose budget is spent.",
    "planned_purchases": "A purchase a manager intends but has not placed can still "
                         "create a wash sale, and only the caller knows about it.",
    "run_id": "A run is addressed by its id. Transport success is not workflow "
              "completion.",
    "evidence_ref": "The stored evidence package is retrieved by reference, pinned to "
                    "the rule pack and snapshot the run used.",
}

#: Why a capability tool exists at all. One sentence, shared, so no page
#: invents its own reason for reading a registry.
CAPABILITY_RATIONALE = ("Reading the registry before promising anything is the "
                        "difference between a refusal and a plausible wrong answer.")

#: Calculators with a CLI route, as the path through ``cli.build_parser()``.
#: A test walks the parser and fails if one of these paths stops existing, so a
#: renamed subcommand cannot leave the site publishing a dead command line.
CLI_PATHS: Dict[str, Tuple[str, ...]] = {
    "federal": ("federal", "tax"),
    "capgains": ("federal", "capgains"),
    "niit": ("federal", "niit"),
    "amt": ("federal", "amt"),
    "qbi": ("federal", "qbi"),
    "loss": ("federal", "loss"),
}

#: Which engine scopes belong to which workflow server. The calculation
#: servers publish their boundaries through ``BOUNDARIES`` instead.
SERVER_SCOPES: Dict[str, Tuple[str, ...]] = {
    "portfolio": ("account",),
    "household": ("household", "household_coordinated"),
}


# --- records -------------------------------------------------------------

@dataclass(frozen=True)
class Input:
    """One argument a command takes, with the reason it is asked for."""

    field: str
    question: str
    why: str
    required: bool
    default: Optional[str]
    options: Tuple[str, ...] = ()

    @property
    def fallback(self) -> str:
        """What happens when the caller leaves it out."""
        if self.required:
            return "required"
        if self.default:
            return f"defaults to {self.default}"
        if self.default == "":
            return "blank means do not apply it"
        return "optional"


@dataclass(frozen=True)
class Command:
    """One callable tool, with everything a page about it needs."""

    tool: str
    server: str
    servers: Tuple[str, ...]
    mode: str
    #: What a page about it leads with: a sentence saying what it returns,
    #: rather than the short name the registry files it under.
    headline: str
    #: That short name, where the registry has one worth printing.
    label: str
    summary: str
    inputs: Tuple[Input, ...]
    asks: Tuple[str, ...]
    cases: Tuple[Dict[str, Any], ...]
    shell: str
    alternates: Tuple[Tuple[str, str], ...] = ()

    @property
    def slug(self) -> str:
        return self.tool.replace("_", "-")


@dataclass(frozen=True)
class Server:
    """One MCP server: a group of commands with shared limits."""

    id: str
    name: str
    summary: str
    instructions: str
    needs_identity: bool
    commands: Tuple[Command, ...]
    limits: Tuple[str, ...]
    engines: Tuple[Dict[str, Any], ...]
    authorities: Tuple[Tuple[str, str], ...]
    cases: Tuple[Dict[str, Any], ...]
    shell: str

    @property
    def slug(self) -> str:
        return self.id


# --- sources -------------------------------------------------------------

def _yaml(name: str, key: str) -> List[Dict[str, Any]]:
    with open(os.path.join(CAPABILITIES_DIR, name), encoding="utf-8") as handle:
        return yaml.safe_load(handle).get(key, []) or []


def _declared_tools() -> List[Dict[str, Any]]:
    return _yaml("tools.yaml", "tools")


#: The dispatcher behind each workflow server, so a tool exposed by both can
#: be published once and still report what the other server says about it.
WORKFLOW_DISPATCHERS = {"portfolio": PortfolioDispatcher, "household": HouseholdDispatcher}


def _summary_on(tool: str, server_id: str) -> Optional[str]:
    """How one server describes a tool, where that server declares it itself."""
    cls = WORKFLOW_DISPATCHERS.get(server_id)
    if cls is None:
        return None
    if tool == cls.capability_tool:
        return " ".join(cls.capability_description.split())
    declaration = cls.tools.get(tool) or _SHARED_TOOLS.get(tool)
    return " ".join(declaration["description"].split()) if declaration else None


def _workflow_tables() -> Dict[str, Dict[str, Any]]:
    """Every workflow tool declaration, by tool name."""
    table: Dict[str, Dict[str, Any]] = {}
    for cls in (PortfolioDispatcher, HouseholdDispatcher):
        for name, declaration in cls.tools.items():
            table.setdefault(name, declaration)
        table.setdefault(cls.capability_tool,
                         {"description": cls.capability_description,
                          "inputSchema": {"type": "object", "properties": {}}})
    for name, declaration in _SHARED_TOOLS.items():
        table.setdefault(name, declaration)
    return table


def _calculator_of(tool: str) -> Optional[Dict[str, Any]]:
    if not tool.startswith("calculate_"):
        return None
    calc_id = tool[len("calculate_"):]
    return calculators.spec(calc_id) if calc_id in calculators.CALCULATOR_IDS else None


def _capability_domain(tool: str) -> Optional[str]:
    for domain in BOUNDARIES:
        if tool == f"get_{domain}_capabilities":
            return domain
    return None


def _why(tool: str, field: str) -> Optional[str]:
    return WHY.get(f"{tool}.{field}") or WHY.get(field)


def _first_sentence(text: str) -> str:
    """The first sentence, where a sentence ends before a capital letter.

    Splitting on ". " alone cut "e.g. \"2026\"" in half and left a field
    asking for a "Tax period the budget applies to, e.g".
    """
    flat = " ".join(text.split())
    match = re.search(r"\.\s+(?=[A-Z])", flat)
    head = flat[: match.start()] if match else flat
    return head.rstrip(".")


# --- inputs --------------------------------------------------------------

def _calculator_inputs(tool: str, spec: Dict[str, Any]) -> Tuple[Input, ...]:
    """A calculator's fields. Nothing is required: every field has a default
    the form shows, and a blank default means "do not apply this"."""
    found = []
    for field in spec["fields"]:
        why = _why(tool, field["name"])
        if why is None:
            raise KeyError(f"{tool}.{field['name']} has no entry in WHY")
        found.append(Input(
            field=field["name"],
            question=field["label"],
            why=why,
            required=False,
            default=str(field.get("default", "")),
            options=tuple(field.get("options") or ()),
        ))
    return tuple(found)


def _schema_inputs(tool: str, schema: Dict[str, Any]) -> Tuple[Input, ...]:
    required = set(schema.get("required") or ())
    found = []
    for field, declaration in (schema.get("properties") or {}).items():
        why = _why(tool, field)
        if why is None:
            raise KeyError(f"{tool}.{field} has no entry in WHY")
        question = _first_sentence(declaration.get("description", "") or field)
        found.append(Input(
            field=field,
            question=question,
            why=why,
            required=field in required,
            default=None,
            options=tuple(declaration.get("enum") or ()),
        ))
    return tuple(found)


# --- shell lines ---------------------------------------------------------

def _mcp_line(server_id: str) -> str:
    """How that server is started, from the registry's own identity needs."""
    spec = SERVERS[server_id]
    prefix = "".join(f"{name}=... " for name in IDENTITY_ENV) if spec.needs_identity else ""
    return f"{prefix}scripts/mcp_server.sh --server {server_id}"


def _cli_line(calc_id: str, inputs: Sequence[Input]) -> Optional[str]:
    """The CLI call for a calculator, with the registry's own defaults."""
    path = CLI_PATHS.get(calc_id)
    if not path:
        return None
    arguments = []
    for entry in inputs:
        if not entry.default:
            continue
        flag = "--" + entry.field.replace("_", "-")
        if entry.options and set(entry.options) <= {"yes", "no"}:
            if entry.default == "yes":
                arguments.append(flag)
            continue
        arguments.append(f"{flag} {entry.default}")
    return " ".join(["python3 -m taxagent", *path, *arguments])


# --- assembly ------------------------------------------------------------

def _command(tool: str, server_id: str, servers: Sequence[str], mode: str) -> Command:
    spec = _calculator_of(tool)
    domain = _capability_domain(tool)
    workflow = _workflow_tables().get(tool)

    if spec is not None:
        inputs = _calculator_inputs(tool, spec)
        summary, label = spec["summary"], spec["title"]
        headline = _first_sentence(summary)
        shell = _cli_line(spec["id"], inputs) or _mcp_line(server_id)
    elif domain is not None:
        inputs = ()
        headline = label = BOUNDARIES[domain]["title"]
        summary = (f"Which calculators taxagent-{domain} exposes, what it will not "
                   "compute, and the rule pack its figures are pinned to.")
        shell = _mcp_line(server_id)
    elif workflow is not None:
        inputs = _schema_inputs(tool, workflow["inputSchema"])
        summary = " ".join(workflow["description"].split())
        headline, label = _first_sentence(summary), tool
        shell = _mcp_line(server_id)
    else:
        raise KeyError(f"{tool} is declared in tools.yaml but nothing describes it")

    asks = ASKS.get(tool)
    if not asks:
        raise KeyError(f"{tool} has no entry in ASKS, so no page could be titled")

    cases = tuple(case for case in uc.USE_CASES
                  if case["tool"] == tool and case["server"] == f"taxagent-{server_id}")
    # A tool two servers expose is published once. Where the other server
    # describes it differently, that description is carried rather than lost.
    alternates = tuple(
        (other, elsewhere)
        for other in servers if other != server_id
        for elsewhere in [_summary_on(tool, other)]
        if elsewhere and elsewhere != summary)
    return Command(tool=tool, server=server_id, servers=tuple(servers), mode=mode,
                   headline=headline, label=label, summary=summary, inputs=inputs,
                   asks=tuple(asks), cases=cases, shell=shell, alternates=alternates)


def commands() -> Tuple[Command, ...]:
    """Every callable tool, once, under the first server that exposes it."""
    declared = [t for t in _declared_tools() if t.get("status") == "implemented"]
    exposing: Dict[str, List[str]] = {}
    for entry in declared:
        exposing.setdefault(entry["name"], []).append(entry.get("server", ""))

    built: Dict[str, Command] = {}
    for entry in declared:
        tool = entry["name"]
        if tool in built:
            continue
        built[tool] = _command(tool, entry.get("server", ""), exposing[tool],
                               entry.get("mode", ""))
    return tuple(built.values())


def internal_operations() -> Tuple[str, ...]:
    return tuple(t["name"] for t in _declared_tools()
                 if t.get("status") == "internal_operation")


def engines() -> Tuple[Dict[str, Any], ...]:
    return tuple(_yaml("engines.yaml", "engines"))


def _server_limits(server_id: str, covered: Sequence[Dict[str, Any]]) -> Tuple[str, ...]:
    """What this server will not do, as the registries state it."""
    if server_id in BOUNDARIES:
        limits = tuple(" ".join(line.split())
                       for line in BOUNDARIES[server_id]["not_computed"])
    else:
        limits = tuple(" ".join(limit.split())
                       for engine in covered
                       for limit in (engine.get("limitations") or ()))
    if not limits:
        raise ValueError(f"the {server_id} server publishes no limits for its page")
    return limits


def _authorities(server_id: str) -> Tuple[Tuple[str, str], ...]:
    """The rule pack bound to this server, rule by rule.

    A calculation server either names a domain pack or, like the federal one,
    reads the income rules directly; the portfolio and household servers read
    the investment rules the same way their engines do. Either way the
    authority comes from the pack rather than from a sentence on a page.
    """
    from ..decisions.rule_registry import (RulePackError, default_rules,
                                           domain_rules, income_rules)

    domain = BOUNDARIES.get(server_id, {}).get("rule_domain")
    try:
        if domain:
            pack = domain_rules(domain, 2026)
        elif server_id in BOUNDARIES:
            pack = income_rules(2026)
        else:
            pack = default_rules(2026)
    except RulePackError:
        return ()
    return tuple(sorted(pack.authorities.items()))


def servers() -> Tuple[Server, ...]:
    """Every server, with the commands, limits and cases that belong to it."""
    all_commands = commands()
    declared = {entry["id"]: entry for entry in _yaml("tools.yaml", "servers")}
    found = []
    for server_id, entry in declared.items():
        scopes = set(SERVER_SCOPES.get(server_id, ()))
        covered = tuple(engine for engine in engines()
                        if scopes & set(engine.get("scopes") or ()))
        owned = tuple(command for command in all_commands if command.server == server_id)
        if not owned:
            raise ValueError(f"the {server_id} server has no commands to publish")
        found.append(Server(
            id=server_id,
            name=entry["name"],
            summary=" ".join(entry["summary"].split()),
            instructions=" ".join(SERVERS[server_id].instructions.split()),
            needs_identity=bool(entry.get("needs_identity")),
            commands=owned,
            limits=_server_limits(server_id, covered),
            engines=covered,
            authorities=_authorities(server_id),
            cases=tuple(case for case in uc.USE_CASES
                        if case["server"] == f"taxagent-{server_id}"),
            shell=_mcp_line(server_id),
        ))
    return tuple(found)


def coverage_gaps() -> Dict[str, List[str]]:
    """Tools and inputs with no documentation, and documentation with no tool.

    Reported rather than raised so a test can show every gap at once instead
    of the first one.
    """
    declared = [t for t in _declared_tools() if t.get("status") == "implemented"]
    names = {t["name"] for t in declared}
    tables = _workflow_tables()

    pairs = set()
    for tool in sorted(names):
        spec = _calculator_of(tool)
        if spec is not None:
            pairs |= {(tool, field["name"]) for field in spec["fields"]}
        elif tool in tables:
            schema = tables[tool]["inputSchema"]
            pairs |= {(tool, field) for field in (schema.get("properties") or {})}

    missing_asks = sorted(name for name in names if not ASKS.get(name))
    missing_why = sorted(f"{tool}.{field}" for tool, field in pairs
                         if _why(tool, field) is None)
    used = {f"{tool}.{field}" for tool, field in pairs} | {field for _, field in pairs}
    return {
        "tools_without_asks": missing_asks,
        "inputs_without_why": missing_why,
        "asks_without_a_tool": sorted(set(ASKS) - names),
        "why_without_an_input": sorted(set(WHY) - used),
    }
