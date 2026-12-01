#!/usr/bin/env python3
"""Read what a session cost from the harness's transcripts (docs/process.md, Model policy).

    python3 -I tools/session_cost.py [--json | --line] SESSION.jsonl ...
    python3 -I tools/session_cost.py --list WORD [--projects-root DIR]

A session's transcript is a JSON-lines file; its subagents' transcripts sit beside it under
``<session>/subagents/``, each with a ``.meta.json`` that holds its agent type. The tool reads
two kinds of record and skips the rest: the harness's own cost record (``type`` ``cost-state``,
holding ``totalCostUSD``, ``hasUnknownModelCost`` and ``modelUsage``), and an assistant
record's ``message.id``, ``message.model`` and ``message.usage`` with ``isSidechain``. It prints
no message text, and it holds no price and no model's name: what it prints is what the
transcripts hold.

``hasUnknownModelCost`` is the harness's flag, a boolean, for a total that leaves out a model's
cost. Where the tool prints the harness's total it adds the words ``, a model's cost unknown``
after the total when the last cost record's flag is true, and prints nothing new when it is
false; the JSON carries the flag as ``unknown_model_cost`` (``null`` while the session runs).

Without a flag it prints a block for each session: its id, span and state; the harness's total
by model where there is one; the main chain's tokens by model; each subagent's tokens by model
with its agent type. ``--json`` prints the same as ``{"sessions": [...]}``. ``--line`` prints the
cost line itself, one line for all the sessions, to be copied into a description.

``--list WORD`` finds sessions: for each directory under the projects root (default
``~/.claude/projects``) whose name holds WORD, a line for each ``*.jsonl`` directly inside it,
with its path, its first and last timestamps and its state, tab-separated, and nothing of its
cost; a file it cannot read is listed as ``unreadable``, and so is a folder whose entries it
cannot read, as one row with the folder's path. A directory's name often begins with a dash, and
a WORD that does must be written ``--list=WORD``, since a lone ``--list -WORD`` reads as an
option. The listing reads each session's own file only, never its subagents' transcripts. Which
sessions belong to a piece of work is the caller's to say.

A session's state is read from where its last cost record stands. None: ``running``, and the
session has no total; the word names a session still going and equally one that ended without
writing a cost record, which the transcript cannot tell apart. A cost record and no main-chain
usage after it: ``ended``. A cost record and main-chain usage after it: ``resumed``; the total is
then the one at its last close, and the tokens since are given from the main chain's messages
whose last record follows the cost record, and from the subagents whose first record is later
than the last timestamp before it. Those two timestamps are compared as instants, not as text: a
stamp there is read as ISO 8601 (a trailing ``Z`` for ``+00:00``, any number of fractional
digits) and must carry a time zone, and one that does not parse or has no zone is an error naming
the session's file, the subagent where it is the subagent's stamp, and the stamp.

The main chain is the last ``usage`` of each ``message.id`` over the session's records whose
``isSidechain`` is false: one message's content blocks are separate records with the same id,
so summing every record would count a message once for each block. The sums of the main chain
and of a subagent (taken the same way over all the records of its file) are lower bounds: a
transcript can record fewer tokens for a model than the harness's total for it, a difference
whose cause is not established, and the harness's total holds them.

The cost line leaves out a model whose four token counts are all zero, in the main chain's text,
the since-then text and the subagents' text, by the zeros and never by the model's name (the
harness writes a placeholder model with zero usage on some records); when nothing is left the
main chain reads ``main chain none``, and the subagents' sum carries no tokens. The block and
the JSON keep every row. The line's subagents are summed by model across the subagents, the
models in the order of their names and joined as the main chain's are, so that a later costing
can price each model's tokens.

It fails loudly. A transcript with neither kind of record, a record of a kind the tool reads
that lacks a field it needs or holds something other than a number there, is an error that
names the file and, for a record, its line and the field: exit status 2 with the message on
stderr, never a row of zeros, because the layout is the harness's own and may change. So is a
line nested too deeply to read, a line the JSON decoder refuses for its limits (an integer of
more than 4300 digits on a Python that caps them), and a dollar value too large for a float. So
is a subagent's own transcript given as a session, a file with no cost record whose every
assistant record is a sidechain's (it would read as a running session of no main chain): the
message says to give its session's file. A file named twice among the sessions, however it is
spelled, is a usage error naming it, since it would print twice. Any other failure while reading
a session or printing it ends as the session's file and the error as Python words it, which for
an operating system error are its errno and message (``[Errno 2] No such file or directory:
'...'``) and for any other the error's type and its message, on stderr with status 2, never a
traceback, and nothing is printed to stdout unless every session has been read and rendered.
Only a line that is not JSON, or is JSON but not an object, is skipped, since a running
session's last line may be half written. A subagent's transcript that gives no assistant record,
that cannot be opened (a link to nothing, a directory, a file it may not read) or that fails
mid-read with an operating system error is left out of the subagents, whose sums are lower
bounds; a layout error in one is still an error. The session's own
file that cannot be opened is an error.

Stdlib only, Python 3.9 or later, so it runs under ``-I``.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator

COUNTS = {
    "input": "input_tokens",
    "output": "output_tokens",
    "cache_read": "cache_read_input_tokens",
    "cache_write": "cache_creation_input_tokens",
}
COST_FIELDS = {
    "input": "inputTokens",
    "output": "outputTokens",
    "cache_read": "cacheReadInputTokens",
    "cache_write": "cacheCreationInputTokens",
}


class LayoutError(Exception):
    """A transcript does not have the layout the tool reads; the message names the file."""


class _Usage(Exception):
    pass


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:
        raise _Usage(message)


def _fail(path: Path, line: int, what: str) -> Any:
    raise LayoutError(f"{path}: line {line}: {what}")


def _is_number(value: Any) -> bool:
    """An integer of any size, or a finite float; a boolean is neither."""
    if isinstance(value, bool):
        return False
    if isinstance(value, int):
        return True
    return isinstance(value, float) and math.isfinite(value)


def _records(path: Path) -> Iterator[Any]:
    """Yield (line number, record) for each line that is a JSON object; skip the rest."""
    with open(path, encoding="utf-8", errors="replace", newline="\n") as handle:
        for number, text in enumerate(handle, 1):
            try:
                record = json.loads(text)
            except RecursionError:
                _fail(path, number, "a line nested too deeply to read")
            except json.JSONDecodeError:
                continue  # not JSON at all: a half-written last line
            except ValueError as problem:  # valid JSON that the decoder refuses for a limit: never a skip
                _fail(path, number, f"a line the JSON decoder cannot read ({problem})")
            if isinstance(record, dict):
                yield number, record


def _assistant(path: Path, number: int, record: dict, own: bool) -> Any:
    """Validate an assistant record; return (message id, model, counts, is main chain)."""
    message = record.get("message")
    if not isinstance(message, dict):
        _fail(path, number, "an assistant record without a message")
    mid = message.get("id")
    if not isinstance(mid, str) or not mid:
        _fail(path, number, "an assistant record without message.id")
    model = message.get("model")
    if not isinstance(model, str) or not model:
        _fail(path, number, "an assistant record without message.model")
    side = record.get("isSidechain")
    if own and not isinstance(side, bool):
        _fail(path, number, "an assistant record without isSidechain as true or false")
    use = message.get("usage")
    if not isinstance(use, dict):
        _fail(path, number, "an assistant record whose message has no usage")
    counts = {}
    for key, field in COUNTS.items():
        value = use.get(field)
        if not isinstance(value, int) or isinstance(value, bool):
            _fail(path, number, f"usage lacks {field} as an integer")
        counts[key] = value
    return mid, model, counts, side is False


def _usd(path: Path, number: int, whose: str, value: Any) -> Any:
    """A dollar value is printed with two decimals, so it must be a number that converts to a float."""
    if not _is_number(value):
        _fail(path, number, f"cost-state record whose {whose} is not a number")
    try:
        float(value)
    except OverflowError:
        _fail(path, number, f"cost-state record whose {whose} is too large a number to print as dollars")
    return value


def _cost_record(path: Path, number: int, record: dict) -> Any:
    total = _usd(path, number, "totalCostUSD", record.get("totalCostUSD"))
    unknown = record.get("hasUnknownModelCost")
    if not isinstance(unknown, bool):
        _fail(path, number, "cost-state record without hasUnknownModelCost as true or false")
    models = record.get("modelUsage")
    if not isinstance(models, dict):
        _fail(path, number, "cost-state record without modelUsage")
    by_model = {}
    for model, entry in models.items():
        if not isinstance(entry, dict):
            _fail(path, number, f"cost-state record whose modelUsage for {model} is not an object")
        row = {}
        for key, field in COST_FIELDS.items():
            if not _is_number(entry.get(field)):
                _fail(path, number, f"cost-state record whose modelUsage for {model} lacks {field} as a number")
            row[key] = entry[field]
        row["usd"] = _usd(path, number, f"modelUsage for {model} costUSD", entry.get("costUSD"))
        by_model[model] = row
    return total, by_model, unknown


def _sums(entries: Any) -> dict:
    """Sum (model, counts) pairs by model, counting each pair as one message."""
    out: dict = {}
    for model, counts in entries:
        row = out.setdefault(model, {"messages": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write": 0})
        row["messages"] += 1
        for key in COUNTS:
            row[key] += counts[key]
    return {model: out[model] for model in sorted(out)}


def _scan(path: Path, own: bool) -> dict:
    """Read one transcript: its messages by id (the last record of each), its cost record, its stamps."""
    messages: dict = {}
    scan = {"messages": messages, "assistants": 0, "main": 0, "cost": None, "first": None, "last": None, "closed_at": None}
    for number, record in _records(path):
        if own and record.get("type") == "cost-state":
            total, by_model, unknown = _cost_record(path, number, record)
            scan["cost"] = (total, by_model, unknown, number)
            scan["closed_at"] = scan["last"]
        elif record.get("type") == "assistant":
            mid, model, counts, main = _assistant(path, number, record, own)
            scan["assistants"] += 1
            scan["main"] += main
            if main or not own:
                messages[mid] = (model, counts, number)
        stamp = record.get("timestamp")
        if isinstance(stamp, str) and stamp:
            if scan["first"] is None:
                scan["first"] = stamp
            scan["last"] = stamp
    return scan


def _agent_type(meta: Path) -> Any:
    try:
        with open(meta, encoding="utf-8", errors="replace") as handle:
            kind = json.load(handle).get("agentType")
    except (OSError, ValueError, AttributeError):
        return None
    return kind if isinstance(kind, str) else None


def _subagents(path: Path) -> list:
    folder = path.parent / path.stem / "subagents"
    agents = []
    try:
        files = sorted(folder.glob("*.jsonl")) if folder.is_dir() else []
    except OSError:
        files = []
    for file in files:
        try:
            scan = _scan(file, own=False)
        except OSError:
            continue  # a link to nothing, a directory, a file it may not read: left out, as the sums are lower bounds
        if not scan["assistants"]:
            continue
        models = _sums((model, counts) for model, counts, _ in scan["messages"].values())
        agents.append(
            {"agent": file.stem, "type": _agent_type(file.with_suffix(".meta.json")), "first": scan["first"], "models": models}
        )
    return agents


def read_session(path: Path, with_subagents: bool = True) -> dict:
    """Read one session's transcript and its subagents' (see the module docstring); the listing reads only the first.

    Whatever else goes wrong while reading it is raised as a LayoutError that names the session's file, and so is an
    OSError that names no file."""
    path = Path(path)
    try:
        return _read_session(path, with_subagents)
    except LayoutError:
        raise
    except OSError as problem:
        if problem.filename is not None:
            raise  # it names the file itself: not named twice
        raise LayoutError(f"{path}: {problem}") from problem
    except Exception as problem:
        raise LayoutError(f"{path}: {type(problem).__name__}: {problem}") from problem


def _read_session(path: Path, with_subagents: bool) -> dict:
    scan = _scan(path, own=True)
    if not scan["assistants"] and scan["cost"] is None:
        raise LayoutError(f"{path}: no assistant record and no cost-state record: not a session transcript this tool reads")
    if scan["assistants"] and not scan["main"] and scan["cost"] is None:
        raise LayoutError(
            f"{path}: every assistant record is a sidechain's: a subagent's transcript, not a session's; give its session's file"
        )
    messages = scan["messages"]
    main_chain = _sums((model, counts) for model, counts, _ in messages.values())
    state, total, by_model, since, closed_at, unknown = "running", None, {}, {}, None, None
    if scan["cost"] is not None:
        total, by_model, unknown, at = scan["cost"]
        closed_at = scan["closed_at"]
        since = _sums((model, counts) for model, counts, number in messages.values() if number > at)
        state = "resumed" if since else "ended"
    return {
        "id": path.stem,
        "path": str(path),
        "first": scan["first"],
        "last": scan["last"],
        "state": state,
        "total_usd": total,
        "unknown_model_cost": unknown,
        "by_model": by_model,
        "main_chain": main_chain,
        "since_total": since,
        "closed_at": closed_at,
        "subagents": _subagents(path) if with_subagents else [],
    }


def _number(value: int) -> str:
    return f"{value:,}"


def _tokens(row: dict) -> str:
    return (
        f"in {_number(row['input'])} out {_number(row['output'])} "
        f"cache read {_number(row['cache_read'])} cache write {_number(row['cache_write'])}"
    )


def _models_text(rows: dict, complete: bool) -> str:
    """The models' token sums joined by name; the cost line (not complete) leaves out a row whose four counts are all zero."""
    kept = {model: row for model, row in rows.items() if complete or any(row[key] for key in COUNTS)}
    return ", ".join(f"{model} {_tokens(row)}" for model, row in sorted(kept.items()))


