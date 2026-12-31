"""The pack's own checks: what every file under the pack must satisfy at every release.

They are public, so they screen for shapes, never for names. Each addition to the pack appends its checks here.
The file runs wherever the pack does, in the repository that holds it and in a release clone alike, so it looks at
the pack and never above it. Python 3.9 or later; the standard library and pytest only.
"""

from __future__ import annotations

import functools
import importlib.util
import os
import re
import shlex
import shutil
import subprocess
from pathlib import Path

import pytest

PACK = Path(__file__).resolve().parents[1]
STARTER = PACK / "starter"
PROCESS = STARTER / "docs" / "process.md"

# The documented placeholders and only them. A token is two braces, an upper-case name and two braces.
PLACEHOLDERS = {
    "PROJECT",
    "OWNER",
    "REPO_URL",
    "PACKAGE",
    "TEST_COMMAND",
    "LINT_COMMAND",
    "INTERPRETER",
    "QUOIN_VERSION",
}
TOKEN = re.compile(r"\{\{([A-Z_]+)\}\}")

# A fill comment is one line: what the adopter fills, a semicolon, the rule the fill follows. FILL_OPEN finds every
# comment that starts like one, so a malformed comment cannot slip past by missing the grammar's first characters.
# FILL_GRAMMAR says it in the failure messages.
FILL = re.compile(r"<!-- fill: [^>]+ -->")
FILL_OPEN = re.compile(r"<!--\s*fill\b", re.IGNORECASE)
FILL_GRAMMAR = "<!-- fill: what is filled; the rule it follows -->, on one line"

# The shapes of an address and of a key or a token, which appear nowhere in the pack. This file's own text matches
# none of them; an example needed by a test is built at run time from pieces.
SHAPES = {
    "email": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "openai-key": re.compile(r"sk-[A-Za-z0-9_-]{20,}"),
    "github-token": re.compile(r"gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{22,}"),
    "aws-key": re.compile(r"AKIA[0-9A-Z]{16}"),
    "slack-token": re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"),
    "private-key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "jwt": re.compile(r"eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
}

# The starter's document checker reads links this way: a line that starts with three backticks or three tildes
# opens or closes a fence, and every other line outside a fence has its code spans removed before its links are read.
FENCES = ("```", "~~~")
CODE_SPAN = re.compile(r"`[^`]*`")
LINK = re.compile(r"\]\(([^)\s]+)\)")
SCHEME = re.compile(r"[A-Za-z][A-Za-z0-9+.-]+:")

SKIPPED_DIRS = {".git", "__pycache__", ".pytest_cache"}
SKIPPED_FILES = {".git"}  # a worktree's `.git` is a file, git's and not the pack's

# The contract's shape: every `## ` and `### ` heading of the starter's process.md, exact and in order. The other
# starter files cite these sections by name.
PROCESS_HEADINGS = [
    "## Purpose and principles",
    "## Session types",
    "### I. Ideation session",
    "### II. The loop — one item, two sessions",
    "### III. Survey session",
    "### Small-change lane",
    "## Adversarial review protocol",
    "### The gate transitions",
    "## Handoff economics",
    "## Doc taxonomy",
    "## Canonical and pointer sites",
    "## Model policy",
    "### The binding table",
    "### The seats",
    "### Counsel triggers",
    "### The cap",
    "### Dispatch",
    "## Roadmap upkeep",
    "## Budgets",
    "## Conventions",
    "## History",
    "## Extension — measurement work",
    "## Extension — binding blocks verified in an overlay",
]

# The extensions: sections an adopter keeps or deletes whole, each opening with the sentence that says when to adopt
# it. The core never refers to one, so deleting either leaves nothing dangling.
EXTENSIONS = ("## Extension — measurement work", "## Extension — binding blocks verified in an overlay")
EXTENSION_OPENING = "Adopt this extension when"

# A deleted extension's own vocabulary, which nothing left behind may use. The measurement extension's: counsel
# triggers 7–9, named alone or as the end of a range ("triggers 1–9"), the bare range "7–9" when it is not part of
# a longer number ("17–95" is another range), and the names of two of its rules, "Gates from bounds" (also written
# "gates-from-bounds") and "The run window is frozen". Each of the two names occurs in the pack nowhere but in that
# section of the starter's process.md and in this file (a grep over the whole of pack/ showed it when they were
# chosen), so a trace of one in another file of the starter is a rule of the deleted section that outlived it. The
# overlay extension's: the word "overlay" and the tool's name "plan_blocks", which the core of process.md never uses
# (it speaks of a binding block) and the starter's other files use only in the satellites below, so a trace of either
# in the core is the core leaning on the extension.
EXTENSION_TRACES = {
    EXTENSIONS[0]: re.compile(
        r"triggers? (?:[1-6][–-])?[7-9]\b|(?<!\d)7–9(?!\d)|gates[ -]from[ -]bounds|run window", re.IGNORECASE
    ),
    EXTENSIONS[1]: re.compile(r"overlay|plan_blocks", re.IGNORECASE),
}
# What goes with a deleted extension besides its section, each as (a path relative to the starter, the one section of
# it that serves the extension), the file whole where the section is None: the overlay extension's tool, the tool's
# tests and the runbook's section on applying a plan's blocks. ADOPTING.md names all three where it tells an adopter
# to delete the extension.
EXTENSION_SATELLITES = {
    EXTENSIONS[1]: (
        ("tools/plan_blocks.py", None),
        ("tests/tools/test_plan_blocks.py", None),
        ("docs/runbooks/worktree-sessions.md", "## 4. Applying a plan's blocks"),
    )
}

# process.md's word budget, counted as the budget check counts words: whitespace-split tokens.
PROCESS_WORDS = 12_800
# The starter's document check. The pack's tests load it by its path and run it as `python3 -I <path>`, since they
# cannot import the starter as a package.
DOC_BUDGETS = STARTER / "tools" / "doc_budgets.py"

# A `(#anchor)` in process.md, and a link into process.md from anywhere in the starter, as raw text: a reference a
# reader can follow is checked whether or not it sits in code.
ANCHOR_LINK = re.compile(r"\(#([^)\s]*)\)")
PROCESS_ANCHOR = re.compile(r"process\.md#([\w-]+)")

# The boot files and document stubs the starter ships besides process.md, the seat charters, the runbooks, the tools
# and the skeletons, relative to the starter. Each is complete as shipped: its sections and its rules of upkeep, with
# placeholders and fill comments where a project's facts go.
BOOT_FILES = [
    "CLAUDE.md",
    "AGENTS.md",
    "README.md",
    ".gitignore",
    "docs/process-log.md",
    "docs/roadmap.md",
    "docs/id-registry.md",
    "docs/designs/.gitkeep",
    "docs/plans/README.md",
    "docs/handoffs/README.md",
    "docs/explainers/00-index.md",
]
KEPT_EMPTY = {"docs/designs/.gitkeep"}

# The gate's launcher, a bash script the starter ships executable, and the starter's two runbooks. The launcher is run
# as `bash <path>` from a path built from this file, never from the working directory: the pack's tests also run in a
# release clone, where there is no `pack/`. The gate transition table is process.md's alone; its header row is what a
# runbook would carry if it copied the table instead of citing it.
GATE = STARTER / "tools" / "codex_gate.sh"
RUNBOOKS = STARTER / "docs" / "runbooks"
RUNBOOK_NAMES = ("codex-gate.md", "worktree-sessions.md")
TABLE_HEADER = "| Event |"

# The research stack (process.md §III). The survey document ships its six sections, each opening with its one-line
# upkeep rule and holding nothing else but the sweep log's and the index's table headers; the papers index is §6,
# where `tools/lit.py index` reads it. The queue ends with its table, since `lit.py fetch --queue` appends its rows
# at the end of the file. The setup handoff has the contract's five sections (process.md §Handoff economics), and its
# manifest the fill cells the adoption writes beside the pack's version.
SURVEY = STARTER / "docs" / "reports" / "literature-review.md"
SURVEY_SECTIONS = [
    "## 1. The field's prior art",
    "## 2. What is settled",
    "## 3. Open questions",
    "## 4. Sweep log",
    "## 5. Watchlist",
    "## 6. Local papers index (`docs/papers/`)",
]
UPKEEP = re.compile(r"\*Upkeep: [^*]+\*")
QUEUE = STARTER / "docs" / "papers" / "REQUESTS.md"
QUEUE_TABLE = ["| # | DOI / URL | Title (authors, venue, year) | Needed by (memo) | Why | Status |", "|" + "---|" * 6]
SETUP_HANDOFF = STARTER / "docs" / "handoffs" / "HANDOFF-research-setup.md"
HANDOFF_SECTIONS = [
    "## Prerequisites",
    "## EXECUTE",
    "## ESCALATE, do not improvise",
    "## What happens after",
    "## Component manifest",
]
# Code carries one placeholder: the literature tool's default for its repository URL, which adoption
# fills. Built from pieces, as this file builds every example it must not carry.
CODE_SUFFIXES = (".py", ".sh")
REPO_URL_TOKEN = "{" * 2 + "REPO_URL" + "}" * 2

# CLAUDE.md's digest section, found by the start of its heading, and the section citation its bullets carry: a `§`,
# then a section of process.md named by its heading's text or, for a session type, its numeral, up to a comma, a
# semicolon or a closing parenthesis (group 1); and, when a comma follows, what the citation says after it, up to a
# semicolon or a closing parenthesis (group 2): the cited section's subsection ("§Model policy, Dispatch"), a stage
# ("§II, stages 3 and 5") or other words of the sentence ("§II, the hard stop").
DIGEST = "## Way of working"
SECTION_CITATION = re.compile(r"§([^,;)]+)(?:,([^;)]*))?")

# What reads as a commit hash at a status site is the starter's document check's rule (`doc_budgets().SHA`), the one an
# adopter's check applies: this file keeps no copy of it.
# The token the adopter fills with the pack's tag and commit: a hash by the time it is written, so no status site has
# it.
VERSION_TOKEN = "{{QUOIN_VERSION}}"

# A model, by its id or its alias, is named as the binding table writes it: an id is a family name and a version, an
# alias the family name alone. One may stand only where a single edit rebinds it: a row of the binding table
# (process.md, Model policy), a seat file's frontmatter, and a row of the table of what degrades in SETUP.md. Nothing
# in this file spells an id, this pattern included: an example is built at run time from pieces.
MODEL_ID = re.compile(r"claude-[a-z]+-\d+(-\d+)?|`(?:fable|opus|sonnet|haiku)`|(?<=^model: )(?:fable|opus|sonnet|haiku)$", re.M)
BINDING_TABLE = "### The binding table"
BINDING_HEADER = ["Role", "Default", "Stand-in", "Where set"]
DEGRADE_TABLE = "## What degrades without each piece"
# The binding table's rows for the seats: the role cell's text, and the agent type and seat file the row binds.
SEAT_ROLES = {"Counsel": "counsel", "Reviewer": "reviewer"}
# What every seat file removes, whatever its model: the file-writing tools (process.md, Model policy, The seats).
SEAT_TOOLS_REMOVED = "Edit, Write, NotebookEdit"
# The start of a Default cell: the model (its id or its alias) in backticks, a comma, the effort, and the word 'effort'.
DEFAULT_CELL = re.compile(r"`([^`]+)`, (\w+) effort")
# The sections of the reviewer charter that process.md cites by name (Model policy, The seats): its Cover and Report
# brief the second whole-branch review, and its Gate mode is what the seat does for a gate round the gate's tool cannot
# run. A rename would leave the contract citing a section that is not there.
REVIEWER_SECTIONS = ["## Cover", "## Report", "## Gate mode"]

# The gate launcher is a script run directly, never under an interpreter: a reader told to run it through the Python
# tools' interpreter (`{{INTERPRETER}} tools/codex_gate.sh`, `python3 -I tools/codex_gate.sh`) or a shell (`bash …`) is
# told wrong. An interpreter, its flags, then a path that ends in the launcher's name; the whitespace may wrap a line.
INTERPRETED_GATE = re.compile(
    r"(?<![\w./-])(?:\{\{INTERPRETER\}\}|python[\d.]*|(?:ba|z|da)?sh|node)(?![\w./-])(?:\s+-\S+)*\s+\S*codex_gate\.sh"
)

# The skeletons (process.md §Doc taxonomy, the Skeletons row): fifteen templates under
# docs/skeletons/, each a document's house shape as a title and headings with one line of guidance under each and no
# content, and the four session kickoff prompts the owner copies into a gitignored local/. The names are exact.
SKELETONS = STARTER / "docs" / "skeletons"
SKELETON_NAMES = [
    "design.md",
    "plan.md",
    "handoff.md",
    "results.md",
    "report.md",
    "explainer.md",
    "pr-description.md",
    "cold-read.md",
    "gate-focus.md",
    "counsel-package.md",
    "reviewer-package.md",
    "kickoff-planning-session.md",
    "kickoff-implementation-session.md",
    "kickoff-pickup-session.md",
    "kickoff-survey-session.md",
]
# The PR description's headings, exact and in order (process.md §II, Reports to the owner): the briefing's seven
# sections, then the record's five, which the description folds below the briefing.
PR_DESCRIPTION_SECTIONS = [
    "## What this is",
    "## What was done",
    "## What was found",
    "## What it means",
    "## What's next",
    "## What I need from you",
    "## How it was checked",
    "## Test evidence and gates",
    "## Rulings made in the owner's place",
    "## Seat log",
    "## Cost",
    "## Open and ungated",
]
# The cold-read brief's headings, exact and in order: the reader, the five questions, what stopped the reader, the
# one question it would put, the shape of the return, and the briefing it reads.
COLD_READ_SECTIONS = [
    "## The reader",
    "## The questions",
    "## What stopped the reader",
    "## The first question",
    "## The return",
    "## The briefing",
]
# A kickoff is a prompt pasted into a session: it opens with the launch line, the command that starts the session, which
# leaves the model to the binding table (an id is written only there) and the effort to the owner's confirmation.
KICKOFF = "kickoff-"
LAUNCH = "## Launch"
LAUNCH_TOKENS = ("claude --model ‹", "the binding table", "--effort xhigh")
ATX = re.compile(r"(#{1,6}) ")

# The guide to the two paths. It has three sections, exact and in order. Path B holds one fenced block, the kickoff
# prompt of the fusion session, which an adopter pastes into a session: a link in it would resolve nothing, so it holds
# none, and it names what the session reads and makes. The reconciliation checklist is a table of three columns whose
# rows are the eleven decisions a fusion session makes, in this order, the host's choice left empty.
ADOPTING = PACK / "ADOPTING.md"
ADOPTING_SECTIONS = [
    "## Path A — a fresh repository",
    "## Path B — an existing repository: the fusion session",
    "## The reconciliation checklist",
]
PROMPT_NAMES = (
    "planning class",
    "mechanics/README.md",
    "starter/docs/process.md",
    "reconciliation checklist",
    "design doc",
    "to begin with",
    "pull request",
)
CHECKLIST_HEADER = ["Decision", "The pack's default", "The host's choice"]
CHECKLIST_DECISIONS = [
    "Layout and vocabulary",
    "Commit style",
    "The host's quality gates as the fast suite",
    "The PR review as the owner's gate",
    "The models available and the seats' binding",
    "Codex's availability",
    "Budgets on or off",
    "The id registry on or off",
    "The handoff threshold",
    "Where the ledger lives",
    "The host's own privacy rules for documents",
]

# The environment guide. The table of what degrades without each piece stands under the heading DEGRADE_TABLE spells,
# since the model-id check finds the rows where a model may stand by its id or its alias. It has a header, a separator
# and at least DEGRADE_ROWS rows, and a row for each piece of DEGRADE_PIECES, found in the first cell.
SETUP = PACK / "SETUP.md"
DEGRADE_ROWS = 4
DEGRADE_PIECES = ("codex", "superpowers", "uv")

# The index of the mechanics path B picks from: a table of three columns with a row for each mechanic, in this order,
# its name as code in a link to its page, [`name`](name.md), which INDEX_CELL reads, and the third column one of three
# values.
MECHANICS_INDEX = PACK / "mechanics" / "README.md"
INDEX_HEADER = ["Mechanic", "One line", "Path B"]
PATH_B = {"first", "later", "measurement only"}
MECHANICS = [
    "roadmap-as-the-spec",
    "design-docs",
    "the-two-session-loop",
    "plans",
    "adversarial-gates",
    "model-policy-and-seats",
    "counsel-triggers",
    "subagent-driven-development",
    "handoffs-and-monitors",
    "one-home-per-fact",
    "worktrees-and-checkouts",
    "survey-and-literature",
    "explainers",
    "working-with-the-owner",
    "evidence-rules",
    "the-small-change-lane",
]
INDEX_CELL = re.compile(r"\[`([^`]+)`\]\([^)]*\)")
NAME_SPAN = re.compile(r"`([a-z][a-z-]*)`")

