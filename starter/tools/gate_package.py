#!/usr/bin/env python3
"""Size a gate round's package and read the tool's allowance (docs/process.md, Adversarial review protocol).

    python3 -I tools/gate_package.py check FOCUS_FILE --base REF [--cwd DIR]
    python3 -I tools/gate_package.py allowance

``check`` runs before every round: tools/codex_gate.sh calls it and passes it the options of the
launch. It reads the focus text's section "Mandatory reads", where each list item opens with a
code span that names one thing the round opens:

    - `src/solver.py`             a file as committed at HEAD, or every file under a directory
    - `docs/design.md:120-260`    those lines of a file
    - `diff src/`                 the diff from the base to HEAD under a path

A path is read from the root of the repository; an absolute path is read from the disk. What
follows the code span is for the reviewer. An item that opens with anything else is refused, since
its size is not known, and so are an item that names a second committed path, which would go
unweighed, and a section with no item. A focus text that does not speak of mandatory reads is
weighed as the whole diff from the base.

The sizes are added up, in kilobytes of 1,000 bytes, and held to a cap. The gate's tool sends all
it has opened again at every step, so a large package spends its allowance several times over.
The cap is 240 KB unless GATE_READS_KB names another.

It then reads the allowance left, by asking the Codex CLI's own app server, which starts no review
and spends nothing. A package at the cap is taken to need 20 percent of the short window, unless
GATE_NEED_PERCENT names another share (0 turns this refusal off), and a smaller package its part
of that, never under 5. A window of a day or longer is refused only when under 3 percent is left.

Exit codes: 0, go on; 2, the package is refused, or an argument or a setting is wrong; 3, the
allowance cannot carry the round. An allowance that cannot be read (no CLI, no answer in 20
seconds) is said and refuses nothing. ``allowance`` prints the windows; 1 when they cannot be read.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import select
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

KB = 1000
READS_KB = 240
NEED_PERCENT = 20
LEAST_NEED = 5
LONG_WINDOW_MINUTES = 24 * 60
LONG_WINDOW_LEAST = 3
ANSWER_SECONDS = 20
READS_HEADING = "Mandatory reads"
HEADING = re.compile(r"\s*(#{1,6})\s+(.*?)\s*#*\s*")
ITEM = re.compile(r"\s*(?:[-*+]|\d+[.)])\s+(.*)")
FENCE = re.compile(r"\s*(?:`{3,}|~{3,})")
CODE_SPAN = re.compile(r"`([^`]+)`")
LINES = re.compile(r"(.+):(\d+)-(\d+)")


class Refused(Exception):
    """The package, an argument or a setting is wrong: exit 2."""


class Unread(Exception):
    """The allowance could not be read; it is said and refuses nothing."""


def setting(name: str, default: int) -> int:
    """A whole number of zero or more from the environment, or the default."""
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    if not raw.isdigit():
        raise Refused(f"{name} is '{raw}', not a whole number")
    return int(raw)


def git(root: Path, *args: str) -> bytes:
    """What git prints in the repository, or Refused with its complaint."""
    done = subprocess.run(
        ["git", "-C", str(root), *args], capture_output=True, check=False
    )
    if done.returncode != 0:
        said = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise Refused(said[0] if said else f"git {args[0]} failed")
    return done.stdout


def listed_reads(focus: str) -> list[tuple[str, list[str]]] | None:
    """The span that opens each item of the reads section, with the item's other spans.

    None where the focus text has no such section. A deeper heading stays inside it, and the
    lines after an item, up to the next one or a heading, are the item's.
    """
    reads: list[tuple[str, list[str]]] = []
    depth, found, fenced = 0, False, False
    for line in focus.splitlines():
        if FENCE.match(line):
            if depth:
                raise Refused(f"a code fence under '{READS_HEADING}': list the reads as items")
            fenced = not fenced
        if fenced:
            continue
        heading = HEADING.fullmatch(line)
        if heading:
            level = len(heading.group(1))
            if heading.group(2).casefold() == READS_HEADING.casefold():
                depth, found = level, True
            elif level <= depth:
                depth = 0
            continue
        if not depth:
            continue
        item = ITEM.fullmatch(line)
        if item:
            span = CODE_SPAN.match(item.group(1))
            if not span:
                raise Refused(
                    f"a read with no size: '{line.strip()}'; open the item with a path, "
                    "a path and its lines, or 'diff' and a path, in a code span"
                )
            reads.append((span.group(1).strip(), []))
            line = item.group(1)[span.end() :]
        if reads:
            reads[-1][1].extend(CODE_SPAN.findall(line))
    if found and not reads:
        raise Refused(f"the section '{READS_HEADING}' lists nothing")
    if not found and READS_HEADING.casefold() in " ".join(focus.casefold().split()):
        raise Refused(f"'{READS_HEADING}' is named and is no heading of its own")
    return reads if found else None


def committed(root: Path, path: str) -> list[tuple[str, int]]:
    """Each file at HEAD that a path names, itself or under it, with its size."""
    found = []
    for entry in git(root, "ls-tree", "-r", "-l", "-z", "HEAD", "--", path).split(b"\0"):
        head, _, name = entry.partition(b"\t")
        fields = head.split()
        if len(fields) == 4 and fields[3].isdigit():
            found.append((name.decode("utf-8", "replace"), int(fields[3])))
    return found


def read_size(root: Path, base: str, read: str) -> int:
    """The bytes one listed read opens."""
    if read.startswith("diff "):
        size = len(git(root, "diff", f"{base}...HEAD", "--", read[5:].strip()))
        if not size:
            raise Refused(f"'{read}': nothing changed there from {base} to HEAD")
        return size
    lines = LINES.fullmatch(read)
    path = lines.group(1) if lines else read
    if os.path.isabs(path):
        if not os.path.isfile(path):
            raise Refused(f"'{read}': no such file")
        whole = Path(path).read_bytes()
    else:
        files = committed(root, path)
        if not files:
            raise Refused(f"'{read}': nothing committed there at HEAD")
        if not lines:
            return sum(size for _, size in files)
        if len(files) != 1:
            raise Refused(f"'{read}': lines of a directory")
        whole = git(root, "show", f"HEAD:{files[0][0]}")
    if not lines:
        return len(whole)
    first, last = int(lines.group(2)), int(lines.group(3))
    rows = whole.splitlines(keepends=True)
    if not 1 <= first <= last <= len(rows):
        raise Refused(f"'{read}': the file has {len(rows)} lines")
    return sum(len(row) for row in rows[first - 1 : last])


def names_a_file(root: Path, span: str) -> bool:
    """Tell whether a code span beside a read names a file too, which would go unweighed."""
    path = span.strip()
    if path.startswith("diff "):  # a read, whatever the path: it may be gone at HEAD
        return True
    first = path.split()[0] if path else ""  # `a.md §3`, `a.md:120` and `a.md#top` name a.md
    for named in (path, first, first.split("#")[0], first.rsplit(":", 1)[0]):
        lines = LINES.fullmatch(named)
        named = lines.group(1) if lines else named
        if os.path.isabs(named):
            if os.path.isfile(named):
                return True
            continue
        try:
            if named and committed(root, named):
                return True
        except Refused:  # no path git can read, so a word of the description
            continue
    return False


def package(root: Path, base: str, focus: str) -> list[tuple[str, int]]:
    """Each read with its size; with no reads section, the whole diff from the base."""
    try:
        git(root, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}")
    except Refused as problem:
        raise Refused(f"git knows no commit '{base}' to take as the base") from problem
    listed = listed_reads(focus)
    if listed is None:
        return [("the whole diff", len(git(root, "diff", f"{base}...HEAD")))]
    for read, others in listed:
        for other in others:
            if names_a_file(root, other):
                raise Refused(f"'{read}' names '{other}' too: give it an item of its own")
    return [(read, read_size(root, base, read)) for read, _ in listed]


def kilobytes(size: int) -> str:
    """A size as the messages print it."""
    return f"{size / KB:.0f} KB" if size >= 10 * KB else f"{size / KB:.1f} KB"


def lines_until(stream: int, deadline: float) -> Iterator[bytes]:
    """The lines a file descriptor gives, or Unread at its end or at the deadline."""
    rest = b""
    while True:
        left = deadline - time.monotonic()
        if left <= 0 or not select.select([stream], [], [], left)[0]:
            raise Unread(f"the CLI gave no answer in {ANSWER_SECONDS} seconds")
        chunk = os.read(stream, 65536)
        if not chunk:
            raise Unread("the CLI gave no answer")
        *whole, rest = (rest + chunk).split(b"\n")
        yield from whole


def ask_app_server(program: str) -> dict:
    """The CLI's answer to its rate-limits request, over its JSON-lines protocol.

    The server runs in a process group of its own, which is killed on every way out: the CLI may
    be a wrapper whose child holds the pipe open, and killing the wrapper alone would leave it. A
    signal that would end the check meanwhile raises nothing: it is kept, it ends the group, and
    the check leaves by the same way out, with the signal's exit code.
    """
    held: list[int] = []
    started: list[subprocess.Popen] = []

    def leave(signum: int, _frame: object) -> None:
        held.append(signum)  # never an exception: the cleanup below is the one way out
        for server in started:
            try:
                os.killpg(server.pid, signal.SIGKILL)  # the exchange then meets the end of its pipe
            except OSError:
                pass

    ends = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    before = {each: signal.signal(each, leave) for each in ends}
    try:
        server = subprocess.Popen(
            [program, "app-server"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
            start_new_session=True,
        )
        try:
            started.append(server)
            if not held:
                return exchange(server)
        finally:
            started.clear()
            end_group(server)
    finally:
        for each, handler in before.items():
            signal.signal(each, handler)
        if held:
            raise SystemExit(128 + held[0])
    raise Unread("the check was told to end")


def end_group(server: subprocess.Popen) -> None:
    """Kill the server's process group and close its pipes."""
    try:
        os.killpg(server.pid, signal.SIGKILL)
    except OSError:
        server.kill()  # no group of its own to end: the server alone, so that the wait returns
    server.wait()
    server.stdin.close()
    server.stdout.close()