def _chain_text(chain: dict, complete: bool = False) -> str:
    text = _models_text(chain, complete)
    return f"main chain {text}" if text else "main chain none"


def _agents_text(agents: list, complete: bool = False) -> str:
    total: dict = {}
    for agent in agents:
        for model, row in agent["models"].items():
            into = total.setdefault(model, dict.fromkeys(COUNTS, 0))
            for key in COUNTS:
                into[key] += row[key]
    text = f"subagents {len(agents)} recorded"
    models = _models_text(total, complete)
    return f"{text} at least {models}" if models else text


def _instant(session: dict, stamp: str, whose: str) -> datetime:
    """A stamp as a timezone-aware datetime; one that is not ISO 8601 with a zone is an error naming the session's file."""
    text = stamp[:-1] + "+00:00" if stamp.endswith("Z") else stamp
    # Python 3.9 reads a fraction of exactly three or six digits only
    text = re.sub(r"\.(\d+)", lambda found: "." + found.group(1)[:6].ljust(6, "0"), text, count=1)
    try:
        moment = datetime.fromisoformat(text)
    except ValueError:
        moment = None
    if moment is None or moment.tzinfo is None or moment.utcoffset() is None:
        raise LayoutError(f"{session['path']}: {whose} {stamp!r} is not an ISO 8601 timestamp with a time zone")
    return moment