# The pages of the mechanics, one shape for all sixteen. A page is mechanics/<name>.md. It opens with its title, the
# mechanic's name in words, and its second-level headings are PAGE_SECTIONS, exact and in order. Its Files are bullets
# that open with a link, the path from the pack root as the text and the same path from the page as the target, to a
# path of the starter, and say what that file holds; its Variants open with the default, DEFAULT_VARIANT, before the
# alternatives; its Grafting is a numbered list whose last step, ENTERING_LATER, says which text of the contract a host
# that takes the mechanic later keeps out until then, and where. A page carries no date and names no model, and it cites
# the contract by section instead of copying its rules. Every mechanic of MECHANICS has its page: the checks over the
# pages found would pass over a missing one, so its absence is a check of its own.
MECHANICS_DIR = PACK / "mechanics"
PAGE_SECTIONS = ["## What", "## Why", "## Files", "## Depends on", "## Variants", "## Grafting"]
FILES_BULLET = re.compile(r"- \[([^\]]+)\]\(([^)\s]+)\)")
STEP = re.compile(r"(\d+)\. ")
ENTERING_LATER = re.compile(r"\d+\. \*\*Entering later\.\*\* ")
DEFAULT_VARIANT = "- **The default.** "
# A date in either form a page might give one: 2000-01-31, or a month's name with a year, which a wrapped page may break
# over two lines (GAP). A model's name in a page's prose is its own check, since MODEL_ID sees an id or a backticked
# alias only.
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
GAP = r"(?:[ \t]+|[ \t]*\n[ \t]*)"
ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
MONTH_YEAR = re.compile(
    rf"\b(?:{MONTHS}|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)\.?{GAP}"
    rf"(?:\d{{1,2}}(?:st|nd|rd|th)?,?{GAP})?\d{{4}}\b"
    rf"|\b\d{{1,2}}{GAP}(?:{MONTHS}){GAP}\d{{4}}\b"
)
MODEL_WORD = re.compile(r"\b(?:fable|opus|sonnet|haiku)\b", re.IGNORECASE)

# The wording that a report to the owner no longer has (process.md §II, Reports to the owner): the contract once asked
# for a layer of plain words at the top of a report, and a file that still says so states a rule the contract has
# dropped. The phrases are found as `retired_wording_hits` reads them, in every text file of the pack but those of
# REPORT_WORDING_EXEMPT, the paths from the pack root: the changelog, which records the change in the old words, and
# this file, which names them.
RETIRED_REPORT_WORDING = (
    "high-level layer",
    "layered description",
    "in layers",
    "top layer",
    "done, results, recommendations",
)
REPORT_WORDING_EXEMPT = ("CHANGELOG.md", "tests/test_pack.py")

# The path-B host, the repository a fusion session is rehearsed on (ADOPTING.md, Path B): a small service whose
# conventions differ from the starter's defaults on purpose. It is a repository in miniature, with a unittest suite and
# a make target of its own, so the pack's collection skips it (conftest.py) and a test here runs its check as the host's
# CI does. HOST_FILES names its twelve files, each with the text that carries the convention it exists for; an empty
# tuple is a file the service needs and no convention rides on. The tab in the Makefile's recipe is part of its
# convention. The host knows nothing of the pack, so no file names it.
HOST = PACK / "tests" / "fixtures" / "host"
# Folders of the starter's layout that the host must not have: it keeps its decisions in docs/adr/ and its operations in
# docs/runbook.md, and has no designs, no reports and no runbooks folder. `make check` is given HOST_CHECK_SECONDS.
HOST_ABSENT = ("docs/designs", "docs/reports", "docs/runbooks")
HOST_CHECK_SECONDS = 120
HOST_FILES = {
    "README.md": (),
    "CONTRIBUTING.md": ("SVC-<n>: <subject>", "squash"),
    "CODEOWNERS": ("* @example-org/svc-maintainers",),
    ".github/PULL_REQUEST_TEMPLATE.md": (),
    ".github/workflows/ci.yml": ("push", "pull_request", "make check"),
    "Makefile": ("\n\tPYTHONPATH=src python3 -m unittest discover -s tests -t .\n",),
    "docs/adr/0001-record-architecture-decisions.md": ("## Status", "## Context", "## Decision", "## Consequences"),
    "docs/runbook.md": ("## Start", "## Stop", "## Health check", "## Rollback"),
    "src/svc/__init__.py": (),
    "src/svc/app.py": ("def handle(request: dict) -> dict:",),
    "tests/__init__.py": (),
    "tests/test_app.py": ("from svc.app import handle",),
}


def relative(path: Path) -> str:
    return path.relative_to(PACK).as_posix()


def line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def all_files(root: Path | None = None) -> list[Path]:
    """Every file under `root` (the pack by default), in path order. The directories of `SKIPPED_DIRS` (.git and the
    caches) are pruned with their files; the one file left out is a worktree's `.git`, so a regular file named like a
    cache directory is read."""
    found = []
    for directory, subdirs, names in os.walk(PACK if root is None else root):
        subdirs[:] = [name for name in subdirs if name not in SKIPPED_DIRS]
        found += [Path(directory) / name for name in names if name not in SKIPPED_FILES]
    return sorted(found)


def text_files(root: Path | None = None) -> list[Path]:
    """Every file of `all_files(root)` (the pack by default) that decodes as UTF-8, in path order."""
    found = []
    for path in all_files(root):
        try:
            path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        found.append(path)
    return found


def not_utf8_text(root: Path | None = None) -> list[str]:
    """`<path>: <why>` for every file under `root` (the pack by default), outside .git and the caches, that is not
    UTF-8 text: its bytes are not valid UTF-8, or it holds a NUL byte, as UTF-16 or UTF-32 text does in every ASCII
    character."""
    base = PACK if root is None else root
    found = []
    for path in all_files(base):
        data = path.read_bytes()
        try:
            data.decode("utf-8")
        except UnicodeDecodeError:
            found.append(f"{path.relative_to(base).as_posix()}: not valid UTF-8")
            continue
        if b"\0" in data:
            found.append(f"{path.relative_to(base).as_posix()}: a NUL byte")
    return found


def retired_wording_hits(text: str) -> list[str]:
    """The phrases of `RETIRED_REPORT_WORDING` that occur in `text`, each once and in the tuple's order. Case is ignored
    and every run of whitespace is read as one space, so a phrase broken across a line is found."""
    folded = " ".join(text.lower().split())
    return [phrase for phrase in RETIRED_REPORT_WORDING if phrase in folded]


def retired_wording_found(root: Path | None = None) -> list[str]:
    """`<path>: '<phrase>', ...` for every text file under `root` (the pack by default) that holds a phrase of
    `RETIRED_REPORT_WORDING`, in path order, the paths of `REPORT_WORDING_EXEMPT` (read from `root`) left out."""
    base = PACK if root is None else root
    found = []
    for path in text_files(root):
        rel = path.relative_to(base).as_posix()
        if rel in REPORT_WORDING_EXEMPT:
            continue
        hits = retired_wording_hits(path.read_text(encoding="utf-8"))
        if hits:
            found.append(f"{rel}: " + ", ".join(f"'{phrase}'" for phrase in hits))
    return found


def markdown_files() -> list[Path]:
    return [path for path in text_files() if path.suffix == ".md"]


def markdown_links(text: str) -> list[tuple[int, str]]:
    """The (line number, target) of every `[label](target)` link outside fenced code and code spans.

    Every target is returned, external ones and bare anchors included; the caller decides which to follow.
    """
    links = []
    fenced = False
    for number, line in enumerate(text.splitlines(), 1):
        if line.startswith(FENCES):
            fenced = not fenced
        elif not fenced:
            links += [(number, target) for target in LINK.findall(CODE_SPAN.sub("", line))]
    return links


def spelled_as_written(where: Path, root: Path) -> bool:
    """Whether every part of `where`, a path under `root`, is on disk spelled as it is written.

    A link that resolves only on a case-insensitive file system fails here, as it would on any other.
    """
    here = root
    for part in where.relative_to(root).parts:
        if part not in os.listdir(here):
            return False
        here = here / part
    return True


def unresolved_links(path: Path) -> list[str]:
    """`file:line: target` for each link in a Markdown file that is not a path inside the pack.

    A link with a scheme and a bare anchor are not paths. For any other, the anchor is stripped and the rest is
    resolved from the file's own directory: it must exist, spelled as written, and lie under the pack.
    """
    root = PACK.resolve()
    broken = []
    for number, target in markdown_links(path.read_text(encoding="utf-8")):
        if SCHEME.match(target) or target.startswith("#"):
            continue
        where = (path.parent / target.split("#", 1)[0]).resolve()
        if root not in (where, *where.parents) or not where.exists() or not spelled_as_written(where, root):
            broken.append(f"{relative(path)}:{number}: {target}")
    return broken


def unfenced(lines: list[str]) -> list[tuple[int, str]]:
    """(index, line) of every line outside fenced code, the fence lines themselves left out."""
    kept, fenced = [], False
    for index, line in enumerate(lines):
        if line.startswith(FENCES):
            fenced = not fenced
        elif not fenced:
            kept.append((index, line))
    return kept


def fill_comment_faults(line: str) -> list[str]:
    """What is wrong with each fill comment that opens on `line` against FILL_GRAMMAR, one message each, naming the
    condition that failed: it does not open with '<!-- fill: ' (the spelling, case and spaces exact); it does not close
    with ' -->' on the same line, or holds a '>' before it; it has no ';' between what is filled and the rule."""
    faults = []
    for opening in FILL_OPEN.finditer(line):
        comment = FILL.match(line, opening.start())
        if comment is None:
            if not line.startswith("<!-- fill: ", opening.start()):
                faults.append(f"does not open with '<!-- fill: ' (exact spelling and spaces), as {FILL_GRAMMAR}")
            else:
                faults.append(f"is not closed by ' -->' on its own line, or holds a '>' before it, as {FILL_GRAMMAR}")
        elif ";" not in comment.group(0):
            faults.append(f"has no ';' between what is filled and the rule it follows, as {FILL_GRAMMAR}")
    return faults


def fill_comment_problems(text: str) -> list[str]:
    """`line N: <fault>: <the line>` for each fill comment of a Markdown text outside fenced code that is not as
    FILL_GRAMMAR says; a documented example inside a fence is no fill comment."""
    lines = text.splitlines()
    return [
        f"line {index + 1}: {fault}: {line.strip()[:90]}"
        for index, line in unfenced(lines)
        for fault in fill_comment_faults(line)
    ]


def open_fence_line(text: str) -> int | None:
    """The number of the line that opens a fence the text never closes, or None: read as markdown_links reads, a line
    that starts with three backticks or three tildes opens a fence or closes the open one, so an odd number of fence
    lines leaves the last one open and every line after it reads as fenced code."""
    opened = None
    for number, line in enumerate(text.splitlines(), 1):
        if line.startswith(FENCES):
            opened = None if opened is not None else number
    return opened


def section_headings(text: str) -> list[str]:
    """The `## ` and `### ` heading lines of a Markdown text, outside fenced code, in order."""
    return [line.rstrip() for _, line in unfenced(text.splitlines()) if line.startswith(("## ", "### "))]


def github_slug(heading: str) -> str:
    """The anchor GitHub gives a heading: its text lower-cased, punctuation dropped, each space a hyphen."""
    text = heading.lstrip("#").strip().lower()
    return "".join(char for char in text if char.isalnum() or char in " _-").replace(" ", "-")


def heading_slugs(text: str) -> set[str]:
    """The anchor of every heading of a Markdown text, at any level, outside fenced code."""
    return {github_slug(line) for _, line in unfenced(text.splitlines()) if re.match(r"#{1,6} ", line)}


def section_span(lines: list[str], heading: str, *, prefix: bool = False) -> tuple[int, int] | None:
    """(start, end) of the first section that `heading` names among `lines`: the index of its heading line, and the
    index after its last line, which is the line before the next heading of the same or a higher level, or the end.

    The one reader of a section, which `section_body` and `without_section` project. The heading line is the first line
    outside fenced code that reads `heading` exactly (trailing blanks aside), or with `prefix` that starts with it, for
    a heading whose text goes on past what is cited (the digest's "## Way of working — the digest (…)"); a heading
    inside fenced code opens or ends nothing. None when no line opens a section.
    """
    outside = unfenced(lines)
    level = len(heading) - len(heading.lstrip("#"))
    starts = [
        index for index, line in outside if (line.startswith(heading) if prefix else line.rstrip() == heading)
    ]
    if not starts:
        return None
    ends = [index for index, line in outside if index > starts[0] and re.match(rf"#{{1,{level}}} ", line)]
    return starts[0], ends[0] if ends else len(lines)


def without_section(text: str, heading: str) -> str:
    """The text with one section cut out (`section_span`): from its heading line to the next heading of the same or a
    higher level, or to the end. Raises ValueError when no line reads `heading`."""
    lines = text.splitlines(keepends=True)
    span = section_span(lines, heading)
    if span is None:
        raise ValueError(f"no section '{heading}'")
    return "".join(lines[: span[0]] + lines[span[1] :])


def without_satellites(root: Path, deleted: tuple[str, ...]) -> None:
    """Remove from the copy of the starter at `root` what goes with each deleted extension besides its section
    (`EXTENSION_SATELLITES`): the file whole, or the one section of it that serves the extension (`without_section`)."""
    for heading in deleted:
        for name, section in EXTENSION_SATELLITES.get(heading, ()):
            path = root / name
            if section is None:
                path.unlink()
            else:
                path.write_text(without_section(path.read_text(encoding="utf-8"), section), encoding="utf-8")


def dangling_references(root: Path, deleted: tuple[str, ...]) -> list[str]:
    """What a copy of the starter at `root` still points at once the `deleted` sections are gone from its process.md.

    A `(#…)` anchor in process.md, or a `process.md#…` link in any file of the copy, that names no remaining
    heading; and any file that still carries a deleted section's heading text, its anchor or its own vocabulary
    (`EXTENSION_TRACES`).
    """
    text = (root / "docs" / "process.md").read_text(encoding="utf-8")
    slugs = heading_slugs(text)
    problems = [
        f"docs/process.md:{line_of(text, match.start())}: (#{match.group(1)}) names no heading"
        for match in ANCHOR_LINK.finditer(text)
        if match.group(1) not in slugs
    ]
    for path in text_files(root):
        name = path.relative_to(root).as_posix()
        body = path.read_text(encoding="utf-8")
        for match in PROCESS_ANCHOR.finditer(body):
            if match.group(1) not in slugs:
                problems.append(f"{name}:{line_of(body, match.start())}: process.md#{match.group(1)} names no heading")
        lowered = body.lower()
        for heading in deleted:
            for trace in (heading[3:].lower(), github_slug(heading)):
                if trace in lowered:
                    problems.append(f"{name}: still carries '{trace}' of a deleted section")
            vocabulary = EXTENSION_TRACES.get(heading)
            if vocabulary is not None:
                for match in vocabulary.finditer(body):
                    where = line_of(body, match.start())
                    problems.append(f"{name}:{where}: still carries '{match.group(0)}' of a deleted section")
    return problems


def core_section_headings() -> dict[str, str]:
    """What a citation of process.md may call a core section, and the heading line it names: the heading's text, or a
    session type's numeral."""
    found = {}
    for heading in PROCESS_HEADINGS:
        if heading in EXTENSIONS:
            continue
        title = heading.lstrip("#").strip()
        found[title] = heading
        numeral = re.match(r"([IV]+)\. ", title)
        if numeral:
            found[numeral.group(1)] = heading
    return found


def core_section_names() -> set[str]:
    """What a citation of process.md may call a core section: its heading's text, or a session type's numeral."""
    return set(core_section_headings())


def label_key(label: str) -> str:
    """A subsection's name as a citation may spell it: lower-cased, a closing period or colon and a leading 'the'
    dropped ("The binding table" and "the binding table" are one)."""
    key = " ".join(label.lower().split()).rstrip(".:")
    return key[4:] if key.startswith("the ") else key


def section_subsections(process_text: str, name: str) -> tuple[set[str], set[int]]:
    """(the labels, the stage numbers) that a citation of the core section `name` may name below it: the text of a
    `###` or deeper heading under the section, and a bolded run-in label that opens a paragraph, a bullet or a numbered
    step (`**Checkouts.**`, `- **Waiting on a job.**`, `4. **Adversarial design review.**`), each as `label_key` spells
    it; and the number of each numbered step. Both empty for a name that is no core section."""
    heading = core_section_headings().get(name)
    if heading is None:
        return set(), set()
    labels, stages = set(), set()
    for _, line in unfenced([line for _, line in section_body(process_text, heading)]):
        found = re.match(r"#{3,6} (.+)", line)
        run_in = re.match(r"(?:- |(\d+)\. )?\*\*([^*]+)\*\*", line)
        if found:
            labels.add(label_key(found.group(1)))
        elif run_in:
            labels.add(label_key(run_in.group(2)))
            if run_in.group(1):
                stages.add(int(run_in.group(1)))
    return labels, stages


def subsection_problems(text: str, process_text: str) -> list[str]:
    """One line for each `§` citation of a core section in `text` whose words after the comma name no subsection of
    that section: not a label of `section_subsections`, and not a stage locator ("stage 3", "stages 3 and 5") naming
    steps the section numbers. A citation of no core section is not read here (the citation tests report it), and a
    citation with nothing after its section reads as the section alone."""
    problems = []
    for name, rest in cited_sections(text):
        if not rest:
            continue
        labels, stages = section_subsections(process_text, name)
        if not labels and not stages:
            continue
        stage = re.fullmatch(r"stages? (\d+(?: and \d+)*)", rest.lower())
        if stage:
            missing = [number for number in map(int, stage.group(1).split(" and ")) if number not in stages]
            if missing:
                problems.append(f"§{name}, {rest}: the section has no step {missing}")
        elif label_key(rest) not in labels:
            problems.append(f"§{name}, {rest}: no subsection of that name under the section")
    return problems


def section_body(text: str, heading: str, *, prefix: bool = False) -> list[tuple[int, str]]:
    """(line number, line) of every line under the line that reads `heading` (or with `prefix` starts with it), up to
    the next heading of the same or a higher level outside fenced code (`section_span`), the fence lines among them.
    Empty when no line opens the section."""
    lines = text.splitlines()
    span = section_span(lines, heading, prefix=prefix)
    return [] if span is None else [(number + 1, lines[number]) for number in range(span[0] + 1, span[1])]


def fenced_blocks(lines: list[str]) -> list[str]:
    """The text of every fenced block among `lines`, in order, the fence lines left out. A fence the lines leave open
    closes no block, so its text is not returned."""
    blocks: list[str] = []
    current: list[str] | None = None
    for line in lines:
        if line.startswith(FENCES):
            if current is None:
                current = []
            else:
                blocks.append("\n".join(current))
                current = None
        elif current is not None:
            current.append(line)
    return blocks


