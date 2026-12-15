"""The gate's package check: what a listed read weighs, the cap, the allowance, and the launcher that runs it.

Everything runs in a scratch repository with stand-ins for `codex` and `node` first on the PATH, so no test reaches the
network, a real CLI or a real allowance.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from tools import gate_package as gp

TOOLS = Path(__file__).resolve().parents[2] / "tools"
HEADING = "## Mandatory reads"

# The stand-in CLI answers only the exchange the real one needs: `app-server`, then `initialize`, the
# `initialized` notification and the rate-limits request, in that order. Anything else gets no answer.
CODEX = """#!{python}
import json, sys
answers = json.loads({answers!r})
wanted = ["initialize", "initialized", "account/rateLimits/read"]
if sys.argv[1:] != ["app-server"]:
    sys.exit(1)
for line in sys.stdin:
    request = json.loads(line)
    if not wanted or request.get("method") != wanted.pop(0):
        sys.exit(1)
    key = str(request.get("id"))
    if key in answers:
        print(answers[key], flush=True)
"""


def clean_env() -> dict[str, str]:
    """The environment without git's own variables and the check's settings."""
    return {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("GIT_", "GATE_"))
    }


def git(root: Path, *args: str) -> None:
    """Run git in the scratch repository, with no configuration of the host's."""
    env = {
        **clean_env(),
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_SYSTEM": os.devnull,
    }
    who = ["-c", "user.name=t", "-c", "user.email=t"]
    subprocess.run(
        ["git", *who, "-C", str(root), *args], env=env, check=True, capture_output=True
    )


def limits(short: float, week: float) -> dict[str, str]:
    """What the stand-in CLI answers: the two windows at these percentages."""
    windows = {
        "primary": {
            "usedPercent": short,
            "windowDurationMins": 300,
            "resetsAt": 1800000000,
        },
        "secondary": {
            "usedPercent": week,
            "windowDurationMins": 10080,
            "resetsAt": None,
        },
    }
    return {
        "1": json.dumps({"id": 1, "result": {}}),
        "2": json.dumps({"id": 2, "result": {"rateLimits": windows}}),
    }