def _since_close(session: dict) -> list:
    closed = session["closed_at"]
    if closed is None:
        return list(session["subagents"])
    close = _instant(session, closed, "the close's timestamp")
    later = []
    for agent in session["subagents"]:
        if agent["first"] is None:
            continue
        if _instant(session, agent["first"], f"subagent {agent['agent']}'s first timestamp") > close:
            later.append(agent)
    return later


def _by_model_text(session: dict) -> str:
    rows = sorted(session["by_model"].items(), key=lambda item: (-item[1]["usd"], item[0]))
    return ", ".join(f"{model} {row['usd']:.2f}" for model, row in rows)


def _unknown_mark(session: dict) -> str:
    """The words after a total the harness flags as leaving out a model's cost."""
    return ", a model's cost unknown" if session["unknown_model_cost"] else ""


def _total_text(session: dict, at_close: bool) -> str:
    text = f"{session['total_usd']:.2f} USD" + (" at its last close" if at_close else "") + _unknown_mark(session)
    models = _by_model_text(session)
    return f"{text} ({models})" if models else text


def _line_part(session: dict) -> str:
    """One session's part of the cost line."""
    head = session["id"][:8]
    if session["state"] == "ended":
        return f"{head} ended, {_total_text(session, False)}"
    if session["state"] == "resumed":
        return (
            f"{head} resumed, {_total_text(session, True)}, since then {_chain_text(session['since_total'])}, "
            f"{_agents_text(_since_close(session))}"
        )
    return f"{head} running, {_chain_text(session['main_chain'])}, {_agents_text(session['subagents'])}"