def table_rows(lines: list[str]) -> list[list[str]]:
    """The cells of every table row among `lines`, each row a list of stripped cells: a line starting with `|`, split at
    the pipes, the outer two left out. A cell that holds a pipe splits in two."""
    return [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines if line.startswith("|")]


def cited_sections(text: str) -> list[tuple[str, str]]:
    """(section, what follows the comma, or "") of each `§` of a Markdown text, outside fenced code, read as the digest
    check reads it (SECTION_CITATION, with whitespace folded). A table row is read cell by cell, so that a citation ends
    where its cell does and not at the next comma, rows further down. The one reader of the citations."""
    lines = [line for _, line in unfenced(text.splitlines())]
    pieces = ["\n".join(line for line in lines if not line.startswith("|"))]
    pieces += [cell for row in table_rows(lines) for cell in row]
    return [
        (" ".join(match.group(1).split()), " ".join((match.group(2) or "").split()))
        for piece in pieces
        for match in SECTION_CITATION.finditer(piece)
    ]


def section_citations(text: str) -> list[str]:
    """The name that each `§` of a Markdown text introduces, outside fenced code (`cited_sections`)."""
    return [name for name, _ in cited_sections(text)]


def binding_rows(text: str) -> dict[str, list[str]]:
    """The binding table of a process.md text: each row's cells keyed by its role cell, the header and the separator
    left out. Raises ValueError when the section holds no table with the expected header and four cells to a row."""
    rows = table_rows([line for _, line in section_body(text, BINDING_TABLE)])
    if not rows or rows[0] != BINDING_HEADER or any(len(row) != len(BINDING_HEADER) for row in rows):
        raise ValueError(f"'{BINDING_TABLE}' holds no table headed {', '.join(BINDING_HEADER)}")
    return {row[0]: row for row in rows[2:]}


def seat_frontmatter(text: str) -> dict[str, str]:
    """The frontmatter of a seat file, read as the subset of YAML the seat files use: `key: value` lines and folded
    blocks (`key: >` and the indented lines under it). Raises ValueError at the first line outside that subset, and
    where YAML would read a plain value differently from how it is written, so that a broken frontmatter fails here and
    not when the harness loads the agent."""
    lines = text.splitlines()
    if lines[:1] != ["---"] or "---" not in lines[1:]:
        raise ValueError("the file does not open with a frontmatter between two '---' lines")
    fields: dict[str, list[str]] = {}
    folded: list[str] | None = None
    for number, line in enumerate(lines[1 : lines.index("---", 1)], 2):
        if not line.strip():
            if folded is not None:
                folded.append("")
        elif folded is not None and line.startswith(" "):
            folded.append(line.strip())
        else:
            key = re.fullmatch(r"([A-Za-z][A-Za-z0-9_]*): ?(.*)", line)
            if key is None or key.group(1) in fields:
                raise ValueError(f"line {number} is not a new 'key: value' line: {line[:60]!r}")
            name, value = key.groups()
            if value == ">":
                folded = fields[name] = []
            elif not value or ": " in value or " #" in value or value.endswith(":") or value[0] in "[]{}&*!|>'\"%@`":
                raise ValueError(f"line {number}: YAML would not read the plain value of '{name}' as written")
            else:
                folded, fields[name] = None, [value]
    return {name: " ".join(part for part in parts if part) for name, parts in fields.items()}


def seat_file_problems(rows: dict[str, list[str]], agents: Path) -> list[str]:
    """What is wrong with the seat files in `agents` against the binding table's `rows`, one line each: a seat with no
    row, a row not set at its seat file, a missing seat file or one whose frontmatter does not parse, a name, model,
    effort or tool list the row does not bind, no description, and any file in the directory that is not a seat file."""
    problems = []
    for role, seat in SEAT_ROLES.items():
        row = rows.get(role)
        bound = DEFAULT_CELL.match(row[1]) if row else None
        if bound is None:
            problems.append(f"the binding table has no '{role}' row whose default reads `id`, effort")
            continue
        if row[3] != f"`.claude/agents/{seat}.md`":
            problems.append(f"the '{role}' row is set at {row[3]}, not at `.claude/agents/{seat}.md`")
        if not (agents / f"{seat}.md").is_file():
            problems.append(f"{seat}.md: no such seat file")
            continue
        try:
            front = seat_frontmatter((agents / f"{seat}.md").read_text(encoding="utf-8"))
        except ValueError as error:
            problems.append(f"{seat}.md: {error}")
            continue
        wanted = {"name": seat, "model": bound[1], "effort": bound[2], "disallowedTools": SEAT_TOOLS_REMOVED}
        for key, value in wanted.items():
            if front.get(key) != value:
                problems.append(f"{seat}.md: {key} is {front.get(key)!r}, the table binds {value!r}")
        if not front.get("description"):
            problems.append(f"{seat}.md: no description")
    for path in sorted(agents.glob("*")):
        if path.name not in {f"{seat}.md" for seat in SEAT_ROLES.values()}:
            problems.append(f"{path.name}: in the agents directory but not a seat file")
    return problems


def model_id_sites(pack: Path) -> dict[str, set[int]]:
    """For each file of `pack` that may name a model, by its id or its alias, the line numbers where it may: the rows of
    the binding table in the starter's process.md, the frontmatter of each seat file and the rows of the table of what
    degrades in SETUP.md (a pack without that file has no such site). Prose beside a table, and a seat file's body, are
    not sites."""
    sites: dict[str, set[int]] = {}
    for name, heading in (("starter/docs/process.md", BINDING_TABLE), ("SETUP.md", DEGRADE_TABLE)):
        if (pack / name).is_file():
            body = section_body((pack / name).read_text(encoding="utf-8"), heading)
            sites[name] = {number for number, line in body if line.startswith("|")}
    for seat in sorted((pack / "starter" / ".claude" / "agents").glob("*.md")):
        lines = seat.read_text(encoding="utf-8").splitlines()
        if lines[:1] == ["---"] and "---" in lines[1:]:
            sites[seat.relative_to(pack).as_posix()] = set(range(2, lines.index("---", 1) + 1))
    return sites


def model_id_report(pack: Path) -> tuple[list[str], set[str]]:
    """(stray, read) over the text files of `pack`: `file:line: id` for each model, by its id or its alias, outside the
    sites that may name one, and the files where one was read at such a site."""
    sites = model_id_sites(pack)
    stray, read = [], set()
    for path in text_files(pack):
        name = path.relative_to(pack).as_posix()
        text = path.read_text(encoding="utf-8")
        for match in MODEL_ID.finditer(text):
            number = line_of(text, match.start())
            if number in sites.get(name, ()):
                read.add(name)
            else:
                stray.append(f"{name}:{number}: {match.group(0)}")
    return stray, read


def run_gate(
    tmp_path: Path, focus: str, *, companion: bool = False, relative: bool = False, args: tuple[str, ...] = ()
) -> tuple[subprocess.CompletedProcess[str], Path]:
    """Run the gate launcher as `bash <script> <focus file> <args>` on a focus file that holds `focus`.

    CODEX_PLUGIN names `tmp_path/plugin`, an empty directory, or with `companion` one that holds a stub companion
    script, which is never run; no real plugin is used and nothing here touches the network. A fake `node` first on the
    PATH records its working directory and its arguments in a record file, which exists only if something ran `node`.
    The launcher and its package check run as copies in a scratch repository, `tmp_path/repo`, with a commit to take
    as the base and a `codex` that answers nothing, so that no tree, branch or allowance of the host's counts.
    The focus file is named by its absolute path from `tmp_path`, or with `relative` by a relative path from a caller's
    directory, which is where the run starts. Returns the finished process and the record; `launch` reads the record.
    """
    plugin = tmp_path / "plugin"
    plugin.mkdir(exist_ok=True)
    if companion:
        (plugin / "scripts").mkdir(exist_ok=True)
        (plugin / "scripts" / "codex-companion.mjs").write_text("throw new Error('never run');\n", encoding="utf-8")
    node = tmp_path / "bin" / "node"
    node.parent.mkdir(exist_ok=True)
    node.write_text('#!/bin/bash\npwd > "$GATE_RECORD"\nprintf \'%s\\0\' "$@" >> "$GATE_RECORD"\n', encoding="utf-8")
    node.chmod(0o755)
    codex = tmp_path / "bin" / "codex"
    codex.write_text("#!/bin/bash\nexit 1\n", encoding="utf-8")
    codex.chmod(0o755)
    repo = tmp_path / "repo"
    if not repo.exists():
        (repo / "tools").mkdir(parents=True)
        for tool in (GATE, GATE.with_name("gate_package.py")):
            shutil.copy2(tool, repo / "tools" / tool.name)
        who = ["-c", "user.name=t", "-c", "user.email=t", "-c", "commit.gpgsign=false"]
        clean = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
        for command in (["init", "-q", "-b", "main"], ["add", "."], ["commit", "-q", "-m", "base"]):
            subprocess.run(["git", *who, "-C", str(repo), *command], check=True, capture_output=True, env=clean)
    caller = tmp_path / "caller" if relative else tmp_path
    caller.mkdir(exist_ok=True)
    (caller / "focus.txt").write_text(focus, encoding="utf-8")
    record = tmp_path / "record"
    env = {
        **{name: value for name, value in os.environ.items() if not name.startswith("GIT_")},
        "CODEX_PLUGIN": str(plugin),
        "GATE_RECORD": str(record),
        "PATH": f"{node.parent}{os.pathsep}{os.environ['PATH']}",
    }
    named = "focus.txt" if relative else str(caller / "focus.txt")
    done = subprocess.run(
        ["bash", str(repo / "tools" / GATE.name), named, *(args or ("--base", "main"))], cwd=caller, env=env, capture_output=True, text=True, check=False
    )
    return done, record


def launch(record: Path) -> tuple[Path, list[str]] | None:
    """Where the fake `node` ran and with which arguments, or None if it never ran."""
    if not record.exists():
        return None
    cwd, _, argv = record.read_text(encoding="utf-8").partition("\n")
    return Path(cwd), argv.split("\0")[:-1]


def atx_headings(lines: list[str]) -> list[tuple[int, int]]:
    """(index, level) of every heading line outside fenced code, `#` to `######` and a space, in order; the index is the
    line's place among `lines`. A `# ` comment line inside a fenced block is no heading."""
    found = []
    for index, line in unfenced(lines):
        match = ATX.match(line)
        if match:
            found.append((index, len(match.group(1))))
    return found


def heading_bodies(lines: list[str]) -> list[tuple[str, list[str]]]:
    """(heading line, its non-blank lines up to the next heading of any level or the end) for every heading of level two
    or deeper, in order."""
    headings = atx_headings(lines)
    bodies = []
    for index, level in headings:
        if level >= 2:
            end = min((later for later, _ in headings if later > index), default=len(lines))
            bodies.append((lines[index].rstrip(), [line for line in lines[index + 1 : end] if line.strip()]))
    return bodies


def skeleton_shape_problems(text: str) -> list[str]:
    """What is wrong with the shape of a skeleton's text, one line each. A skeleton is one `# ` title on its first line,
    at least one `## ` heading, and under every heading of level two or deeper exactly one non-blank line before the
    next heading or the end; the block between the title and the first such heading holds one-line paragraphs only, the
    header's own fields."""
    lines = text.splitlines()
    headings = atx_headings(lines)
    problems = []
    if [index for index, level in headings if level == 1] != [0]:
        problems.append("it must carry one '# ' title, on its first line")
    if not [index for index, level in headings if level == 2]:
        problems.append("it has no '## ' heading")
    deeper = [index for index, level in headings if level >= 2]
    block = lines[1 : deeper[0] if deeper else len(lines)]
    if any(before.strip() and after.strip() for before, after in zip(block, block[1:])):
        problems.append("the block under the title holds a paragraph of more than one line")
    problems += [
        f"'{heading}' is followed by {len(body)} non-blank lines, not one"
        for heading, body in heading_bodies(lines)
        if len(body) != 1
    ]
    return problems


def skeleton_content_problems(text: str, *, kickoff: bool = False) -> list[str]:
    """What is wrong with what a skeleton says, one line each: a Markdown link (a copy kept at another depth would
    dangle, so a skeleton cites in words); an HTML comment (a fill comment is what an adopter replaces, where a skeleton
    stays a template); a `§` citation of what is no core section of process.md, and no citation at all; and for a
    kickoff a first section that is not the launch line, or a section whose line cites no section."""
    problems = []
    if markdown_links(text):
        problems.append("it links, and a copy kept at another depth would dangle: a skeleton cites in words")
    if "<!--" in text:
        problems.append("it holds an HTML comment: a skeleton's guidance is a line of text, never a fill comment")
    names = core_section_names()
    cited = section_citations(text)
    problems += [f"it cites '{name}', which is no core section of process.md" for name in cited if name not in names]
    if not cited:
        problems.append("it cites no section of process.md with '§'")
    if kickoff:
        bodies = heading_bodies(text.splitlines())
        launch = bodies[0][1][:1] if bodies and bodies[0][0] == LAUNCH else []
        if not launch or any(token not in launch[0] for token in LAUNCH_TOKENS):
            problems.append(f"it does not open with '{LAUNCH}' and a line holding {', '.join(LAUNCH_TOKENS)}")
        problems += [
            f"'{heading}' cites no section of process.md" for heading, body in bodies if "§" not in " ".join(body)
        ]
    return problems


# ADOPTING.md's placeholder table lists, in each row's "Stands in" sentence, the files where the placeholder stands: a
# file as a code span (`README.md`, `tools/lit.py`) or, for a few, by what it is (the roadmap, the runbooks). The words
# below are the ones the table uses for such a file, each with the starter files it names, so that a row can be compared
# with the files that hold its token; every word must occur in its row. A file named by its words is the one place a
# prose phrase is pinned, since the table gives no path for it.
PLACEHOLDER_PROSE_SITES = {
    "PROJECT": {"the roadmap": ("docs/roadmap.md",), "the survey document": ("docs/reports/literature-review.md",)},
    "OWNER": {"the process log": ("docs/process-log.md",)},
    "REPO_URL": {"the literature runbook": ("docs/runbooks/literature-search.md",)},
    "INTERPRETER": {
        "the runbooks": (
            "docs/runbooks/codex-gate.md",
            "docs/runbooks/literature-search.md",
            "docs/runbooks/worktree-sessions.md",
        ),
        "the paper queue": ("docs/papers/REQUESTS.md",),
        "the setup handoff": ("docs/handoffs/HANDOFF-research-setup.md",),
    },
}
FILE_SPAN = re.compile(r"[\w./-]+\.(?:md|py|sh)|\.gitignore")


def placeholder_site_problems(
    adopting_text: str, root: Path, prose: dict[str, dict[str, tuple[str, ...]]] = PLACEHOLDER_PROSE_SITES
) -> list[str]:
    """One line for each row of the placeholder table of `adopting_text` whose "Stands in" files are not exactly the
    files under `root` that hold its token: the row's code spans that look like a file (a suffix .md, .py or .sh, or
    .gitignore), and the files of the `prose` words it uses, against every text file of `root` that holds the token
    (two braces around the placeholder's name). A row is read from "Stands in" up to "Filled in"; a prose word that its
    row lacks is a problem, and so is a placeholder with no row."""
    rows = {
        match.group(1): row[1]
        for row in table_rows([line for _, line in section_body(adopting_text, "### The placeholders")])
        if (match := re.fullmatch(r"`\{\{([A-Z_]+)\}\}`", row[0]))
    }
    problems = [f"no row for {{{{{name}}}}}" for name in sorted(PLACEHOLDERS - set(rows))]
    for name, meaning in sorted(rows.items()):
        token = "{{" + name + "}}"
        if "Stands in" not in meaning:
            problems.append(f"{token}: the row has no 'Stands in' sentence")
            continue
        stands = meaning[meaning.index("Stands in") :].split("Filled in")[0]
        named = {span for span in re.findall(r"`([^`]+)`", stands) if FILE_SPAN.fullmatch(span)}
        for words, files in prose.get(name, {}).items():
            if words in stands:
                named |= set(files)
            else:
                problems.append(f"{token}: the row no longer says '{words}'")
        holding = {
            path.relative_to(root).as_posix() for path in text_files(root) if token in path.read_text(encoding="utf-8")
        }
        if named != holding:
            problems.append(
                f"{token}: the row omits {sorted(holding - named)} and names {sorted(named - holding)}, "
                f"which do not hold it"
            )
    return problems


def mechanics_pages() -> list[Path]:
    """Every page under mechanics/, the index excepted, in path order."""
    return sorted(path for path in MECHANICS_DIR.rglob("*.md") if path != MECHANICS_INDEX)


def page_name(page: Path) -> str:
    """The mechanic a page is: its path under mechanics/, without the suffix."""
    return page.relative_to(MECHANICS_DIR).with_suffix("").as_posix()


def index_name(cell: str) -> str | None:
    """The mechanic a first cell of the index names, in the form it takes, [`name`](name.md), or None for other text."""
    match = INDEX_CELL.fullmatch(cell)
    return match.group(1) if match else None


def unlinked_mention_sites(text: str) -> list[tuple[int, str]]:
    """(line number, name) for each mechanic that `text` names in a code span, outside fenced code, other than as the
    text of a link to its page, [`name`](name.md): a name left as code points at nothing."""
    found = []
    for index, line in unfenced(text.splitlines()):
        for span in NAME_SPAN.finditer(line):
            name = span.group(1)
            linked = line[: span.start()].endswith("[") and line[span.end() :].startswith(f"]({name}.md")
            if name in MECHANICS and not linked:
                found.append((index + 1, name))
    return found


def unlinked_mentions(text: str) -> list[str]:
    """`<line>: <name>` for each site of `unlinked_mention_sites`."""
    return [f"{number}: {name}" for number, name in unlinked_mention_sites(text)]