def exchange(server: subprocess.Popen) -> dict:
    """The one exchange the check makes, or Unread."""
    client = {"name": "gate_package", "title": "gate package", "version": "1"}
    first = {"id": 1, "method": "initialize", "params": {"clientInfo": client}}
    then = [{"method": "initialized"}, {"id": 2, "method": "account/rateLimits/read"}]
    try:
        server.stdin.write(json.dumps(first).encode() + b"\n")
        deadline = time.monotonic() + ANSWER_SECONDS
        for line in lines_until(server.stdout.fileno(), deadline):
            answer = json.loads(line)
            if answer.get("id") not in (1, 2):
                continue
            if not isinstance(answer.get("result"), dict):
                raise Unread("the CLI answered with an error")
            if answer["id"] == 2:
                return answer["result"]
            if not then:  # each request goes out once, so that no write can fill the pipe
                raise Unread("the CLI answered the same request twice")
            while then:
                server.stdin.write(json.dumps(then.pop(0)).encode() + b"\n")
        raise Unread("the CLI gave no answer")
    except (OSError, ValueError, AttributeError) as problem:
        raise Unread(f"the CLI's answer was not read: {problem}") from problem


def number(value: object) -> float | None:
    """A finite number as it stands, and None for anything else."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return value if math.isfinite(value) else None


def windows() -> list[tuple[int, float, float | None]]:
    """The allowance's windows, shortest first: minutes, percent used, reset time."""
    program = shutil.which("codex")
    if program is None:
        raise Unread("no codex on the PATH")
    try:
        limits = ask_app_server(program).get("rateLimits")
    except OSError as problem:
        raise Unread(str(problem)) from problem
    found = []
    for name in ("primary", "secondary"):
        window = limits.get(name) if isinstance(limits, dict) else None
        if not isinstance(window, dict):
            continue
        used, minutes = number(window.get("usedPercent")), number(window.get("windowDurationMins"))
        if used is not None and minutes is not None:
            found.append((int(minutes), used, number(window.get("resetsAt"))))
    if not found:
        raise Unread("the CLI's answer holds no window")
    return sorted(found, key=lambda window: window[0])