def cost_line(sessions: list[dict]) -> str:
    """The cost line for the sessions: what a PR's description copies."""
    return "Cost: " + "; ".join(_line_part(session) for session in sessions)


def _messages(row: dict) -> str:
    return f"{row['messages']} message" + ("" if row["messages"] == 1 else "s")


def _block(session: dict) -> str:
    lines = [f"{session['id']}  {session['first'] or '-'} to {session['last'] or '-'}  {session['state']}"]
    if session["state"] == "running":
        lines.append("  no total: the session is running")
    else:
        close = " at its last close" if session["state"] == "resumed" else ""
        lines.append(f"  {session['total_usd']:.2f} USD{close}{_unknown_mark(session)}")
        for model, row in sorted(session["by_model"].items(), key=lambda item: (-item[1]["usd"], item[0])):
            lines.append(f"    {model} {row['usd']:.2f} USD, {_tokens(row)}")
    lines.append("  main chain, whole session")
    for model, row in session["main_chain"].items():
        lines.append(f"    {model} {_tokens(row)} ({_messages(row)})")
    if not session["main_chain"]:
        lines.append("    none")
    lines.append("  subagents, lower bounds")
    for agent in session["subagents"]:
        lines.append(f"    {agent['agent']} ({agent['type'] or 'type unknown'}), first record {agent['first'] or '-'}")
        for model, row in agent["models"].items():
            lines.append(f"      {model} {_tokens(row)} ({_messages(row)})")
    if not session["subagents"]:
        lines.append("    none")
    if session["state"] == "resumed":
        lines.append("  since then")
        lines.append(f"    {_chain_text(session['since_total'], complete=True)}")
        lines.append(f"    {_agents_text(_since_close(session), complete=True)}")
    return "\n".join(lines)