def mechanics_link_problems(index_text: str, pages: dict[str, str]) -> list[str]:
    """What is wrong with how the index and the `pages` (label to text) name the mechanics, one line each and each
    problem once: a mechanic with no row that opens with [`name`](name.md); and a mechanic named in a code span without
    its link, in the index or a page. A row whose first cell names the mechanic as code, or as a link to another page,
    is reported as that code span at its line and not also as a row that is missing."""
    index_lines = index_text.splitlines()
    left_in_a_row = {
        name
        for number, name in unlinked_mention_sites(index_text)
        if index_lines[number - 1].startswith("|") and f"`{name}`" in table_rows([index_lines[number - 1]])[0][0]
    }
    firsts = [row[0] for row in table_rows(index_lines)[2:]]
    problems = []
    for name in MECHANICS:
        want = f"[`{name}`]({name}.md)"
        if want not in firsts and name not in left_in_a_row:
            problems.append(f"the index has no row that opens with {want}")
    for label, text in {relative(MECHANICS_INDEX): index_text, **pages}.items():
        problems += [f"{label}:{found}: a mechanic named as code and not linked" for found in unlinked_mentions(text)]
    return problems


# What a mechanics page's "Entering later" step finds with `git grep`: the starter's sites of the mechanic. The step
# names each command as a code span, its flags -n, -i and -E and one pattern, which the test runs over the starter's
# text files and counts the lines that match, as `git grep -n` prints them. `git grep` itself is not run: it reads the
# repository's index, and the pack's tests also run in a release clone and on files not yet added. A pattern with -E
# is a POSIX extended expression, which `re` reads alike for the operators the pages use (alternation, groups, a dot
# and an escaped dot); one without -E is a basic expression, which must hold none of its operators and is then plain
# text.
GIT_GREP = re.compile(r"`(git grep [^`]+)`")
GREP_FLAGS = {"-n", "-i", "-E"}
BASIC_EXPRESSION_OPERATORS = set("\\.[]*^$")


def entering_later_step(page_text: str) -> str | None:
    """The text of the page's "Entering later" step, the lines of the step joined and their whitespace folded, or None
    when the Grafting has none."""
    step = None
    for _, line in section_body(page_text, "## Grafting"):
        if ENTERING_LATER.match(line):
            step = [line]
        elif step is not None and STEP.match(line):
            break
        elif step is not None:
            step.append(line)
    return None if step is None else " ".join(" ".join(step).split())


def git_greps(step: str) -> list[tuple[set[str], str]]:
    """(flags, pattern) of each `git grep` command that a step gives as a code span. Raises ValueError for a command
    that is not `git grep` with only the flags of GREP_FLAGS and one pattern: a path or another flag would change what
    it finds, and is not reproduced here."""
    found = []
    for match in GIT_GREP.finditer(step):
        tokens = shlex.split(match.group(1))
        words, flags = tokens[2:], set()
        while words and words[0].startswith("-"):
            flags.add(words.pop(0))
        if not flags <= GREP_FLAGS or len(words) != 1:
            raise ValueError(f"'{match.group(1)}' is not git grep with {sorted(GREP_FLAGS)} and one pattern")
        found.append((flags, words[0]))
    return found


def grep_matches(flags: set[str], pattern: str, root: Path) -> list[str]:
    """`<file>:<line>` of each line of the text files under `root` that matches as `git grep <flags> <pattern>` matches
    it: an extended expression with -E, else plain text (ValueError for a basic expression with operators), and case
    folded with -i."""
    if "-E" not in flags and BASIC_EXPRESSION_OPERATORS & set(pattern):
        raise ValueError(f"'{pattern}' is a basic expression with operators, which the reading here does not follow")
    expression = re.compile(pattern if "-E" in flags else re.escape(pattern), re.IGNORECASE if "-i" in flags else 0)
    return [
        f"{path.relative_to(root).as_posix()}:{number}"
        for path in text_files(root)
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if expression.search(line)
    ]


def entering_later_problems(page_text: str, root: Path) -> list[tuple[str, int]]:
    """(pattern, lines it matches) for each `git grep` of the page's "Entering later" step run over `root`; a page with
    no step, or a step with no such command, raises ValueError."""
    step = entering_later_step(page_text)
    if step is None:
        raise ValueError("the Grafting has no 'Entering later' step")
    commands = git_greps(step)
    if not commands:
        raise ValueError("the 'Entering later' step gives no `git grep` command")
    return [(pattern, len(grep_matches(flags, pattern, root))) for flags, pattern in commands]


def mechanics_page_problems(page: Path) -> list[str]:
    """What is wrong with one page of the mechanics against the page interface, one line each: a name that is no
    mechanic's; a title that is not the one `# ` line, first, the name in words; second-level headings other than
    PAGE_SECTIONS; a What that is not one paragraph; Files that are not bullets, each opening with a link whose text is
    the path from the pack root and whose target is the same path from the page, to a path that exists under starter/,
    and saying what that file holds; Variants whose first bullet is not the default, DEFAULT_VARIANT, so that a reader
    sees what the starter ships before the alternatives; a Grafting that is not a numbered list ending in the
    ENTERING_LATER step; a date, wrapped or not; a model's name; a link whose anchor names no heading; no citation of
    process.md, by a `§` or by a link with an anchor, or a `§` citation of what is no core section; and an index that
    does not link the page. The section checks run only once the headings are right, since they read each section by
    it."""
    name = page_name(page)
    text = page.read_text(encoding="utf-8")
    lines = text.splitlines()
    problems = []
    if name not in MECHANICS:
        problems.append(f"'{name}' is no mechanic of the index")
    titles = [line for _, line in unfenced(lines) if line.startswith("# ")]
    if len(titles) != 1 or lines[:1] != titles:
        problems.append("the page needs one '# ' title, and it on the first line")
    elif "-".join(titles[0][2:].lower().split()) not in (name, f"the-{name}"):
        problems.append(f"the title '{titles[0][2:]}' is not the name '{name}' in words")
    headings = [heading for heading in section_headings(text) if heading.startswith("## ")]
    if headings != PAGE_SECTIONS:
        problems.append(f"the '## ' headings are {headings}, not {PAGE_SECTIONS}")
    else:
        what = "\n".join(line.rstrip() for _, line in section_body(text, "## What")).strip()
        if not what or "\n\n" in what or what.startswith(("- ", "|", "#", "1. ", *FENCES)):
            problems.append("What is not one paragraph of prose")
        files = [line for _, line in section_body(text, "## Files")]
        bullets = doc_budgets().top_level_bullets(text, "## Files")
        if not bullets or any(line.strip() and not line.startswith(("- ", " ")) for line in files):
            problems.append("Files is not a bullet list")
        for bullet in bullets:
            opening = FILES_BULLET.match(bullet)
            if opening is None:
                problems.append(f"a Files bullet does not open with a link: '{bullet[:50]}'")
                continue
            label, target = opening.groups()
            where = (page.parent / target).resolve()
            under = STARTER.resolve() in where.parents and where.exists()
            if target != f"../{label}":
                problems.append(f"the Files link '{label}' does not target that path from the page: '{target}'")
            elif not under or not spelled_as_written(where, PACK.resolve()):
                problems.append(f"the Files link '{label}' is no path under starter/")
            if not bullet[opening.end() :].strip(" \t\n—–-:"):
                problems.append(f"the Files bullet for '{label}' does not say what that file holds")
        variants = doc_budgets().top_level_bullets(text, "## Variants")
        if not variants or not " ".join(variants[0].split()).startswith(DEFAULT_VARIANT):
            problems.append(f"the first Variants bullet does not open with '{DEFAULT_VARIANT.strip()}'")
        grafting = [line.rstrip() for _, line in section_body(text, "## Grafting")]
        steps = [line for line in grafting if STEP.match(line)]
        numbers = [int(STEP.match(line).group(1)) for line in steps]
        if len(steps) < 2 or numbers != list(range(1, len(steps) + 1)):
            problems.append(f"Grafting is not a numbered list of at least two steps: {numbers}")
        elif any(line.strip() and not STEP.match(line) and not line.startswith(" ") for line in grafting):
            problems.append("Grafting holds text outside its numbered steps")
        elif not ENTERING_LATER.match(steps[-1]):
            problems.append("Grafting's last step is not the 'Entering later' step")
    for pattern in (ISO_DATE, MONTH_YEAR):
        for match in pattern.finditer(text):
            problems.append(f"line {line_of(text, match.start())}: a date, '{' '.join(match.group(0).split())}'")
    for number, line in enumerate(lines, 1):
        problems += [f"line {number}: a model's name, '{match.group(0)}'" for match in MODEL_WORD.finditer(line)]
    for number, target in markdown_links(text):
        path, _, anchor = target.partition("#")
        if SCHEME.match(target) or not anchor:
            continue
        where = page if not path else (page.parent / path).resolve()
        if where.suffix == ".md" and where.is_file():
            if anchor not in heading_slugs(where.read_text(encoding="utf-8")):
                problems.append(f"line {number}: '{target}' names no heading")
    cited = section_citations(text)
    if not cited and not any("process.md#" in target for _, target in markdown_links(text)):
        problems.append("it cites no section of process.md, by a '§' or by a link with an anchor")
    names = core_section_names()
    problems += [f"it cites '{cite}', no core section of process.md" for cite in cited if cite not in names]
    if f"{name}.md" not in {target for _, target in markdown_links(MECHANICS_INDEX.read_text(encoding="utf-8"))}:
        problems.append("the index does not link the page")
    return problems


@functools.lru_cache(maxsize=None)
def doc_budgets():
    """The starter's document check, loaded from its path once. This file reads the budget check's rules from it (the
    H1 block, a status paragraph, a top-level bullet, a commit hash at a status site) and keeps no copy of them."""
    spec = importlib.util.spec_from_file_location("starter_doc_budgets", DOC_BUDGETS)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_placeholders_are_from_the_set():
    stray = []
    for path in text_files():
        text = path.read_text(encoding="utf-8")
        for match in TOKEN.finditer(text):
            if match.group(1) not in PLACEHOLDERS:
                stray.append(f"{relative(path)}:{line_of(text, match.start())}: {match.group(0)}")
    assert not stray, "tokens outside the placeholder set:\n" + "\n".join(stray)


def test_adopting_table_names_every_placeholder():
    rows = re.findall(r"^\|\s*`\{\{([A-Z_]+)\}\}`\s*\|", ADOPTING.read_text(encoding="utf-8"), re.MULTILINE)
    missing = sorted(PLACEHOLDERS - set(rows))
    extra = sorted(set(rows) - PLACEHOLDERS)
    repeated = sorted({name for name in rows if rows.count(name) > 1})
    assert not (missing or extra or repeated), (
        "the placeholder table needs exactly one row per member: "
        f"missing {missing}, outside the set {extra}, repeated {repeated}"
    )


def test_fill_comments_have_the_grammar():
    """Every fill comment outside fenced code is `FILL_GRAMMAR`; each failure says which condition failed. A documented
    example inside a code fence is read by no one as a fill comment, so it is not held to the grammar."""
    bad = [
        f"{relative(path)}:{problem}"
        for path in markdown_files()
        for problem in fill_comment_problems(path.read_text(encoding="utf-8"))
    ]
    assert not bad, f"fill comments that are not {FILL_GRAMMAR}:\n" + "\n".join(bad)


def test_no_markdown_file_leaves_a_fence_open():
    """An unclosed fence reads the rest of the file as code, so its links, headings and fill comments go unchecked (and
    CommonMark reads it so too). No Markdown file of the pack ends inside a fence."""
    left = [
        f"{relative(path)}:{number}: a fence opened and never closed"
        for path in markdown_files()
        if (number := open_fence_line(path.read_text(encoding="utf-8"))) is not None
    ]
    assert not left, "files whose last fence stays open:\n" + "\n".join(left)


def test_relative_links_resolve_inside_the_pack():
    broken = [line for path in markdown_files() for line in unresolved_links(path)]
    assert not broken, "links that do not resolve to a path inside the pack:\n" + "\n".join(broken)


def test_every_file_is_utf8_text():
    """Every file of the pack is UTF-8 text with no NUL byte, so the checks that read the pack as text read all of it:
    a file in another encoding, UTF-16 say, would pass them unread."""
    problems = not_utf8_text()
    assert not problems, "files that are not UTF-8 text:\n" + "\n".join(problems)


def test_no_address_or_key_shape():
    found = []
    for path in text_files():
        text = path.read_text(encoding="utf-8")
        for name, shape in SHAPES.items():
            for match in shape.finditer(text):
                found.append(f"{relative(path)}:{line_of(text, match.start())}: {name}")
    assert not found, "the shape of an address or a key (the text itself is never printed):\n" + "\n".join(found)


def test_no_file_keeps_the_retired_report_wording():
    """No file of the pack holds a phrase of `RETIRED_REPORT_WORDING`, but the changelog, which records the change in
    the old words, and this file, which names them. The failure names each file with the phrases it holds, so that a
    page left behind by a change of the rule is found by its path."""
    found = retired_wording_found()
    assert not found, "files that keep the wording a report to the owner no longer has:\n" + "\n".join(found)


def test_license_is_mit_in_the_pack():
    assert (PACK / "LICENSE").read_text(encoding="utf-8").startswith("MIT License")


def test_changelog_lists_releases_newest_first():
    lines = (PACK / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
    assert lines[0] == "# Changelog"
    headings = [line[3:] for line in lines if line.startswith("## ")]
    assert headings, "CHANGELOG.md has no '## ' heading"
    if headings[0] == "Unreleased":
        headings = headings[1:]
    versions = []
    for heading in headings:
        version = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)", heading)
        assert version, f"'## {heading}' is neither 'Unreleased' (first) nor a version, vMAJOR.MINOR.PATCH"
        versions.append(tuple(int(part) for part in version.groups()))
    assert versions == sorted(set(versions), reverse=True), "versions must be distinct and newest first"


def test_process_headings_are_the_contract():
    lines = PROCESS.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "# Process — the way of working"
    assert section_headings("\n".join(lines)) == PROCESS_HEADINGS
    for heading in EXTENSIONS:
        opening = next(line for line in lines[lines.index(heading) + 1 :] if line.strip())
        assert EXTENSION_OPENING in opening, f"'{heading}' must open with its adoption sentence"


@pytest.mark.parametrize(
    ("deleted", "plant", "expected"),
    [
        (EXTENSIONS[:1], None, None),
        (EXTENSIONS[1:], None, None),
        (EXTENSIONS, None, None),
        (
            EXTENSIONS[:1],
            ("docs/process.md", "[measurement](#extension--measurement-work)"),
            "(#extension--measurement-work) names no heading",
        ),
        (
            EXTENSIONS[:1],
            ("docs/planted.md", "[measurement](process.md#extension--measurement-work)"),
            "process.md#extension--measurement-work names no heading",
        ),
        (
            EXTENSIONS[:1],
            ("docs/process.md", "§Extension — measurement work"),
            "still carries 'extension — measurement work' of a deleted section",
        ),
        (
            EXTENSIONS[:1],
            ("docs/process.md", "the extension--measurement-work anchor"),
            "still carries 'extension--measurement-work' of a deleted section",
        ),
        (
            EXTENSIONS[:1],
            ("docs/process.md", "counsel trigger 8 fires"),
            "still carries 'trigger 8' of a deleted section",
        ),
        (
            EXTENSIONS[:1],
            ("docs/planted.md", "when one of the counsel triggers 1–9 fires"),
            "still carries 'triggers 1–9' of a deleted section",
        ),
        (
            EXTENSIONS[:1],
            ("docs/planted.md", "the checks of items 7–9 wait"),
            "still carries '7–9' of a deleted section",
        ),
        (EXTENSIONS[:1], ("docs/planted.md", "see pages 17–95 of the report"), None),
        (
            EXTENSIONS[:1],
            ("docs/planted.md", "the tolerance follows Gates from bounds"),
            "still carries 'Gates from bounds' of a deleted section",
        ),
        (
            EXTENSIONS[:1],
            ("docs/planted.md", "the gates-from-bounds rule"),
            "still carries 'gates-from-bounds' of a deleted section",
        ),
        (
            EXTENSIONS[:1],
            ("docs/planted.md", "nothing is pulled during the run window"),
            "still carries 'run window' of a deleted section",
        ),
        (
            EXTENSIONS[1:],
            ("docs/process.md", "a block is proven in the overlay"),
            "still carries 'overlay' of a deleted section",
        ),
        (
            EXTENSIONS[1:],
            ("docs/planted.md", "run tools/plan_blocks.py check on the report"),
            "still carries 'plan_blocks' of a deleted section",
        ),
    ],
    ids=[
        "measurement-deleted",
        "overlay-deleted",
        "both-deleted",
        "link-planted-in-the-core",
        "link-planted-elsewhere",
        "heading-text-planted-in-the-core",
        "slug-planted-in-the-core",
        "trigger-number-planted-in-the-core",
        "trigger-range-planted-elsewhere",
        "bare-range-planted-elsewhere",
        "another-range-is-no-trace",
        "gates-from-bounds-planted-elsewhere",
        "gates-from-bounds-hyphenated-planted-elsewhere",
        "run-window-planted-elsewhere",
        "overlay-planted-in-the-core",
        "tool-planted-elsewhere",
    ],
)
def test_extension_deletion_leaves_no_dangling_reference(tmp_path, deleted, plant, expected):
    """Each extension deleted from a scratch copy of the starter, then both: nothing left points at what went. The
    overlay extension goes with its satellites (`without_satellites`), as ADOPTING.md has an adopter delete them. Each
    planted case leaves one trace of a deleted extension — for the measurement extension a link in the core or in
    another file, its heading text, its anchor as bare text, a trigger number of its own or a range ending in one, the
    bare range 7–9 or the name of one of its rules (Gates from bounds, the run window); for the overlay extension the
    word overlay in the core or the tool's name in another file — and the check must name that trace; a range that only
    contains those digits (17–95) is no trace."""
    root = tmp_path / "starter"
    shutil.copytree(STARTER, root, ignore=shutil.ignore_patterns(*SKIPPED_DIRS))
    process = root / "docs" / "process.md"
    text = process.read_text(encoding="utf-8")
    if plant:
        where, planted = plant
        if where == "docs/process.md":
            first = PROCESS_HEADINGS[0] + "\n"
            text = text.replace(first, first + "\n" + planted + "\n", 1)
        else:
            (root / where).write_text(planted + "\n", encoding="utf-8")
    for heading in deleted:
        text = without_section(text, heading)
    process.write_text(text, encoding="utf-8")
    without_satellites(root, deleted)
    assert section_headings(text) == [heading for heading in PROCESS_HEADINGS if heading not in deleted]
    problems = dangling_references(root, deleted)
    if expected is None:
        assert not problems, "references left dangling by the deletion:\n" + "\n".join(problems)
    else:
        assert any(expected in problem for problem in problems), problems