class World:
    """A scratch repository with the two tools, and stand-ins on the PATH."""

    def __init__(self, tmp_path: Path) -> None:
        self.root = tmp_path / "repo"
        self.bin = tmp_path / "bin"
        self.record = tmp_path / "record"
        self.plugin = tmp_path / "plugin"
        self.focus = tmp_path / "focus.md"
        for folder in (
            self.root / "tools",
            self.root / "src",
            self.bin,
            self.plugin / "scripts",
        ):
            folder.mkdir(parents=True)
        (self.plugin / "scripts" / "codex-companion.mjs").write_text(
            "", encoding="utf-8"
        )
        for tool in ("codex_gate.sh", "gate_package.py"):
            shutil.copy2(TOOLS / tool, self.root / "tools" / tool)
        self.program("node", '#!/bin/bash\nprintf "%s\\n" "$@" > "$GATE_RECORD"\n')
        (self.root / "src" / "a.py").write_text("x = 1\n" * 100, encoding="utf-8")
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "base")
        git(self.root, "switch", "-q", "-c", "work")
        (self.root / "src" / "b.py").write_text("y = 22\n" * 1000, encoding="utf-8")
        git(self.root, "add", ".")
        git(self.root, "commit", "-q", "-m", "work")

    def program(self, name: str, text: str) -> None:
        """Put an executable stand-in first on the PATH."""
        path = self.bin / name
        path.write_text(text, encoding="utf-8")
        path.chmod(0o755)

    def codex(self, answers: dict[str, str]) -> None:
        """A stand-in CLI that gives these answers, by the request's id."""
        self.program(
            "codex", CODEX.format(python=sys.executable, answers=json.dumps(answers))
        )

    def reads(self, *bullets: str) -> None:
        """A focus text that lists these reads."""
        listed = "\n".join(f"- {bullet}" for bullet in bullets)
        self.focus.write_text(
            f"# Gate\n\n{HEADING}\n\n{listed}\n\n## Questions\n\n- `src/none.py` is no read\n",
            encoding="utf-8",
        )

    def run(self, *command: str, **settings: str) -> subprocess.CompletedProcess[str]:
        """Run a command from the repository's root with the stand-ins on the PATH."""
        env = {
            **clean_env(),
            "CODEX_PLUGIN": str(self.plugin),
            "GATE_RECORD": str(self.record),
            "PATH": f"{self.bin}{os.pathsep}/usr/bin{os.pathsep}/bin",
            **settings,
        }
        return subprocess.run(
            command,
            cwd=self.root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def check(
        self, *args: str, base: str = "main", **settings: str
    ) -> subprocess.CompletedProcess[str]:
        """Run the check on the focus file."""
        tool = [sys.executable, "-I", "tools/gate_package.py", "check", str(self.focus)]
        return self.run(*tool, "--base", base, *args, **settings)

    def gate(self, **settings: str) -> subprocess.CompletedProcess[str]:
        """Run the launcher on the focus file."""
        return self.launch("--base", "main", **settings)

    def launch(self, *options: str, **settings: str) -> subprocess.CompletedProcess[str]:
        """Run the launcher on the focus file with these options."""
        return self.run("tools/codex_gate.sh", str(self.focus), *options, **settings)


def gone(pid: int) -> bool:
    """Tell whether no process has this id."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    return False


def wait_for(done: Callable[[], object], seconds: float = 10) -> bool:
    """Wait until something holds, and tell whether it came to."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if done():
            return True
        time.sleep(0.05)
    return False


@pytest.fixture
def world(tmp_path: Path) -> World:
    """The scratch repository, its CLI with nearly all its allowance left."""
    made = World(tmp_path)
    made.codex(limits(5, 40))
    return made


@pytest.mark.parametrize(
    ("bullets", "size"),
    [
        (["`src/a.py`, all of it"], "0.6 KB"),
        (["`src/b.py`"], "7.0 KB"),
        (["`src/`"], "7.6 KB"),
        (["`src/b.py:1-100`: the first lines"], "0.7 KB"),
        (["`src/a.py`", "`src/b.py:901-1000`"], "1.3 KB"),
    ],
)
def test_each_kind_of_read_weighs_what_the_round_opens(
    world: World, bullets: list[str], size: str
) -> None:
    """A file, a directory, some lines, and their sum; a bullet under another heading is no read."""
    world.reads(*bullets)
    done = world.check()
    assert done.returncode == 0, done.stderr
    assert f"the package is {size} of a cap of 240 KB" in done.stderr


def test_a_diff_and_a_focus_with_no_list_weigh_the_diff(world: World) -> None:
    """`diff` weighs what changed under its path; with no list the whole diff is the package."""
    world.reads("`diff src/`")
    listed = world.check()
    world.focus.write_text("Review the branch.\n", encoding="utf-8")
    whole = world.check()
    sizes = [done.stderr.splitlines()[0] for done in (listed, whole)]
    assert listed.returncode == whole.returncode == 0
    assert sizes[0] == sizes[1] and "the package is 8." in sizes[0], sizes


def test_a_diff_is_the_branch_s_own(world: World) -> None:
    """What the base gained since the branch left it is no part of the diff, as it is none of the review's."""
    git(world.root, "switch", "-q", "main")
    (world.root / "src" / "c.py").write_text("z = 333\n" * 5000, encoding="utf-8")
    git(world.root, "add", "src/c.py")
    git(world.root, "commit", "-q", "-m", "later")
    git(world.root, "switch", "-q", "work")
    world.reads("`diff src/`")
    assert "the package is 8." in world.check().stderr


def test_lines_are_read_from_the_commit(world: World) -> None:
    """A range is measured at HEAD, whatever the checkout's copy holds by now."""
    (world.root / "src" / "b.py").write_text("y\n" * 1000, encoding="utf-8")
    world.reads("`src/b.py:1-100`")
    assert "the package is 0.7 KB" in world.check().stderr


def test_the_package_is_weighed_where_the_round_runs(world: World, tmp_path: Path) -> None:
    """With `--cwd` the other checkout's files count, and the companion is sent there too."""
    other = tmp_path / "other"
    shutil.copytree(world.root, other)
    (other / "src" / "a.py").write_text("x = 1\n" * 500, encoding="utf-8")
    git(other, "commit", "-q", "-a", "-m", "more")
    world.reads("`src/a.py`")
    done = world.launch("--base", "main", "--cwd", str(other))
    assert done.returncode == 0 and "the package is 3.0 KB" in done.stderr, done.stderr
    assert str(other) in world.record.read_text(encoding="utf-8")


def test_only_committed_text_is_weighed(world: World) -> None:
    """An uncommitted change to a listed file does not count, since a gate reads committed history only."""
    (world.root / "src" / "a.py").write_text("x = 1\n" * 90000, encoding="utf-8")
    world.reads("`src/a.py`")
    assert "the package is 0.6 KB" in world.check().stderr


def test_an_absolute_path_is_read_from_the_disk(world: World, tmp_path: Path) -> None:
    """A document named by its absolute path is weighed as it stands, and its lines from the first to the last named."""
    doc = tmp_path / "doc.md"
    doc.write_text("\n".join("z" * size for size in (999, 1999, 3999)), encoding="utf-8")
    for named, size in (("", "7.0"), (":1-1", "1.0"), (":2-3", "6.0"), (":1-2", "3.0")):
        world.reads(f"`{doc}{named}`")
        assert f"the package is {size} KB" in world.check().stderr, named


@pytest.mark.parametrize(
    ("bullet", "said"),
    [
        ("the design's decisions", "a read with no size"),
        ("`src/none.py`", "nothing committed there"),
        ("`src/a.py:90-101`", "the file has 100 lines"),
        ("`src/a.py:0-5`", "the file has 100 lines"),
        ("`src/:1-5`", "lines of a directory"),
        ("`diff src/a.py`", "nothing changed there"),
        ("`/none/such.md`", "no such file"),
        ("`src/a.py` and `src/b.py`", "names 'src/b.py' too"),
        ("`src/a.py`, then\n  `src/b.py:1-9`", "names 'src/b.py:1-9' too"),
        ("`src/a.py` with `src/b.py:120`", "names 'src/b.py:120' too"),
        ("`src/a.py` with `src/b.py#top`", "names 'src/b.py#top' too"),
        ("`src/a.py` with `src/b.py §2`", "names 'src/b.py §2' too"),
    ],
)
def test_a_read_that_cannot_be_weighed_is_refused(
    world: World, bullet: str, said: str
) -> None:
    """Each malformed or empty read stops the check with its reason."""
    world.reads("`src/a.py`", bullet)
    done = world.check()
    assert done.returncode == 2 and said in done.stderr, done.stderr


def test_every_form_of_list_item_is_weighed(world: World) -> None:
    """Each marker, indentation and depth of heading counts: an item the check passed over would go unweighed."""
    items = ["- `src/a.py`", "* `src/a.py`", "+ `src/a.py`", "1. `src/a.py`"]
    items += ["2) `src/a.py`", "  -\t`src/a.py`", "### Code", "- `src/a.py`"]
    text = "\n".join(["# Gate", "## mandatory reads ##", "", "What to open:", *items])
    world.focus.write_text(f"{text}\n## Questions\n- `src/b.py`\n", encoding="utf-8")
    done = world.check()
    assert "the package is 4.2 KB" in done.stderr, done.stderr  # seven items of 600 bytes


@pytest.mark.parametrize(
    ("text", "said"),
    [
        ("  ## Mandatory reads\n- `src/a.py`\n  ## Questions\n- is it so?\n", "is 0.6 KB"),
        ("Mandatory reads\n---\n- `src/b.py`\n", "is no heading of its own"),
        ("**Mandatory\nreads:** `src/b.py`\n", "is no heading of its own"),
        ("## Mandatory reads\n- `src/a.py`\n```\n  ## Q\n```\n- `src/b.py`\n", "a code fence under"),
        ("```\n## Mandatory reads\n- `src/b.py`\n```\n", "is no heading of its own"),
    ],
)
def test_a_reads_section_is_never_taken_for_none(
    world: World, text: str, said: str
) -> None:
    """An indented heading counts, and a list under anything else is refused, not weighed as the diff."""
    world.focus.write_text(text, encoding="utf-8")
    done = world.check()
    assert said in done.stderr and done.returncode == (0 if "KB" in said else 2)


def test_the_stand_ins_part_under_its_own_heading_is_not_weighed(world: World) -> None:
    """A split round's focus lists the stand-in's reads under their own heading: the tool's package leaves them out."""
    world.focus.write_text(
        f"{HEADING}\n\n- `src/a.py`\n\n## The stand-in's part\n\n- `src/b.py`\n\n## Questions\n\n1. Is it so?\n",
        encoding="utf-8",
    )
    done = world.check()
    assert done.returncode == 0 and "the package is 0.6 KB" in done.stderr, done.stderr


def test_a_second_diff_is_refused_though_its_path_is_gone(world: World) -> None:
    """The diff of a deleted path opens what it deleted, and HEAD does not hold it."""
    git(world.root, "rm", "-q", "src/a.py")
    git(world.root, "commit", "-q", "-m", "gone")
    world.reads("`src/b.py` and `diff src/a.py`")
    done = world.check()
    assert done.returncode == 2 and "names 'diff src/a.py' too" in done.stderr


def test_a_word_in_a_code_span_is_no_second_read(world: World) -> None:
    """Only a span that names a committed file is taken for one: a function's name is the reviewer's."""
    world.reads("`src/a.py`, its `solve()` and the option `--fast`")
    assert world.check().returncode == 0


def test_a_reads_section_with_no_item_is_refused(world: World) -> None:
    """Prose under the heading is not weighed as the whole diff: it may name what the diff does not hold."""
    world.focus.write_text(f"{HEADING}\n\nThe design, whole.\n", encoding="utf-8")
    done = world.check()
    assert done.returncode == 2 and "lists nothing" in done.stderr


def test_a_base_git_does_not_know_is_refused(world: World) -> None:
    """A wrong base stops the check, whatever else the list names."""
    world.reads("`src/a.py`")
    done = world.check(base="no-such-ref")
    assert done.returncode == 2 and "no commit 'no-such-ref'" in done.stderr


def test_over_the_cap_the_largest_reads_are_named(world: World) -> None:
    """Over the cap the check refuses, the largest read first, and says where the rest goes."""
    world.reads("`src/a.py`", "`src/b.py`")
    done = world.check(GATE_READS_KB="7")
    assert done.returncode == 2
    lines = done.stderr.splitlines()
    assert [line.split()[-1] for line in lines[1:3]] == ["src/b.py", "src/a.py"], lines
    assert "stand-in in the same round" in lines[-1]
    assert world.check(GATE_READS_KB="8").returncode == 0


def test_a_setting_that_is_no_number_is_refused(world: World) -> None:
    """A wrong setting stops the check instead of falling back to the default."""
    world.reads("`src/a.py`")
    done = world.check(GATE_READS_KB="lots")
    assert done.returncode == 2 and "GATE_READS_KB is 'lots'" in done.stderr


@pytest.mark.parametrize(
    ("short", "week", "cap", "code"),
    [
        (81, 40, "8", 0),  # 7.6 of 8 KB at 20 percent needs 19, and 19 is left
        (82, 40, "8", 3),
        (82, 40, "240", 0),  # a small package needs the least, 5
        (95, 40, "240", 0),
        (96, 40, "240", 3),
        (5, 97, "240", 0),  # the long window is refused only when nearly spent
        (5, 98, "240", 3),
    ],
)
def test_the_allowance_is_held_to_the_package(
    world: World, short: float, week: float, cap: str, code: int
) -> None:
    """The short window must hold the package's share; the long one only its last few percent."""
    world.codex(limits(short, week))
    world.reads("`src/`")
    done = world.check(GATE_READS_KB=cap)
    assert done.returncode == code, done.stderr
    assert f"5-hour window {short}% used, resets 2027-01-15" in done.stderr
    assert f"7-day window {week}% used" in done.stderr
    assert ("too little is left" in done.stderr) is (code == 3)
    assert world.check(GATE_READS_KB=cap, GATE_NEED_PERCENT="0").returncode == 0


def test_a_share_of_its_own_is_rounded_up(world: World) -> None:
    """7.6 of 8 KB at 35 percent needs 33.25: 34 left carries it and 33 does not."""
    world.reads("`src/`")
    for used, code in ((66, 0), (67, 3)):
        world.codex(limits(used, 40))
        done = world.check(GATE_READS_KB="8", GATE_NEED_PERCENT="35")
        assert done.returncode == code, done.stderr


def test_a_reset_time_that_is_no_time_leaves_the_reading(world: World) -> None:
    """A window nearly spent refuses the round though its reset time cannot be read."""
    answers = limits(99, 40)
    answers["2"] = answers["2"].replace("1800000000", "1800000000000000")
    world.codex(answers)
    world.reads("`src/a.py`")
    done = world.check()
    assert done.returncode == 3 and "reset time not read" in done.stderr, done.stderr


def test_a_wrapper_whose_child_holds_the_pipe_is_ended(
    world: World, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The deadline holds though a child of the CLI keeps its output open, and the child is ended with it."""
    pid = tmp_path / "pid"
    world.program("codex", f'#!/bin/bash\nsleep 60 &\necho $! > "{pid}"\nwait\n')
    monkeypatch.setattr(gp, "ANSWER_SECONDS", 1)
    started = time.monotonic()
    with pytest.raises(gp.Unread, match="no answer in 1 seconds"):
        gp.ask_app_server(str(world.bin / "codex"))
    assert time.monotonic() - started < 10
    assert wait_for(lambda: gone(int(pid.read_text(encoding="utf-8"))))


def test_a_signal_that_ends_the_check_ends_the_cli(world: World, tmp_path: Path) -> None:
    """A session that cancels the launch leaves no server behind, the CLI's child included."""
    pid = tmp_path / "pid"
    world.program("codex", f'#!/bin/bash\nsleep 60 &\necho $! > "{pid}"\nwait\n')
    path = f"{world.bin}{os.pathsep}/usr/bin{os.pathsep}/bin"
    tool = [sys.executable, "-I", str(world.root / "tools" / "gate_package.py")]
    check = subprocess.Popen(
        [*tool, "allowance"], env={**clean_env(), "PATH": path}, stderr=subprocess.PIPE
    )
    assert wait_for(lambda: pid.exists() and pid.read_text(encoding="utf-8").strip())
    check.terminate()
    check.communicate(timeout=10)
    assert check.returncode == 143
    assert wait_for(lambda: gone(int(pid.read_text(encoding="utf-8"))))


def test_a_signal_while_the_cli_starts_is_kept_until_it_can_be_ended(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The instant between the server's start and its cleanup is no gap: the signal waits, and then ends both."""
    world.program("codex", "#!/bin/bash\nexec sleep 60\n")
    started: list[int] = []
    start = subprocess.Popen

    def start_and_signal(*args: object, **options: object) -> subprocess.Popen:
        server = start(*args, **options)
        started.append(server.pid)
        os.kill(os.getpid(), signal.SIGTERM)
        return server

    monkeypatch.setattr(gp.subprocess, "Popen", start_and_signal)
    handler = signal.getsignal(signal.SIGTERM)
    with pytest.raises(SystemExit) as ended:
        gp.ask_app_server(str(world.bin / "codex"))
    assert ended.value.code == 143 and gone(started[0])
    assert signal.getsignal(signal.SIGTERM) is handler


def test_a_cli_that_repeats_itself_does_not_hold_the_check(world: World) -> None:
    """Each request goes out once: a CLI that answers the first for ever and reads nothing is left."""
    world.program("codex", "#!/bin/bash\nyes '{\"id\": 1, \"result\": {}}'\n")
    started = time.monotonic()
    with pytest.raises(gp.Unread, match="twice"):
        gp.ask_app_server(str(world.bin / "codex"))
    assert time.monotonic() - started < 10


@pytest.mark.parametrize(
    "answers",
    [
        {},
        {"1": "not json"},
        {"1": '{"id": 1, "error": {"message": "no"}}'},
        {"1": '{"id": 1, "result": {}}', "2": '{"id": 2, "error": {}}'},
        {"1": '{"id": 1, "result": {}}', "2": '{"id": 2, "result": {}}'},
        {
            "1": '{"id": 1, "result": {}}',
            "2": '{"id": 2, "result": {"rateLimits": {"primary": null}}}',
        },
        {"1": "[]"},
    ],
)
def test_an_allowance_that_cannot_be_read_refuses_nothing(
    world: World, answers: dict[str, str]
) -> None:
    """Whatever the CLI answers, a round is refused only on an allowance that was read."""
    world.program(
        "codex",
        CODEX.format(python=sys.executable, answers=json.dumps(answers))
        if answers
        else "#!/bin/bash\nexit 1\n",
    )
    world.reads("`src/a.py`")
    done = world.check()
    assert done.returncode == 0 and "the allowance was not read" in done.stderr


def test_no_cli_refuses_nothing(world: World) -> None:
    """With no CLI the check says so and lets the round go on."""
    (world.bin / "codex").unlink()
    world.reads("`src/a.py`")
    done = world.check()
    assert done.returncode == 0 and "no codex on the PATH" in done.stderr


def test_allowance_prints_the_windows(world: World) -> None:
    """The command the round's row is filled from prints both windows, and 1 when there is none."""
    tool = [sys.executable, "-I", "tools/gate_package.py", "allowance"]
    done = world.run(*tool)
    assert done.returncode == 0 and done.stdout.startswith("5-hour window 5% used")
    (world.bin / "codex").unlink()
    assert world.run(*tool).returncode == 1


def test_the_launcher_starts_nothing_the_check_refuses(world: World) -> None:
    """Over the cap the launcher stops with 2, short of allowance with 3, and runs the round otherwise."""
    world.reads("`src/b.py`")
    over = world.gate(GATE_READS_KB="1")
    assert over.returncode == 2 and "nothing was launched" in over.stderr, over.stderr
    world.codex(limits(97, 40))
    spent = world.gate()
    assert spent.returncode == 3 and "stand-in runs it" in spent.stderr, spent.stderr
    assert not world.record.exists(), "the launcher ran node on a refused round"
    world.codex(limits(5, 40))
    ran = world.gate()
    assert ran.returncode == 0, ran.stderr
    launched = world.record.read_text(encoding="utf-8").splitlines()
    assert launched[1:5] == ["adversarial-review", "--background", "--base", "main"]


@pytest.mark.parametrize("python", ["exit 1", "echo False", "echo broken; exit 1"])
def test_nothing_is_launched_unmeasured_unless_told(world: World, python: str) -> None:
    """With no Python to run the check the launcher stops, and goes on only when the setting says so."""
    world.program("python3", f"#!/bin/bash\n{python}\n")
    world.reads("`src/a.py`")
    done = world.gate()
    assert done.returncode == 1 and "nothing was" in done.stderr, done.stderr
    assert not world.record.exists()
    for options in (("--base", "no-such-ref"), ("--base", "--help")):
        assert world.launch(*options, GATE_UNMEASURED="1").returncode == 2
    assert not world.record.exists(), "the setting let an unknown base through"
    done = world.gate(GATE_UNMEASURED="1")
    assert done.returncode == 0 and "not measured" in done.stderr, done.stderr
    assert world.record.exists()


@pytest.mark.parametrize(
    "options",
    [
        (),
        ("--base",),
        ("--scope", "branch"),
        ("--base", "main", "--help"),
        ("--ba", "main"),
        ("--base", "main", "--scope", "branch"),
        ("--base", "main", "focus on the tests"),
        ("--base", "no-such-ref"),
        ("--base", "--help"),
        ("--base", "main", "--cwd", "--help"),
        ("--base", "main", "--cwd"),
    ],
)
def test_the_launcher_starts_nothing_it_does_not_understand(
    world: World, options: tuple[str, ...]
) -> None:
    """No base, an unknown base or any other option stops the launch: the companion would read it as text."""
    world.reads("`src/a.py`")
    done = world.launch(*options)
    assert done.returncode == 2, done.stderr
    assert not world.record.exists(), "the launcher ran node"


def test_the_launcher_stops_when_the_check_fails(world: World) -> None:
    """A check that crashes is no leave to launch."""
    (world.root / "tools" / "gate_package.py").write_text(
        "raise RuntimeError\n", encoding="utf-8"
    )
    world.reads("`src/a.py`")
    done = world.gate()
    assert done.returncode == 1 and "nothing was launched" in done.stderr
    assert not world.record.exists()