def _render(sessions: list, render: Any) -> list:
    """Render each session and prove its text can be written to stdout; a failure names that session's file."""
    parts = []
    for session in sessions:
        try:
            text = render(session)
            text.encode(sys.stdout.encoding or "utf-8")
        except LayoutError:
            raise
        except Exception as problem:
            raise LayoutError(f"{session['path']}: {type(problem).__name__}: {problem}") from problem
        parts.append(text)
    return parts


def _json_text(session: dict) -> str:
    """The session as JSON; a resumed session's stamps are checked as the other outputs check them."""
    if session["state"] == "resumed":
        _since_close(session)
    return json.dumps(session, indent=2)


def _list(word: str, root: Path) -> int:
    if not root.is_dir():
        print(f"session_cost.py: no projects root at {root}", file=sys.stderr)
        return 2
    rows = []
    try:
        for folder in sorted(root.iterdir()):
            if folder.is_dir() and word in folder.name:
                try:
                    os.scandir(folder).close()  # pathlib's glob swallows an unreadable folder's error
                except OSError:
                    rows.append(("~", f"{folder}\t-\t-\tunreadable"))
                    continue
                for file in sorted(folder.glob("*.jsonl")):
                    try:
                        session = read_session(file, with_subagents=False)
                    except (LayoutError, OSError):
                        rows.append(("~", f"{file}\t-\t-\tunreadable"))
                        continue
                    stamps = f"{session['first'] or '-'}\t{session['last'] or '-'}"
                    rows.append((session["first"] or "~", f"{file}\t{stamps}\t{session['state']}"))
    except OSError as problem:
        print(f"session_cost.py: {problem}", file=sys.stderr)
        return 2
    for _, line in sorted(rows, key=lambda row: row[0]):
        print(line)
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(
        prog="session_cost.py",
        description="Read what a session cost from its transcript; prints no message text.",
    )
    shape = parser.add_mutually_exclusive_group()
    shape.add_argument("--json", action="store_true", help="print the sessions as JSON")
    shape.add_argument("--line", action="store_true", help="print the cost line")
    parser.add_argument(
        "--list",
        metavar="WORD",
        help="list the session files under directories whose name holds WORD; write --list=WORD when WORD begins with a dash",
    )
    parser.add_argument("--projects-root", metavar="DIR", help="the projects root for --list (default ~/.claude/projects)")
    parser.add_argument("sessions", nargs="*", metavar="SESSION.jsonl", help="transcripts to read")
    return parser


def _complain(text: str) -> None:
    """Write the tool's one-line error to stderr; a lone surrogate in it is written escaped, not raised."""
    safe = f"session_cost.py: {text}".encode("utf-8", "backslashreplace").decode("utf-8")
    print(safe, file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    try:
        args = parser.parse_args(argv)
        if args.list is not None:
            if args.sessions or args.json or args.line:
                parser.error("--list takes no session files and no output flag")
        elif args.projects_root is not None:
            parser.error("--projects-root is for --list")
        elif not args.sessions:
            parser.error("give at least one SESSION.jsonl, or --list WORD")
        given: set = set()
        for name in args.sessions:
            real = os.path.realpath(name)
            if real in given:
                parser.error(f"{name} given twice")
            given.add(real)
    except _Usage as problem:
        print(parser.format_usage(), end="", file=sys.stderr)
        print(f"session_cost.py: {problem}", file=sys.stderr)
        return 2
    try:
        if args.list is not None:
            root = Path(args.projects_root) if args.projects_root else Path.home() / ".claude" / "projects"
            return _list(args.list, root)
        sessions = [read_session(Path(name)) for name in args.sessions]
        if args.json:
            _render(sessions, _json_text)
            output = json.dumps({"sessions": sessions}, indent=2)
        elif args.line:
            output = "Cost: " + "; ".join(_render(sessions, _line_part))
        else:
            output = "\n\n".join(_render(sessions, _block))
        print(output)  # nothing is printed until every session has been read and rendered
    except (LayoutError, OSError) as problem:
        _complain(str(problem))
        return 2
    except Exception as problem:  # last resort: one line and status 2, never a traceback
        _complain(f"{type(problem).__name__}: {problem}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