def test_the_overlay_extension_goes_with_its_three_satellites(tmp_path):
    """With the overlay extension's section cut and its satellites left in place, the check names those three files
    and no other, so each satellite is a file that deleting the extension must take; and ADOPTING.md, which tells an
    adopter to delete them, names each of the three and the runbook's section by its title."""
    root = tmp_path / "starter"
    shutil.copytree(STARTER, root, ignore=shutil.ignore_patterns(*SKIPPED_DIRS))
    process = root / "docs" / "process.md"
    process.write_text(without_section(process.read_text(encoding="utf-8"), EXTENSIONS[1]), encoding="utf-8")
    named = {problem.split(":", 1)[0] for problem in dangling_references(root, EXTENSIONS[1:])}
    satellites = {name for name, _ in EXTENSION_SATELLITES[EXTENSIONS[1]]}
    assert named == satellites == {
        "tools/plan_blocks.py",
        "tests/tools/test_plan_blocks.py",
        "docs/runbooks/worktree-sessions.md",
    }
    adopting = ADOPTING.read_text(encoding="utf-8")
    for name in sorted(satellites) + ["Applying a plan's blocks"]:
        assert name in adopting, f"ADOPTING.md does not name '{name}'"


def test_process_within_budget():
    words = doc_budgets().count_words(PROCESS.read_text(encoding="utf-8"))
    assert words <= PROCESS_WORDS, f"process.md has {words} words; its budget is {PROCESS_WORDS}"


def test_doc_budgets_check_passes_on_the_starter():
    """The starter is within the budgets its own file records: the document check, run as an adopter runs it
    (process.md §Budgets), exits 0 over the starter, and on a failure the problems it printed are shown."""
    done = subprocess.run(
        ["python3", "-I", str(DOC_BUDGETS), "check", "--root", str(STARTER)], capture_output=True, text=True
    )
    assert done.returncode == 0, done.stdout + done.stderr


def test_init_then_check_passes_on_the_starter(tmp_path):
    """The document check's defaults agree with the starter's own contract: in a scratch copy of the starter,
    `doc_budgets.py init --force` writes the tool's defaults over the budgets file and `check` then exits 0 over the
    copy, as an adopter who runs `init` would find. No other test compares the file with the tool's defaults, so a total
    raised in the file and not in the tool is caught here."""
    root = tmp_path / "starter"
    shutil.copytree(STARTER, root, ignore=shutil.ignore_patterns(*SKIPPED_DIRS))
    tool = root / "tools" / "doc_budgets.py"
    for command in (["init", "--force"], ["check"]):
        done = subprocess.run(
            ["python3", "-I", str(tool), *command, "--root", str(root)], capture_output=True, text=True
        )
        assert done.returncode == 0, f"doc_budgets.py {command[0]} on the copy:\n{done.stdout}{done.stderr}"


# The R ids the id registry's pattern and the document check's grammar are held to agree on: the ones both read, and
# the ones both leave (a word in the item's place, a letter pair before the digits, three number parts).
R_IDS_READ = ["R-1-3", "R-SVC-301-1", "R-ABC-123-4", "R-2a-14", "R-3b-7", "R-ext-3"]
R_IDS_LEFT = ["R-quoin-pack-12", "R-AB12-301-4", "R-1-2-3"]


def registry_r_pattern() -> str:
    """The R row's pattern in the starter's id registry, without its `\\b`s and with its escaped pipes read."""
    rows = [
        line
        for line in (STARTER / "docs" / "id-registry.md").read_text(encoding="utf-8").splitlines()
        if line.startswith("| **R ")
    ]
    assert len(rows) == 1, rows
    cells = re.split(r"(?<!\\)\|", rows[0])
    pattern = re.fullmatch(r"\s*`(.+)`\s*", cells[2])
    assert pattern, cells[2]
    text = pattern.group(1).replace("\\|", "|")
    assert text.startswith("\\b") and text.endswith("\\b"), text
    return text[2:-2]


def test_the_registrys_r_pattern_reads_the_ids_the_document_check_reads():
    """The registry follows the tool, which is what checks: both read the same R ids and leave the same ones."""
    pattern, ident = registry_r_pattern(), doc_budgets().ID
    for found in R_IDS_READ:
        assert re.fullmatch(pattern, found), f"the registry's pattern does not read {found}"
        assert re.fullmatch(ident, found), f"the tool's grammar does not read {found}"
    for left in R_IDS_LEFT:
        assert not re.fullmatch(pattern, left), f"the registry's pattern reads {left}"
        assert not re.fullmatch(ident, left), f"the tool's grammar reads {left}"


def test_starter_boot_files_exist():
    problems = []
    for name in BOOT_FILES:
        path = STARTER / name
        if path.is_symlink() or not path.is_file():
            problems.append(f"{name}: not a regular file")
        elif name not in KEPT_EMPTY and not path.read_text(encoding="utf-8").strip():
            problems.append(f"{name}: empty")
    assert not problems, "the boot files and stubs the starter ships:\n" + "\n".join(problems)


def test_starter_gitignore_keeps_the_sessions_local_state_out_of_git():
    """The starter's `.gitignore`, which path A copies whole: the ledger, the owner's prompts and the session worktrees
    (process.md §II, stage 5 and Checkouts, and the taxonomy's Skeletons row; the worktree runbook, §1), the
    environments and caches, and last the line below which the project adds its own. Path B creates the host's file if
    it has none and appends only the entries a mechanic needs, the first three (ADOPTING.md, the fusion session's
    prompt)."""
    lines = [line.strip() for line in (STARTER / ".gitignore").read_text(encoding="utf-8").splitlines()]
    entries = {line for line in lines if line and not line.startswith("#")}
    needed = {".superpowers/", "/local/", ".claude/worktrees/", ".venv/", "__pycache__/", ".pytest_cache/", ".DS_Store"}
    assert needed <= entries, f"the .gitignore lacks {sorted(needed - entries)}"
    assert [line for line in lines if line][-1] == "# {{PROJECT}}: the project's own entries below"


def test_claude_digest_cites_process_and_adds_nothing():
    """CLAUDE.md's digest is bullets and nothing else, and each cites process.md, the contract, at a section of it.

    A bullet's `§Name` must name a core section of process.md, so a digest cannot cite an extension, which a project
    may delete, nor a section that does not exist.
    """
    claude = (STARTER / "CLAUDE.md").read_text(encoding="utf-8")
    lines = [line for _, line in section_body(claude, DIGEST, prefix=True)]
    bullets = doc_budgets().top_level_bullets(claude, DIGEST)
    names = core_section_names()
    problems = []
    for line in lines:
        if line.strip() and not line.startswith(("- ", "  ")):
            problems.append(f"not a bullet: {line.strip()[:70]}")
    for bullet in bullets:
        where = bullet.splitlines()[0][:70]
        cited = section_citations(bullet)
        if "process.md" not in bullet:
            problems.append(f"does not contain 'process.md': {where}")
        if not cited:
            problems.append(f"cites no section with '§': {where}")
        for name in cited:
            if name not in names:
                problems.append(f"cites '{name}', which is no core section of process.md: {where}")
    assert bullets, f"CLAUDE.md has no bullet under '{DIGEST}'"
    assert not problems, "the digest cites the contract and adds nothing:\n" + "\n".join(problems)


def test_status_sites_carry_no_sha():
    """No commit hash, and no token that becomes one, at a status site: CLAUDE.md's H1 block and the roadmap's status
    paragraphs and 'Now and next' (process.md §Budgets: the no-hash rule at status sites). The sites and what reads as a
    hash are the document check's own (`doc_budgets()`), so the starter's text is held to the rule an adopter's check
    applies."""
    claude = (STARTER / "CLAUDE.md").read_text(encoding="utf-8")
    roadmap = (STARTER / "docs" / "roadmap.md").read_text(encoding="utf-8")
    tool = doc_budgets()
    block = tool.h1_block(claude)
    queue = "\n".join(line for _, line in section_body(roadmap, "## Now and next", prefix=True))
    paragraphs = tool.status_paragraphs(roadmap)
    # The sites must hold text, else the check would pass over nothing.
    assert [line for line in block.splitlines() if line.startswith("**Status")], "CLAUDE.md's H1 block has no Status"
    assert [line for line in block.splitlines() if line.startswith("**Next:**")], "CLAUDE.md's H1 block has no Next"
    assert queue.strip(), "the roadmap's 'Now and next' is empty"
    assert paragraphs, "the roadmap has no status paragraph"
    sites = {"CLAUDE.md H1 block": block, "roadmap 'Now and next'": queue}
    sites.update({f"roadmap status paragraph {number}": text for number, text in enumerate(paragraphs, 1)})
    found = []
    for name, text in sites.items():
        found += [f"{name}: '{match.group(0)}' reads as a commit hash" for match in tool.SHA.finditer(text)]
        if VERSION_TOKEN in text:
            found.append(f"{name}: {VERSION_TOKEN} is filled with a commit at adoption")
    assert not found, "status sites name no commit:\n" + "\n".join(found)


def test_model_ids_live_only_in_the_binding_sites():
    """A model, by its id or its alias, stands only where one edit rebinds it: a row of the binding table, a seat file's
    frontmatter and a row of the environment guide's table of what degrades. A model named anywhere else, in the prose
    beside those tables too, is a site a rebinding at adoption would miss (process.md, Model policy, The binding table).
    Each of those sites holds a model, so a heading that was renamed cannot hide a table from the check."""
    stray, read = model_id_report(PACK)
    assert not stray, "model ids outside the binding sites:\n" + "\n".join(stray)
    sites = {
        "SETUP.md",
        "starter/docs/process.md",
        *(f"starter/.claude/agents/{seat}.md" for seat in SEAT_ROLES.values()),
    }
    assert sites <= read, f"no model id was read at {sorted(sites - read)}, so the check has not seen those sites"


def test_seat_frontmatter_matches_the_binding_table():
    """Each seat file pins the model and the effort its row of the binding table binds, is named for its agent type and
    removes the file-writing tools; the starter's agents directory holds those files and no other."""
    rows = binding_rows(PROCESS.read_text(encoding="utf-8"))
    problems = seat_file_problems(rows, STARTER / ".claude" / "agents")
    assert not problems, "the seat files against the binding table:\n" + "\n".join(problems)


def test_reviewer_charter_keeps_the_sections_process_cites():
    """process.md cites the reviewer charter's Cover, Report and Gate mode sections by name; a charter that renames one
    leaves the contract pointing at nothing, and the copies agreeing with each other would not notice."""
    text = (STARTER / ".claude" / "agents" / "reviewer.md").read_text(encoding="utf-8")
    missing = [heading for heading in REVIEWER_SECTIONS if heading not in section_headings(text)]
    assert not missing, f"the reviewer charter has no {missing}, which process.md cites by name"


def test_codex_gate_script_refuses_a_dash_led_focus(tmp_path):
    """The launcher refuses a focus text with a dash-led token (the companion would read it as a flag): exit 2 and the
    word 'dash' on stderr, before the plugin is looked for. A clean focus, with no companion script in the plugin
    directory, stops with a non-zero exit that names CODEX_PLUGIN. Neither run launches anything."""
    refused, record = run_gate(tmp_path, "-x\n")
    assert refused.returncode == 2, refused.stderr
    assert "dash" in refused.stderr, refused.stderr
    assert "CODEX_PLUGIN" not in refused.stderr, "the refusal did not stop the launcher before it looked for the plugin"
    assert launch(record) is None, "the launcher ran node on a focus text it refused"
    clean, record = run_gate(tmp_path, "Review the design.\n")
    assert clean.returncode != 0, "a clean focus with no plugin should stop"
    assert "CODEX_PLUGIN" in clean.stderr, clean.stderr
    assert launch(record) is None, "the launcher ran node with no companion script to run"


def test_codex_gate_script_runs_the_companion_from_the_root(tmp_path):
    """With a clean focus and a plugin that holds a companion script, the launcher reads a relative focus path from the
    caller's directory, moves to the repository root (one level above `tools/`) and runs the companion
    there: `adversarial-review`, `--background`, the options it was given, then `--` and the focus text, each a
    separate argument. A fake `node` stands in for the companion, so nothing real runs."""
    done, record = run_gate(
        tmp_path, "Review the design.\nEnd with a verdict.\n", companion=True, relative=True, args=("--base", "main")
    )
    assert done.returncode == 0, done.stderr
    call = launch(record)
    assert call is not None, "the launcher never ran node"
    cwd, argv = call
    root = tmp_path / "repo"
    assert cwd.resolve() == root.resolve(), f"the companion ran from {cwd}, not from the repository root"
    assert argv == [
        f"{tmp_path / 'plugin'}/scripts/codex-companion.mjs",
        "adversarial-review",
        "--background",
        "--base",
        "main",
        "--",
        "Review the design.\nEnd with a verdict.",
    ]


def test_codex_gate_script_keeps_a_spaced_path_one_argument(tmp_path):
    """A `--cwd` path with a space reaches the companion as one argument, and the focus text as another: the launcher
    passes its options through as given, never joined into one string for the companion to split again. A fake `node`
    stands in for the companion."""
    checkout = tmp_path / "project worktree"
    run_gate(tmp_path, "The scratch repository is made on the first run.\n")
    shutil.copytree(tmp_path / "repo", checkout)
    done, record = run_gate(
        tmp_path, "Review the branch.\n", companion=True, args=("--base", "main", "--cwd", str(checkout))
    )
    assert done.returncode == 0, done.stderr
    call = launch(record)
    assert call is not None, "the launcher never ran node"
    assert call[1][1:] == [
        "adversarial-review",
        "--background",
        "--base",
        "main",
        "--cwd",
        str(checkout),
        "--",
        "Review the branch.",
    ]


def test_codex_gate_script_ships_executable():
    """AGENTS.md and process.md run the launcher directly (`tools/codex_gate.sh FOCUS_FILE …`), never under the
    interpreter of the Python tools, so the starter's copy keeps its executable bit."""
    assert GATE.is_file(), "tools/codex_gate.sh is missing"
    assert os.access(GATE, os.X_OK), "tools/codex_gate.sh is not executable"


def test_no_file_of_the_starter_runs_the_gate_launcher_through_an_interpreter():
    """The launcher is a script run directly (AGENTS.md, process.md, the gate runbook): no file of the starter, a boot
    file among them, tells a reader to run `tools/codex_gate.sh` under `{{INTERPRETER}}`, a Python or a shell, as the
    document check and the other tools are run."""
    found = []
    for path in text_files(STARTER):
        text = path.read_text(encoding="utf-8")
        found += [
            f"{relative(path)}:{line_of(text, match.start())}: '{' '.join(match.group(0).split())}'"
            for match in INTERPRETED_GATE.finditer(text)
        ]
    assert not found, "the gate launcher run through an interpreter, which it is not:\n" + "\n".join(found)
    read = {path.relative_to(STARTER).as_posix() for path in text_files(STARTER)}
    assert set(BOOT_FILES) <= read, "a boot file was not read"


def test_the_interpreted_launcher_pattern_reads_what_it_names():
    for run in [
        "{{INTERPRETER}} tools/codex_gate.sh FOCUS",
        "`{{INTERPRETER}} -I tools/codex_gate.sh FOCUS`",
        "python3 -I ./tools/codex_gate.sh focus.txt",
        "python tools/codex_gate.sh",
        "bash tools/codex_gate.sh FOCUS",
        "sh codex_gate.sh",
        "{{INTERPRETER}}\n  -I\n  tools/codex_gate.sh",
    ]:
        assert INTERPRETED_GATE.search(run), run
    for direct in [
        "tools/codex_gate.sh FOCUS_FILE --base main",
        "The launcher, [tools/codex_gate.sh](tools/codex_gate.sh), is a bash script run directly.",
        "{{INTERPRETER}} -I tools/doc_budgets.py check, then tools/codex_gate.sh FOCUS",
        "python3 -I tools/lit.py; the gate: `tools/codex_gate.sh`",
    ]:
        assert not INTERPRETED_GATE.search(direct), direct


def test_runbooks_cite_the_table_not_restate_it():
    """The gate transition table is process.md's alone (§Adversarial review protocol, The gate transitions): the gate
    runbook names it, and neither runbook carries a copy of its header row."""
    texts = {name: (RUNBOOKS / name).read_text(encoding="utf-8") for name in RUNBOOK_NAMES}
    for name, text in texts.items():
        assert TABLE_HEADER not in text, f"{name} copies the gate transition table; cite process.md's"
    assert "gate transitions" in texts["codex-gate.md"], "codex-gate.md does not cite the gate transitions"