def window_text(window: tuple[int, float, float | None]) -> str:
    """One window in words: its length, its use and its reset in local time."""
    minutes, used, resets = window
    hours = minutes / 60
    length = f"{hours / 24:g}-day" if hours >= 24 else f"{hours:g}-hour"
    when = ""
    if resets is not None:
        try:
            when = f", resets {datetime.fromtimestamp(resets):%Y-%m-%d %H:%M}"
        except (OSError, OverflowError, ValueError):
            when = ", its reset time not read"
    return f"{length} window {used:g}% used{when}"


def short_of(
    found: list[tuple[int, float, float | None]], need: int
) -> list[tuple[int, float, float | None]]:
    """The windows that cannot carry a round that needs this share of the short one."""
    return [
        window
        for window in found
        if 100 - window[1]
        < (LONG_WINDOW_LEAST if window[0] >= LONG_WINDOW_MINUTES else need)
    ]


def say(text: str) -> None:
    """A line on stderr, where the launcher writes too."""
    print(f"gate_package: {text}", file=sys.stderr)


def check(focus_file: str, base: str, cwd: str) -> int:
    """Hold a round's package to the cap and the allowance to the package."""
    cap = setting("GATE_READS_KB", READS_KB) * KB
    share = setting("GATE_NEED_PERCENT", NEED_PERCENT)
    try:
        focus = Path(focus_file).read_text(encoding="utf-8")
    except (OSError, ValueError) as problem:
        raise Refused(f"cannot read the focus file: {problem}") from problem
    top = git(Path(cwd), "rev-parse", "--show-toplevel").decode("utf-8", "replace")
    reads = package(Path(top.rstrip("\n")), base, focus)
    total = sum(size for _, size in reads)
    say(f"the package is {kilobytes(total)} of a cap of {kilobytes(cap)}")
    if total > cap:
        for read, size in sorted(reads, key=lambda each: -each[1])[:8]:
            say(f"  {kilobytes(size)}  {read}")
        raise Refused(
            f"over the cap: list under '{READS_HEADING}' what carries the most risk, "
            "and give the rest to the gate's stand-in in the same round"
        )
    need = max(LEAST_NEED, math.ceil(share * total / cap) if cap else 0)
    try:
        found = windows()
    except Unread as problem:
        say(f"the allowance was not read: {problem}")
        return 0
    say("; ".join(window_text(window) for window in found))
    short = short_of(found, need) if share else []
    for window in short:
        say(f"too little is left for this round: {window_text(window)}")
    return 3 if short else 0


def main(argv: list[str] | None = None) -> int:
    """Run the command line and return its exit code."""
    parser = argparse.ArgumentParser(
        prog="gate_package.py",
        description="Size a gate round's package and read the tool's allowance.",
        allow_abbrev=False,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    checked = commands.add_parser("check", help="before a round", allow_abbrev=False)
    checked.add_argument("focus_file")
    checked.add_argument("--base", required=True)
    checked.add_argument("--cwd", default=".")
    commands.add_parser("allowance", help="print the windows")
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            return check(args.focus_file, args.base, args.cwd)
        print("; ".join(window_text(window) for window in windows()))
        return 0
    except Refused as problem:
        say(str(problem))
        return 2
    except Unread as problem:
        say(f"the allowance was not read: {problem}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