def test_code_carries_one_token_the_literature_tools_repo_url_default():
    """No code file of the starter carries a placeholder but one: the literature tool's default for LIT_REPO_URL, the
    literal token adoption fills. A token anywhere else in code would be rewritten by a fill never meant for it."""
    found = []
    for path in text_files(STARTER):
        if path.suffix in CODE_SUFFIXES:
            text = path.read_text(encoding="utf-8")
            for match in TOKEN.finditer(text):
                line = text.splitlines()[line_of(text, match.start()) - 1].strip()
                found.append((relative(path), match.group(0), line.startswith("REPO_URL = ")))
    assert found == [("starter/tools/lit.py", REPO_URL_TOKEN, True)], found


def test_survey_ships_its_sections_each_with_its_upkeep_rule():
    """The survey document ships its six sections and no content: under each heading its one-line upkeep rule, and
    under the sweep log and the papers index their table's header and separator. The index stays §6, the section
    `tools/lit.py index` reads and `fetch` names in the row it prints."""
    text = SURVEY.read_text(encoding="utf-8")
    assert section_headings(text) == SURVEY_SECTIONS
    for heading in SURVEY_SECTIONS:
        body = [line for _, line in section_body(text, heading) if line.strip()]
        assert body and UPKEEP.fullmatch(body[0]), f"'{heading}' does not open with its upkeep rule"
        rest = body[1:]
        assert len(rest) in (0, 2) and all(line.startswith("|") for line in rest), f"'{heading}' holds content"


def test_queue_ends_with_the_table_fetch_appends_to():
    """`lit.py fetch --queue` numbers its row from the table and appends it at the end of the file, so the queue ships
    with its six-column table last, and empty."""
    lines = [line for line in QUEUE.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert lines[-2:] == QUEUE_TABLE


def test_research_setup_handoff_has_the_contracts_five_sections():
    """The setup handoff is a five-section handoff (process.md §Handoff economics) shipped as a template: its manifest
    holds a fill cell for the execution SHA and one for each component's path, and the pack's version as provenance."""
    text = SETUP_HANDOFF.read_text(encoding="utf-8")
    assert section_headings(text) == HANDOFF_SECTIONS
    manifest = "\n".join(line for _, line in section_body(text, "## Component manifest"))
    assert VERSION_TOKEN in manifest
    assert len(FILL.findall(manifest)) == 6, "the execution SHA and the five components' paths"


def test_skeletons_are_headings_with_one_guidance_line():
    """docs/skeletons/ holds exactly the fifteen templates of SKELETON_NAMES (process.md §Doc taxonomy, the Skeletons
    row), and each is a title and headings with one line of guidance under every heading below the title
    (`skeleton_shape_problems`), none empty and none more. The handoff skeleton's `## ` headings are the contract's
    five (process.md §Handoff economics), the ones the setup handoff keeps, in order."""
    present = sorted(path.name for path in SKELETONS.iterdir()) if SKELETONS.is_dir() else []
    assert present == sorted(SKELETON_NAMES), f"docs/skeletons/ holds {present}, not exactly SKELETON_NAMES"
    problems = []
    for name in SKELETON_NAMES:
        path = SKELETONS / name
        if path.is_symlink() or not path.is_file():
            problems.append(f"{name}: not a regular file")
        else:
            problems += [f"{name}: {found}" for found in skeleton_shape_problems(path.read_text(encoding="utf-8"))]
    assert not problems, "skeletons that are not headings with one line of guidance:\n" + "\n".join(problems)
    assert section_headings((SKELETONS / "handoff.md").read_text(encoding="utf-8")) == HANDOFF_SECTIONS


def test_skeletons_cite_process_by_section_and_link_nothing():
    """A skeleton cites the contract by section in words and links nothing, since a copy lands at another depth (a
    package in the SDD workspace, a focus file in a scratchpad, a kickoff under local/); its guidance is a line of text,
    never a fill comment. Every `§` citation names a core section of process.md, so none cites an extension or a section
    that is not there. A kickoff opens with its launch line, which cites the binding table where the model is bound (the
    model-id test keeps a model out of it), and every one of its sections cites a section."""
    problems = []
    for name in SKELETON_NAMES:
        path = SKELETONS / name
        if not path.is_file():
            problems.append(f"{name}: missing")
            continue
        text = path.read_text(encoding="utf-8")
        problems += [f"{name}: {found}" for found in skeleton_content_problems(text, kickoff=name.startswith(KICKOFF))]
    assert not problems, "skeletons that link, hold a comment or cite what is not a section:\n" + "\n".join(problems)


def test_pr_description_skeleton_sections_in_order():
    """The PR description skeleton's `## ` headings are PR_DESCRIPTION_SECTIONS, exact and in file order: the
    briefing's seven sections and the record's five (process.md §II, Reports to the owner). The check is of the
    structure, never of a sentence of the rule."""
    text = (SKELETONS / "pr-description.md").read_text(encoding="utf-8")
    found = [heading for heading in section_headings(text) if heading.startswith("## ")]
    assert found == PR_DESCRIPTION_SECTIONS, f"pr-description.md has the sections {found}"


def test_cold_read_skeleton_sections_in_order():
    """The cold-read skeleton's `## ` headings are COLD_READ_SECTIONS, exact and in file order: the reader, the
    questions, what stopped the reader, the first question, the return and the briefing (process.md §II, Reports to
    the owner)."""
    text = (SKELETONS / "cold-read.md").read_text(encoding="utf-8")
    found = [heading for heading in section_headings(text) if heading.startswith("## ")]
    assert found == COLD_READ_SECTIONS, f"cold-read.md has the sections {found}"


def test_the_gate_focus_skeleton_passes_the_launchers_dash_check(tmp_path):
    """The gate-focus skeleton carries no dash-led token (process.md §Adversarial review protocol, The gate package),
    and the launcher is the judge, so the rule keeps its one home: run on the skeleton's text with an empty plugin
    directory, a clean text gets past the dash check and stops at the plugin lookup (CODEX_PLUGIN named on stderr,
    nothing launched), where a dash-led token is refused earlier, exit 2, 'dash' on stderr and the tokens on stdout."""
    path = SKELETONS / "gate-focus.md"
    assert path.is_file(), "docs/skeletons/gate-focus.md is missing"
    done, record = run_gate(tmp_path, path.read_text(encoding="utf-8"))
    assert "dash" not in done.stderr, f"the launcher refused the skeleton:\n{done.stdout}{done.stderr}"
    assert done.returncode != 0 and "CODEX_PLUGIN" in done.stderr, done.stderr
    assert launch(record) is None, "the launcher ran node on the skeleton"


def test_adopting_has_both_paths_and_the_prompt():
    """ADOPTING.md has the guide's three sections, exact and in order. Path B holds one fenced block, the fusion
    session's kickoff prompt: it names what the session reads and makes (PROMPT_NAMES) and holds no link, which a
    pasted session could not follow. The reconciliation checklist is a table headed as CHECKLIST_HEADER, with one row
    for each decision of CHECKLIST_DECISIONS in order, a default in every row and the host's choice empty."""
    text = ADOPTING.read_text(encoding="utf-8")
    assert [heading for heading in section_headings(text) if heading.startswith("## ")] == ADOPTING_SECTIONS
    blocks = fenced_blocks([line for _, line in section_body(text, ADOPTING_SECTIONS[1])])
    assert len(blocks) == 1, f"Path B holds {len(blocks)} fenced blocks, not the one prompt"
    absent = [name for name in PROMPT_NAMES if name not in blocks[0]]
    assert not absent, f"the fusion session's prompt does not name {absent}"
    assert "](" not in blocks[0], "the prompt holds a link, which resolves nothing in a pasted session"
    rows = table_rows([line for _, line in section_body(text, ADOPTING_SECTIONS[2])])
    assert rows and rows[0] == CHECKLIST_HEADER, f"the checklist's header is {rows[:1]}, not {CHECKLIST_HEADER}"
    assert len(rows) > 1 and all(set(cell) <= set("-:") for cell in rows[1]), "the header has no separator row"
    assert [row[0] for row in rows[2:]] == CHECKLIST_DECISIONS
    assert all(len(row) == 3 and row[1] and not row[2] for row in rows[2:]), "a row lacks its default or has a choice"


def test_adopting_names_every_file_that_holds_the_version_token():
    """The placeholder table's row for the pack's version names, as code spans, each file of the starter where the
    token stands and no other: an adopter writes the version at the sites the row names, so a site the row lacks would
    keep its token, and a name the starter no longer holds sends the adopter to a file that is not there."""
    lines = ADOPTING.read_text(encoding="utf-8").splitlines()
    row = next((line for line in lines if line.startswith(f"| `{VERSION_TOKEN}`")), "")
    named = {span for span in re.findall(r"`([^`]+)`", row) if span.endswith(".md")}
    holding = {
        path.relative_to(STARTER).as_posix()
        for path in text_files(STARTER)
        if VERSION_TOKEN in path.read_text(encoding="utf-8")
    }
    assert named == holding, f"the row names {sorted(named)}; the token stands in {sorted(holding)}"


def test_adopting_names_every_file_that_holds_each_placeholder():
    """Each row of the placeholder table says where its token stands, and the files it says are the files of the starter
    that hold the token and no other (`placeholder_site_problems`): a file named as a code span, or by the words
    PLACEHOLDER_PROSE_SITES lists for the few the row gives by what they are. An adopter fills a token at the sites its
    row names, so a site the row lacks would keep its token."""
    problems = placeholder_site_problems(ADOPTING.read_text(encoding="utf-8"), STARTER)
    assert not problems, "the placeholder table against the files that hold each token:\n" + "\n".join(problems)


def test_the_placeholder_table_check_catches_what_it_names(tmp_path):
    """A table whose rows match the files passes; a file the row omits, a file it names that holds nothing, a prose word
    the row lost, a row with no 'Stands in' and a placeholder with no row are each reported."""
    table = "\n".join(
        [
            "### The placeholders",
            "",
            "| Placeholder | Meaning | Example |",
            "|---|---|---|",
            "| `{{PROJECT}}` | The name. Stands in `README.md`, `docs/a.md` and the roadmap. Filled in step 2. | `x` |",
            "| `{{OWNER}}` | Who. Stands in `docs/a.md`. Filled in step 2. | `y` |",
        ]
    )
    for name, text in {
        "README.md": "{{PROJECT}}",
        "docs/a.md": "{{PROJECT}} {{OWNER}}",
        "docs/roadmap.md": "{{PROJECT}}",
    }.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text(text, encoding="utf-8")
    prose = {"PROJECT": {"the roadmap": ("docs/roadmap.md",)}}
    other_rows = [f"no row for {{{{{name}}}}}" for name in sorted(PLACEHOLDERS - {"PROJECT", "OWNER"})]
    assert placeholder_site_problems(table, tmp_path, prose) == other_rows
    omitted = table.replace("`README.md`, ", "")
    assert "{{PROJECT}}: the row omits ['README.md'] and names [], which do not hold it" in placeholder_site_problems(
        omitted, tmp_path, prose
    )
    extra = table.replace("`docs/a.md` and", "`docs/a.md`, `docs/b.md` and")
    assert "{{PROJECT}}: the row omits [] and names ['docs/b.md'], which do not hold it" in placeholder_site_problems(
        extra, tmp_path, prose
    )
    lost = table.replace("and the roadmap", "and the plan")
    found = placeholder_site_problems(lost, tmp_path, prose)
    assert "{{PROJECT}}: the row no longer says 'the roadmap'" in found
    bare = table.replace("Stands in", "Appears in")
    assert "{{OWNER}}: the row has no 'Stands in' sentence" in placeholder_site_problems(bare, tmp_path, prose)


def test_setup_has_the_degrade_table():
    """SETUP.md ends with the table of what degrades without each piece, under the one heading DEGRADE_TABLE spells (the
    model-id check finds the rows where a model may stand by its id or its alias). The table has a header, a separator
    and at least DEGRADE_ROWS rows as wide as the header, none with an empty cell; a row for each of DEGRADE_PIECES; and
    the models its rows name are ones the binding table binds, so that a rebinding cannot leave a row describing a
    default that is gone."""
    assert SETUP.is_file(), "SETUP.md is missing"
    text = SETUP.read_text(encoding="utf-8")
    assert section_headings(text).count(DEGRADE_TABLE) == 1, f"SETUP.md must have the heading '{DEGRADE_TABLE}' once"
    rows = table_rows([line for _, line in section_body(text, DEGRADE_TABLE)])
    assert len(rows) > 1 and all(cell and set(cell) <= set("-:") for cell in rows[1]), "the table has no separator row"
    header, data = rows[0], rows[2:]
    assert len(data) >= DEGRADE_ROWS, f"the table has {len(data)} rows, not {DEGRADE_ROWS}"
    assert all(len(row) == len(header) and all(row) for row in data), "a row is narrower than the header or has a gap"
    absent = [piece for piece in DEGRADE_PIECES if not any(re.search(rf"\b{piece}\b", row[0].lower()) for row in data)]
    assert not absent, f"the table has no row for {absent}"
    cells = [row[1] for row in binding_rows(PROCESS.read_text(encoding="utf-8")).values()]
    bound = {match.group(1) for match in map(DEFAULT_CELL.match, cells) if match}
    named = {match.group(0).strip("`") for row in data for match in MODEL_ID.finditer(" ".join(row))}
    assert named <= bound, f"the table names {sorted(named - bound)}, which the binding table does not bind"


def test_mechanics_index_has_sixteen_rows():
    """mechanics/README.md is the index of the mechanics path B picks from: a table headed INDEX_HEADER with a row for
    each name of MECHANICS, in that order, the name as code in a link to its page (that the link goes to the page is
    test_mechanics_index_links_every_page's), a description that cites a core section of the contract with a `§`, and a
    third cell that is one of PATH_B."""
    assert MECHANICS_INDEX.is_file(), "mechanics/README.md is missing"
    rows = table_rows(MECHANICS_INDEX.read_text(encoding="utf-8").splitlines())
    assert rows and rows[0] == INDEX_HEADER, f"the index's header is {rows[:1]}, not {INDEX_HEADER}"
    assert len(rows) > 1 and all(cell and set(cell) <= set("-:") for cell in rows[1]), "the header has no separator row"
    data = rows[2:]
    assert len(data) == len(MECHANICS), f"the index has {len(data)} rows, not {len(MECHANICS)}"
    read = [index_name(row[0]) for row in data]
    assert read == MECHANICS, f"the first cells read [`name`](name.md) for the mechanics in order, not {read}"
    assert all(len(row) == len(INDEX_HEADER) and all(row) for row in data), "a row has a missing or an empty cell"
    outside = [f"{row[0]}: '{row[2]}'" for row in data if row[2] not in PATH_B]
    assert not outside, f"a Path B cell outside {sorted(PATH_B)}: {outside}"
    names = core_section_names()
    problems = []
    for row in data:
        cited = section_citations(row[1])
        if not cited:
            problems.append(f"{row[0]} cites no section of process.md with '§'")
        problems += [f"{row[0]} cites '{name}', no core section of process.md" for name in cited if name not in names]
    assert not problems, "the index's descriptions cite the contract by section:\n" + "\n".join(problems)


def test_mechanics_pages_have_the_shape():
    """The menu is complete and every page is in the one shape. Each of the sixteen mechanics has its page,
    mechanics/<name>.md, which is checked by the list of MECHANICS and not by the pages found, since a page that went
    missing leaves nothing to check. Every page under mechanics/ but the index is the page of one of the sixteen
    (mechanics_page_problems): the title, the six sections in order, a What of one paragraph, Files that are bullets
    opening with a link to a path of the starter and saying what it holds, Variants that open with the default, a
    Grafting of numbered steps that ends with what to keep out until the mechanic is taken, no date, no model's name,
    anchors that name headings, citations of the contract that name core sections, and a link to it from the index."""
    pages = mechanics_pages()
    found = [page_name(page) for page in pages]
    problems = [f"mechanics/{name}.md: the page is missing" for name in MECHANICS if name not in found]
    for page in pages:
        problems += [f"{relative(page)}: {problem}" for problem in mechanics_page_problems(page)]
    assert not problems, "the mechanics pages against the page interface:\n" + "\n".join(problems)


def test_mechanics_index_links_every_page():
    """A mechanic is named as a link to its page, wherever the pack names it. The index has, for each mechanic of
    MECHANICS, a row whose first cell is [`name`](name.md); and neither the index nor a page names a mechanic in a code
    span without linking it, since a name left as code points at nothing. Each problem is told once: a row left as code
    is that code span at its line, not also a row that is missing (`mechanics_link_problems`). That each page exists is
    test_mechanics_pages_have_the_shape's, and that a link reaches a file is
    test_relative_links_resolve_inside_the_pack's."""
    pages = {relative(page): page.read_text(encoding="utf-8") for page in mechanics_pages()}
    problems = mechanics_link_problems(MECHANICS_INDEX.read_text(encoding="utf-8"), pages)
    assert not problems, "the mechanics named against their pages:\n" + "\n".join(problems)


def test_a_row_left_as_code_is_one_problem_in_the_index_check():
    """Each fault of the index is told once: a first cell left as code or linked to another page is one line, at its
    line; a missing row is one line; a name left as code in a page is one line."""
    rows = [f"| [`{name}`]({name}.md) | One line (process.md §II). | first |" for name in MECHANICS]
    index = "\n".join(["# Mechanics", "", "| Mechanic | One line | Path B |", "|---|---|---|", *rows, ""])
    page = {"mechanics/x.md": "A page that names [`plans`](plans.md) and `design-docs`.\n"}
    assert mechanics_link_problems(index, {}) == []
    code = "a mechanic named as code and not linked"
    assert mechanics_link_problems(index, page) == [f"mechanics/x.md:1: design-docs: {code}"]
    as_code = index.replace("[`plans`](plans.md)", "`plans`")
    row = 5 + MECHANICS.index("plans")
    assert mechanics_link_problems(as_code, {}) == [f"mechanics/README.md:{row}: plans: {code}"]
    wrong_target = index.replace("[`plans`](plans.md)", "[`plans`](other.md)")
    assert len(mechanics_link_problems(wrong_target, {})) == 1
    absent = index.replace(rows[MECHANICS.index("plans")] + "\n", "")
    assert mechanics_link_problems(absent, {}) == ["the index has no row that opens with [`plans`](plans.md)"]


def test_each_entering_later_step_finds_the_starters_sites():
    """Every mechanics page ends its Grafting with the step 'Entering later', which names a `git grep` that finds the
    starter's sites of the mechanic. Each pattern is run over the starter (`grep_matches`, which reads `git grep`'s
    flags -n, -i and -E as `re` reads them) and must match at least one line, so that a page's pattern cannot go stale
    when the starter's text moves."""
    problems = []
    for page in mechanics_pages():
        try:
            found = entering_later_problems(page.read_text(encoding="utf-8"), STARTER)
        except ValueError as error:
            problems.append(f"{relative(page)}: {error}")
            continue
        problems += [
            f"{relative(page)}: `git grep` for '{pattern}' matches nothing under starter/"
            for pattern, count in found
            if count == 0
        ]
    assert not problems, "the 'Entering later' patterns against the starter:\n" + "\n".join(problems)


def test_the_entering_later_reader_follows_git_grep(tmp_path):
    """The step is read from its numbered line to the next step, its commands from their code spans; flags -n, -i and -E
    are read, and any other flag, a path or a basic expression with operators is refused; matches are counted by line,
    case folded only with -i; a pattern that matches nothing is reported with a count of 0."""
    page = "\n".join(
        [
            "## Grafting",
            "",
            "1. **Take it.** Do.",
            "2. **Entering later.** Until then stays out. `git grep -n -i -E 'Alpha|beta (one|two)'`",
            "   finds the rest; and `git grep -n -i zzz` too, and `git grep -n -E \"c\\.d\"`.",
            "3. **Another.** `git grep nothing-here`",
        ]
    )
    assert entering_later_step(page) == (
        "2. **Entering later.** Until then stays out. `git grep -n -i -E 'Alpha|beta (one|two)'` "
        "finds the rest; and `git grep -n -i zzz` too, and `git grep -n -E \"c\\.d\"`."
    )
    assert entering_later_step("## Grafting\n\n1. **Take it.**\n") is None
    commands = git_greps(entering_later_step(page))
    assert [flags for flags, _ in commands] == [{"-n", "-i", "-E"}, {"-n", "-i"}, {"-n", "-E"}]
    assert [pattern for _, pattern in commands] == ["Alpha|beta (one|two)", "zzz", "c\\.d"]
    for refused in ["`git grep -w word`", "`git grep -n word docs/`", "`git grep -E`"]:
        with pytest.raises(ValueError, match="is not git grep with"):
            git_greps(refused)
    with pytest.raises(ValueError, match="basic expression"):
        grep_matches(set(), "a.b", tmp_path)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.md").write_text("an ALPHA line\nbeta two\nbeta three\nc.d and cxd\n", encoding="utf-8")
    (tmp_path / "blob.bin").write_bytes(b"\xff alpha")
    counts = dict(entering_later_problems(page, tmp_path))
    assert counts == {"Alpha|beta (one|two)": 2, "zzz": 0, "c\\.d": 1}
    assert grep_matches({"-n", "-E"}, "alpha", tmp_path) == []
    with pytest.raises(ValueError, match="no 'Entering later' step"):
        entering_later_problems("## Grafting\n\n1. **Take it.**\n", tmp_path)
    with pytest.raises(ValueError, match="no `git grep` command"):
        entering_later_problems("## Grafting\n\n1. **Entering later.** Nothing here.\n", tmp_path)


def test_setup_citations_name_core_sections_of_the_contract():
    """Every `§` in SETUP.md cites a core section of process.md (the runbooks and ADOPTING.md are cited in words), so
    that a section renamed in the contract cannot leave the guide pointing at nothing; and what a citation says after
    its comma, `§Model policy, Dispatch`, names a subsection of that section in process.md (`section_subsections`: a
    `###` heading or a bolded run-in label such as `**Checkouts.**`, in either case spelling) or steps the section
    numbers (`§II, stages 3 and 5`), so that a renamed subsection cannot either."""
    assert SETUP.is_file(), "SETUP.md is missing"
    text = SETUP.read_text(encoding="utf-8")
    cited = section_citations(text)
    assert cited, "SETUP.md cites no section of process.md with '§'"
    stray = sorted({name for name in cited if name not in core_section_names()})
    assert not stray, f"SETUP.md cites {stray}, which are no core sections of process.md"
    problems = subsection_problems(text, PROCESS.read_text(encoding="utf-8"))
    assert not problems, "SETUP.md cites a subsection that process.md lacks:\n" + "\n".join(problems)


def run_make_check(host: Path, timeout: float) -> str:
    """The output (both streams) of `make check` run in `host` as its CI runs it, which must exit 0. Skips the test when
    `make` is not on the PATH, saying the pack's own tests need it; fails, with what the run had printed, when the run
    outlasts `timeout` seconds or exits non-zero. The child gets this process's environment with bytecode writing off,
    so that the run leaves nothing behind in the pack."""
    make = shutil.which("make")
    if make is None:
        pytest.skip("the pack's own tests need `make` on the PATH: the example host's check is a make target")
    env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    try:
        done = subprocess.run(
            [make, "-C", str(host), "check"], capture_output=True, text=True, env=env, check=False, timeout=timeout
        )
    except subprocess.TimeoutExpired as error:
        printed = "".join(
            part.decode("utf-8", "replace") if isinstance(part, bytes) else part or ""
            for part in (error.stdout, error.stderr)
        )
        pytest.fail(f"`make check` in the example host did not finish in {timeout:g} s:\n{printed}")
    output = done.stdout + done.stderr
    assert done.returncode == 0, f"`make check` in the example host exited {done.returncode}:\n{output}"
    return output


def test_host_fixture_checks_pass():
    """The example host's own check passes as its CI runs it: `make check` in the fixture's directory exits 0 and runs
    its one test, within HOST_CHECK_SECONDS. unittest writes the count to stderr, so both streams are read. The
    directory is built from this file, never from the working directory, since the pack's tests also run in a release
    clone, where there is no `pack/`. Without `make` on the PATH the test is skipped (`run_make_check`)."""
    output = run_make_check(HOST, HOST_CHECK_SECONDS)
    assert "Ran 1 test" in output, output


def test_the_host_check_skips_without_make_and_fails_on_a_run_that_never_ends(tmp_path, monkeypatch):
    """Without `make` on the PATH the run is skipped with a message naming `make`; with it, a check that outlasts its
    timeout fails with the time and what the run printed, and one that exits non-zero with its status."""
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    with pytest.raises(pytest.skip.Exception, match="need `make`"):
        run_make_check(tmp_path, 1)
    monkeypatch.undo()
    if shutil.which("make") is None:
        pytest.skip("the pack's own tests need `make` on the PATH")
    (tmp_path / "Makefile").write_text("check:\n\t@echo started\n\t@sleep 2\n", encoding="utf-8")
    with pytest.raises(pytest.fail.Exception, match=r"did not finish in 0\.5 s"):
        run_make_check(tmp_path, 0.5)
    (tmp_path / "Makefile").write_text("check:\n\t@echo boom >&2; exit 3\n", encoding="utf-8")
    with pytest.raises(AssertionError, match=r"(?s)exited [1-9]\d*:.*boom"):
        run_make_check(tmp_path, 30)


def host_fixture_problems(host: Path) -> list[str]:
    """What the example host at `host` lacks of what it exists to carry, one line each: a file of HOST_FILES that is
    not a regular file or lacks its text, a file that names the pack, and a folder of the pack's layout (HOST_ABSENT)
    that the host has, since the host is there to collide with the starter's layout and not to share it."""
    problems = []
    for name, markers in HOST_FILES.items():
        path = host / name
        if path.is_symlink() or not path.is_file():
            problems.append(f"{name}: not a regular file")
            continue
        text = path.read_text(encoding="utf-8")
        problems += [f"{name}: lacks {marker!r}" for marker in markers if marker not in text]
        if "quoin" in text.lower():
            problems.append(f"{name}: names the pack, which the host knows nothing of")
    problems += [
        f"{name}: the host has the pack's own folder, where its conventions must differ"
        for name in HOST_ABSENT
        if os.path.lexists(host / name)
    ]
    return problems


def test_host_fixture_has_its_conventions():
    """The example host has its twelve files, each a regular file, and in them the conventions the fusion session must
    reconcile with the starter's defaults: HOST_FILES gives each file's text (the commit subject and the squash merge,
    the code owners' team, the CI events and command, the make recipe with its tab, the operations headings, the
    handler's signature). The host knows nothing of the pack, so no file names it; and it has none of the folders the
    starter lays out (HOST_ABSENT: designs, reports and runbooks under docs/), which is the collision the fixture
    stands for: its own conventions in their place."""
    problems = host_fixture_problems(HOST)
    assert not problems, "the host fixture lacks what it exists to carry:\n" + "\n".join(problems)


def test_the_host_fixture_check_catches_a_folder_of_the_packs_layout(tmp_path):
    """Planted in a scratch copy of the host, each of the pack's folders is reported; the copy as it stands is not."""
    host = tmp_path / "host"
    shutil.copytree(HOST, host, ignore=shutil.ignore_patterns(*SKIPPED_DIRS))
    assert host_fixture_problems(host) == []
    for name in HOST_ABSENT:
        (host / name).mkdir(parents=True)
        (host / name / ".gitkeep").write_text("", encoding="utf-8")
        found = host_fixture_problems(host)
        assert found == [f"{name}: the host has the pack's own folder, where its conventions must differ"]
        shutil.rmtree(host / name)
    (host / "docs" / "designs").write_text("a file in the folder's place\n", encoding="utf-8")
    assert len(host_fixture_problems(host)) == 1


# The checks above are only as good as the helpers they stand on, so these show the helpers reading what they should.


def test_markdown_links_read_outside_fences_and_code_spans():
    text = "\n".join(
        [
            "[a](one.md) and `[b](two.md)` then [c](three.md#part)",
            "```",
            "[d](four.md)",
            "```",
            "~~~",
            "[e](five.md)",
            "~~~",
            "[f](https://example.invalid/x) [g](#here)",
            "    ```",
            "[h](six.md)",
        ]
    )
    assert markdown_links(text) == [
        (1, "one.md"),
        (1, "three.md#part"),
        (8, "https://example.invalid/x"),
        (8, "#here"),
        (10, "six.md"),
    ]


def test_fill_comment_check_names_the_condition_and_skips_fences():
    """Each planted malformed comment is reported with the condition that failed and the grammar; a well-formed one is
    not, and neither is a documented example inside a fence."""
    good = "A line <!-- fill: the goal; two or three lines --> and more."
    assert fill_comment_faults(good) == []
    planted = {
        "wrong spelling": ("<!--fill: what; rule -->", "does not open with '<!-- fill: '"),
        "wrong case": ("<!-- Fill: what; rule -->", "does not open with '<!-- fill: '"),
        "not closed": ("<!-- fill: what; rule", "is not closed by ' -->'"),
        "a '>' inside": ("<!-- fill: <what>; <rule> -->", "or holds a '>' before it"),
        "no semicolon": ("<!-- fill: what, the rule -->", "has no ';'"),
    }
    for what, (line, expected) in planted.items():
        faults = fill_comment_faults(line)
        assert len(faults) == 1 and expected in faults[0] and FILL_GRAMMAR in faults[0], (what, faults)
    text = "\n".join(["```", "<!-- fill: <what>; <rule> -->", "```", good, "<!-- fill: no rule -->"])
    assert fill_comment_problems(text) == [
        f"line 5: has no ';' between what is filled and the rule it follows, as {FILL_GRAMMAR}: <!-- fill: no rule -->"
    ]


def test_an_unclosed_fence_is_found_at_its_opening_line():
    assert open_fence_line("no fence\n```\ncode\n```\ntext\n") is None
    assert open_fence_line("text\n```\ncode\n") == 2
    assert open_fence_line("~~~\na\n~~~\n```\nb\n") == 4
    assert open_fence_line("```\n[a](x.md)\n") == 1
    assert open_fence_line("    ```\nindented, not a fence\n") is None
    assert open_fence_line("") is None


def test_the_link_check_catches_an_escape_and_a_missing_target(tmp_path, monkeypatch):
    pack = tmp_path / "pack"
    pack.mkdir()
    (tmp_path / "above.md").write_text("above the pack\n", encoding="utf-8")
    (pack / "ok.md").write_text("inside the pack\n", encoding="utf-8")
    page = pack / "page.md"
    page.write_text(
        "[escape](../above.md) [missing](missing.md) [absolute](/ok.md) [case](OK.md)\n"
        "[ok](ok.md#part) [anchor](#top) [external](https://example.invalid/x) `[code](nowhere.md)`\n",
        encoding="utf-8",
    )
    monkeypatch.setitem(globals(), "PACK", pack)
    assert unresolved_links(page) == [
        "page.md:1: ../above.md",
        "page.md:1: missing.md",
        "page.md:1: /ok.md",
        "page.md:1: OK.md",
    ]


def test_the_shapes_catch_what_they_name():
    examples = {
        "email": "someone" + "@" + "example.org",
        "openai-key": "sk-" + "a" * 24,
        "github-token": "ghp" + "_" + "a" * 36,
        "aws-key": "AKIA" + "A" * 16,
        "slack-token": "xoxb" + "-" + "1" * 12,
        "private-key": "-----BEGIN " + "RSA PRIVATE KEY" + "-----",
        "jwt": ".".join(["eyJ" + "a" * 12, "b" * 12, "c" * 12]),
    }
    assert set(examples) == set(SHAPES)
    for name, example in examples.items():
        assert SHAPES[name].search(f"a line with {example} in it"), name
    ordinary = "an ordinary line of prose with a v1.2 tag, a 3-part-name and a path like docs/plans/README.md"
    assert not [name for name, shape in SHAPES.items() if shape.search(ordinary)]


def test_retired_report_wording_is_named_when_planted():
    """A text that holds each of the five phrases, one in capitals and one broken across a line, is reported with all
    five, in the tuple's order wherever they stand in the text; a text that holds none, or only half of a phrase, is
    reported with none."""
    phrases = list(RETIRED_REPORT_WORDING)
    assert len(phrases) == 5
    stood = list(reversed(phrases))
    stood[1] = stood[1].upper()
    stood[0] = stood[0].replace(" ", "\n  ", 1)
    planted = "\n".join(f"A line that holds {phrase} in it." for phrase in stood)
    assert retired_wording_hits(planted) == phrases
    for phrase in phrases:
        assert retired_wording_hits(f"A line with {phrase} in it.") == [phrase]
    assert retired_wording_hits("A briefing for an owner who comes to it cold, with the record folded below it.") == []
    assert retired_wording_hits("The layers of a high-level view, and a top that is done, with results.") == []


def test_retired_report_wording_is_found_in_any_file(tmp_path):
    """A file of any name is read, the two exempt paths are not, and a clean file is not named. A regular file named
    like a cache directory is read; a `.git` file and the files of a pruned directory are not."""
    files = {
        "Makefile": "top layer",
        "ci/ci.yml": "in layers",
        "CHANGELOG.md": "high-level layer",
        "tests/test_pack.py": "high-level layer",
        "notes.md": "A briefing for an owner who comes to it cold.",
        "__pycache__": "layered description",
        ".pytest_cache": "done, results, recommendations",
        ".git": "top layer",
        "sub/__pycache__/cached.txt": "in layers",
    }
    for name, text in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    assert retired_wording_found(tmp_path) == [
        ".pytest_cache: 'done, results, recommendations'",
        "Makefile: 'top layer'",
        "__pycache__: 'layered description'",
        "ci/ci.yml: 'in layers'",
    ]


def test_github_slug_reads_a_heading_as_github_does():
    assert github_slug("### II. The loop — one item, two sessions") == "ii-the-loop--one-item-two-sessions"
    assert github_slug("## Extension — measurement work") == "extension--measurement-work"
    assert github_slug("### Small-change lane") == "small-change-lane"
    assert github_slug("## A `code_name` (and more)") == "a-code_name-and-more"


def test_without_section_cuts_to_the_next_section_outside_fences():
    text = "# T\n\n## A\n\nkeep\n\n## B\n\n```\n## not a heading\n```\n\ncut\n\n## C\n\nkeep too\n"
    assert without_section(text, "## B") == "# T\n\n## A\n\nkeep\n\n## C\n\nkeep too\n"
    assert without_section(text, "## C") == "# T\n\n## A\n\nkeep\n\n## B\n\n```\n## not a heading\n```\n\ncut\n\n"


def test_section_reader_reads_exact_and_prefix_headings_to_the_next_heading_of_its_level():
    """`section_body` and `without_section` project one reader (`section_span`): a heading that reads exactly or, with
    `prefix`, starts with the text; the end is the next heading of the same or a higher level; a heading in fenced code
    opens and ends nothing; a deeper heading is part of the section."""
    text = "\n".join(
        [
            "# T",
            "```",
            "## A fenced start",
            "```",
            "## A — and more",
            "in A",
            "### Deeper",
            "in deeper",
            "```",
            "## a fenced end",
            "```",
            "## B",
            "in B",
        ]
    )
    assert section_body(text, "## A fenced start") == []
    assert section_body(text, "## A", prefix=False) == []
    assert section_body(text, "## A", prefix=True) == [
        (6, "in A"),
        (7, "### Deeper"),
        (8, "in deeper"),
        (9, "```"),
        (10, "## a fenced end"),
        (11, "```"),
    ]
    assert section_body(text, "### Deeper") == [(8, "in deeper"), (9, "```"), (10, "## a fenced end"), (11, "```")]
    assert section_body(text, "## B") == [(13, "in B")]
    assert without_section(text, "## B") == text[: text.index("## B")]
    with pytest.raises(ValueError):
        without_section(text, "## Absent")


def test_atx_headings_skip_fenced_code():
    lines = ["# T", "```", "# a comment, not a heading", "```", "## A", "~~~", "### also not", "~~~", "text", "### B"]
    assert atx_headings(lines) == [(0, 1), (4, 2), (9, 3)]
    assert [heading for heading, _ in heading_bodies(lines)] == ["## A", "### B"]


def test_fenced_blocks_and_table_rows_read_what_they_should():
    lines = ["text", "```", "one", "| not | a row |", "```", "| a | b |", "~~~", "two", "~~~", "```", "open"]
    assert fenced_blocks(lines) == ["one\n| not | a row |", "two"]
    assert fenced_blocks(["```", "```", "after"]) == [""]
    assert fenced_blocks(["no fence", "at all"]) == []
    rows = ["| Decision | The pack's default |", "|---|:-:|", "| x |  |", "text | not a row", " | indented |", "|a|b|c|"]
    assert table_rows(rows) == [["Decision", "The pack's default"], ["---", ":-:"], ["x", ""], ["a", "b", "c"]]


def test_boot_file_readers_read_what_they_should():
    text = "\n".join(
        [
            "# Title",
            "Goal line.",
            "**Status (a day):** a state.",
            "**Next:** a session.",
            "## Way of working — the digest (x)",
            "- first (process.md §II, the stop; §Budgets)",
            "  continued here (process.md §Model",
            "  policy)",
            "",
            "- second",
            "",
            "```",
            "## not a heading",
            "```",
            "stray prose",
            "## Load-bearing facts",
            "- a fact",
        ]
    )
    tool = doc_budgets()
    assert tool.h1_block(text) == "Goal line.\n**Status (a day):** a state.\n**Next:** a session."
    lines = [line for _, line in section_body(text, DIGEST, prefix=True)]
    assert lines[0] == "- first (process.md §II, the stop; §Budgets)" and lines[-1] == "stray prose"
    assert "## not a heading" in lines and "- a fact" not in lines
    assert section_body(text, "## Absent", prefix=True) == []
    assert tool.top_level_bullets(text, DIGEST) == [
        "- first (process.md §II, the stop; §Budgets)\n  continued here (process.md §Model\n  policy)",
        "- second",
    ]
    assert section_citations(text) == ["II", "Budgets", "Model policy"]
    assert {"II", "Model policy", "Small-change lane", "The seats"} <= core_section_names()
    assert not core_section_names() & {"Extension — measurement work", "measurement work"}
    roadmap = "# R\n**Status: one.**\n\n## A\n**Status: two**\nmore\n\n### B\ntext\n\n**Status: three.**\ntext\n"
    assert tool.status_paragraphs(roadmap) == ["**Status: one.**", "**Status: two**\nmore", "**Status: three.**\ntext"]
    assert tool.status_paragraphs("fill\n**Status: joined.**") == ["fill\n**Status: joined.**"]
    assert tool.status_paragraphs("Status: unbolded\n\n**Status ( not a marker\n") == []


def test_the_sha_rule_reads_hashes_and_nothing_else():
    """What the status-site test reads as a commit hash is the document check's rule: seven to forty lower-case hex
    digits as a word, with at least one letter and one digit, so that a seven-letter word spelled in a to f and a long
    number are not hashes."""
    sha = doc_budgets().SHA
    for hashed in ["abc1234", "merged at 5e8f1a2.", "0123456789abcdef0123"]:
        assert sha.search(hashed), hashed
    plain_lines = [
        "2030-02-27 in PR #12",
        "a decade ago, a facade, 123456",
        "abc123 and ABCDEF0",
        "abcdefg1, v0.1.0",
        "a defaced tree",
        "id 20300227",
    ]
    for plain in plain_lines:
        assert not sha.search(plain), plain


def test_subsection_citations_are_held_to_the_sections_they_cite():
    """A citation's second part is read, and held to the cited section's subsections: planted in a small process.md, a
    `###` heading, a run-in label, a bullet's and a numbered step's label and a stage locator pass in either case
    spelling; an absent subsection, an absent stage and a subsection of another section are each reported."""
    process = "\n".join(
        [
            "## Model policy",
            "### The binding table",
            "text",
            "**Records.** Rulings.",
            "- **Waiting on a job.** Wait.",
            "## Session types",
            "### II. The loop — one item, two sessions",
            "**Checkouts.** Worktrees.",
            "3. **Design doc.** Write it.",
            "4. **Review.** Gate it.",
            "### III. Survey session",
            "**Triggers:** when.",
        ]
    )
    assert section_subsections(process, "Model policy") == ({"binding table", "records", "waiting on a job"}, set())
    assert section_subsections(process, "II") == ({"checkouts", "design doc", "review"}, {3, 4})
    assert section_subsections(process, "Extension — measurement work") == (set(), set())
    good = (
        "(§Model policy, the binding table; §Model policy, Records; §II, Checkouts;"
        " §II, stages 3 and 4; §II, stage 3)"
    )
    assert subsection_problems(good, process) == []
    assert subsection_problems("§Model policy and nothing after; §Imaginary, Records", process) == []
    planted = (
        "(§Model policy, Dispatch; §II, Records; §II, stages 3 and 5;"
        " §Model policy,\nThe\nbinding   table; §III, Checkouts)"
    )
    assert subsection_problems(planted, process) == [
        "§Model policy, Dispatch: no subsection of that name under the section",
        "§II, Records: no subsection of that name under the section",
        "§II, stages 3 and 5: the section has no step [5]",
        "§III, Checkouts: no subsection of that name under the section",
    ]


def test_section_citations_read_prose_cells_and_fences():
    text = "\n".join(
        [
            "Prose (process.md §Adversarial review",
            "protocol; a runbook, section 1) and (process.md §II, stage 3).",
            "",
            "| Without | The rule |",
            "|---|---|",
            "| a piece | process.md §Conventions |",
            "| another | process.md §Budgets; process.md §Model policy, Dispatch |",
            "",
            "```",
            "§Inside a fence",
            "```",
        ]
    )
    assert sorted(section_citations(text)) == sorted(
        ["Adversarial review protocol", "II", "Conventions", "Budgets", "Model policy"]
    )
    assert section_citations("a runbook, section 1, and no citation") == []


def test_text_files_skip_caches_and_binary_files(tmp_path, monkeypatch):
    for name, data in {
        "README.md": b"text\n",
        ".github/workflows/ci.yml": b"on: push\n",
        ".git/config": b"inside git\n",
        "linked/.git": b"gitdir: elsewhere\n",
        "tests/__pycache__/x.pyc": b"a cache\n",
        ".pytest_cache/state": b"a cache\n",
        "blob.bin": b"\xff\xfe\x00",
    }.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(data)
    monkeypatch.setitem(globals(), "PACK", tmp_path)
    assert [relative(path) for path in text_files()] == [".github/workflows/ci.yml", "README.md"]


def test_the_text_check_catches_other_encodings_and_a_nul(tmp_path):
    """Bytes that are not valid UTF-8, and a NUL byte, which UTF-16 or UTF-32 text without a byte-order mark carries in
    every ASCII character, are each reported by file; UTF-8 with a byte-order mark is text, and .git and the caches
    are not read."""
    for name, data in {
        "README.md": "plain text\n".encode("utf-8"),
        "bom.md": "﻿text with a byte-order mark\n".encode("utf-8"),
        "utf16.md": "text\n".encode("utf-16"),
        "docs/utf16le.md": "text\n".encode("utf-16-le"),
        "latin1.md": "café\n".encode("latin-1"),
        "nul.txt": b"a \x00 byte\n",
        ".git/blob": b"\xff inside git\n",
        "tests/__pycache__/x.pyc": b"\xff a cache\n",
    }.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_bytes(data)
    assert not_utf8_text(tmp_path) == [
        "docs/utf16le.md: a NUL byte",
        "latin1.md: not valid UTF-8",
        "nul.txt: a NUL byte",
        "utf16.md: not valid UTF-8",
    ]


def test_the_model_id_check_reads_the_binding_sites_and_nothing_else(tmp_path):
    """Ids planted at the sites that may name one are read; ids planted anywhere else are reported, each at its line."""
    ok, bad = "claude-" + "sonnet-5-5", "claude-" + "opus-5-5"

    def table(model: str) -> list[str]:
        return ["| Role | Default |", "|---|---|", f"| Counsel | `{model}`, max effort |"]

    files = {
        "starter/docs/process.md": [
            "# Process",
            f"{bad} before the section",
            "## Model policy",
            "### The binding table",
            f"{bad} in the prose of the section",
            *table(ok),
            f"{bad} in the prose after the table",
            "### The seats",
            *table(bad),
        ],
        "starter/.claude/agents/counsel.md": ["---", f"model: {ok}", "---", f"{bad} in the body"],
        "starter/.claude/agents/stray.md": ["no frontmatter", f"model: {bad}"],
        "SETUP.md": [
            "# Setup",
            "## What degrades without each piece",
            f"{bad} in its prose",
            *table(ok),
            "## Next",
            *table(bad),
        ],
        "README.md": [f"{bad} in an ordinary file"],
        "tests/test_x.py": [f'ID = "{bad}"'],
    }
    for name, lines in files.items():
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("\n".join(lines) + "\n", encoding="utf-8")
    planted = [
        f"{name}:{number}: {bad}"
        for name, lines in files.items()
        for number, line in enumerate(lines, 1)
        if bad in line
    ]
    stray, read = model_id_report(tmp_path)
    assert sorted(stray) == sorted(planted) and len(planted) == 10
    assert read == {"starter/docs/process.md", "starter/.claude/agents/counsel.md", "SETUP.md"}
    empty = tmp_path / "empty"
    empty.mkdir()
    assert model_id_report(empty) == ([], set())
    assert not MODEL_ID.search("claude-code and claude --model <id>, the pattern's own text: " + MODEL_ID.pattern)


def test_binding_rows_read_the_table_of_the_binding_section():
    row = ["Counsel", "`m-1`, max effort", "the same", "`.claude/agents/counsel.md`"]
    header = "| " + " | ".join(BINDING_HEADER) + " |"
    lines = ["## Model policy", "### The binding table", "", header, "|---|---|---|---|"]
    lines += ["| " + " | ".join(row) + " |", "### The seats", "| Seat | x | y | z |"]
    assert binding_rows("\n".join(lines)) == {"Counsel": row}
    for text in ["## Model policy", "\n".join(lines[:3] + ["| Role | Default |", "|---|---|"])]:
        with pytest.raises(ValueError):
            binding_rows(text)


def test_seat_frontmatter_reads_the_subset_of_yaml_the_seats_use():
    good = "---\nname: x\ndescription: >\n  one two\n  three\n\nmodel: m-1\n---\nnot: read\n"
    assert seat_frontmatter(good) == {"name": "x", "description": "one two three", "model": "m-1"}
    for bad in [
        "no frontmatter\n",
        "---\nname: x\n",
        "---\ndescription: >\nnot indented: so not part of the block\n---\n",
        "---\ndescription: Rules: on one question\n---\n",
        "---\ndescription: ends with a colon:\n---\n",
        "---\nmodel: m-1 # a comment YAML would drop\n---\n",
        "---\nname: x\nname: y\n---\n",
        "---\nname: x\n  stray: indented\n---\n",
        "---\nmodel:\n---\n",
    ]:
        with pytest.raises(ValueError):
            seat_frontmatter(bad)


def test_seat_files_are_held_to_the_binding_rows(tmp_path):
    """The comparison behind the frontmatter check, run on seat files planted in a scratch directory: files that match
    their rows pass; a wrong model, effort or tool list, a missing file, an extra file, a malformed frontmatter, a wrong
    name, no description, and a row that is missing or set elsewhere are each reported."""
    ok, wrong = "claude-" + "sonnet-5-5", "claude-" + "opus-5-5"
    rows = {
        role: [role, f"`{ok}`, max effort", "the same", f"`.claude/agents/{seat}.md`"]
        for role, seat in SEAT_ROLES.items()
    }

    def seat_file(seat: str, **changes: str | None) -> str:
        fields = {"name": seat, "description": "A seat.", "model": ok, "effort": "max"}
        fields.update({"disallowedTools": SEAT_TOOLS_REMOVED, **changes})
        lines = [f"{key}: {value}" for key, value in fields.items() if value is not None]
        return "\n".join(["---", *lines, "---", "The charter.", ""])

    for seat in SEAT_ROLES.values():
        (tmp_path / f"{seat}.md").write_text(seat_file(seat), encoding="utf-8")
    assert seat_file_problems(rows, tmp_path) == []

    (tmp_path / "counsel.md").unlink()
    astray = seat_file("reviewer", model=wrong, effort="high", disallowedTools="Edit, Write")
    (tmp_path / "reviewer.md").write_text(astray, encoding="utf-8")
    (tmp_path / "extra.md").write_text("not a seat\n", encoding="utf-8")
    assert seat_file_problems(rows, tmp_path) == [
        "counsel.md: no such seat file",
        f"reviewer.md: model is '{wrong}', the table binds '{ok}'",
        "reviewer.md: effort is 'high', the table binds 'max'",
        f"reviewer.md: disallowedTools is 'Edit, Write', the table binds '{SEAT_TOOLS_REMOVED}'",
        "extra.md: in the agents directory but not a seat file",
    ]

    (tmp_path / "extra.md").unlink()
    (tmp_path / "counsel.md").write_text("no frontmatter\n", encoding="utf-8")
    renamed = seat_file("reviewer", name="review", description=None)
    (tmp_path / "reviewer.md").write_text(renamed, encoding="utf-8")
    rows["Reviewer"][3] = "`.claude/agents/other.md`"
    assert seat_file_problems(rows, tmp_path) == [
        "counsel.md: the file does not open with a frontmatter between two '---' lines",
        "the 'Reviewer' row is set at `.claude/agents/other.md`, not at `.claude/agents/reviewer.md`",
        "reviewer.md: name is 'review', the table binds 'reviewer'",
        "reviewer.md: no description",
    ]
    del rows["Counsel"]
    missing_row = "the binding table has no 'Counsel' row whose default reads `id`, effort"
    assert seat_file_problems(rows, tmp_path)[0] == missing_row


def test_the_skeleton_checks_catch_what_they_name():
    """A good skeleton and a good kickoff pass both checks, and each planted defect is reported by the check that names
    it: for the shape, a heading with two lines, none before the next heading or none at the end of the file, a deeper
    heading held to the same rule, a header paragraph of two lines, no title, two titles and no `## ` heading; for the
    content, a link, a comment, a citation of an unknown section and of an extension, no citation, and for a kickoff
    an opening other than its launch line, a launch line without the binding table or the effort, and a section that
    cites nothing."""

    def text(*lines: str) -> str:
        return "\n".join(lines) + "\n"

    cite = "*Guidance (process.md §II, stage 1).*"
    good = text(
        "# T",
        "",
        "*A field.*",
        "",
        "*Another.*",
        "",
        "## One",
        "",
        cite,
        "",
        "### Deeper",
        "",
        "*More.*",
        "",
        "## Two",
        "",
        cite,
    )
    launch = "Run `claude --model ‹the class's model, process.md §Model policy, the binding table› --effort xhigh`."
    kickoff = text("# K", "", LAUNCH, "", launch, "", "## Reads", "", "Read it (process.md §II, stage 1).")
    assert skeleton_shape_problems(good) == [] and skeleton_content_problems(good) == []
    assert skeleton_shape_problems(kickoff) == [] and skeleton_content_problems(kickoff, kickoff=True) == []
    shape = {
        "two lines": (text("# T", "## One", cite, "more", "## Two", cite), "'## One' is followed by 2"),
        "none before the next heading": (text("# T", "## One", "## Two", cite), "'## One' is followed by 0"),
        "none at the end of the file": (text("# T", "## One", cite, "## Two", ""), "'## Two' is followed by 0"),
        "two under a deeper heading": (text("# T", "## One", "### In", cite, cite), "'### In' is followed by 2"),
        "a header paragraph of two lines": (text("# T", "*a*", "*b*", "", "## One", cite), "more than one line"),
        "no title": (text("## One", cite), "one '# ' title"),
        "two titles": (text("# T", "# U", "## One", cite), "one '# ' title"),
        "no second-level heading": (text("# T", "", "*A field.*"), "no '## ' heading"),
    }
    for what, (planted, expected) in shape.items():
        assert any(expected in found for found in skeleton_shape_problems(planted)), what
    content = {
        "a link": (good.replace("*More.*", "[More](more.md)."), "it links"),
        "a comment": (good.replace("*More.*", "<!-- fill: more; the rule -->"), "HTML comment"),
        "an unknown section": (good.replace("§II, stage 1", "§Imaginary, stage 1"), "cites 'Imaginary'"),
        "an extension": (good.replace("§II", "§" + EXTENSIONS[0][3:]), f"cites '{EXTENSIONS[0][3:]}'"),
        "no citation": (good.replace("§II, stage 1", "stage 1"), "cites no section"),
    }
    for what, (planted, expected) in content.items():
        assert skeleton_shape_problems(planted) == [], what
        assert any(expected in found for found in skeleton_content_problems(planted)), what
    opening = {
        "an opening other than the launch line": (kickoff.replace(LAUNCH, "## Reads first"), "does not open with"),
        "no binding table in the launch line": (kickoff.replace(", the binding table", ""), "does not open with"),
        "no effort in the launch line": (kickoff.replace(" --effort xhigh", ""), "does not open with"),
        "a section that cites nothing": (kickoff.replace("(process.md §II, stage 1)", "now"), "'## Reads' cites no"),
    }
    for what, (planted, expected) in opening.items():
        assert skeleton_shape_problems(planted) == [], what
        assert any(expected in found for found in skeleton_content_problems(planted, kickoff=True)), what
