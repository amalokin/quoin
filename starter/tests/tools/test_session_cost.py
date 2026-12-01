"""The cost tool over transcripts written here: no real session's text and no real model's name."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from tools import session_cost as sc


def usage(i: int, o: int, r: int, w: int) -> dict:
    return {"input_tokens": i, "output_tokens": o, "cache_read_input_tokens": r, "cache_creation_input_tokens": w}


def assistant(mid: str, model: str, use: dict, *, side: bool = False, stamp: str = "2026-01-01T00:00:00Z") -> dict:
    message = {"id": mid, "model": model, "usage": use, "content": [{"type": "text", "text": "SECRET-TEXT"}]}
    return {"type": "assistant", "isSidechain": side, "timestamp": stamp, "message": message}


def cost_state(total: float) -> dict:
    a = {"inputTokens": 10, "outputTokens": 20, "cacheReadInputTokens": 30, "cacheCreationInputTokens": 40, "costUSD": total - 0.5}
    b = {"inputTokens": 1, "outputTokens": 2, "cacheReadInputTokens": 3, "cacheCreationInputTokens": 4, "costUSD": 0.5}
    return {
        "type": "cost-state",
        "totalCostUSD": total,
        "hasUnknownModelCost": False,
        "modelUsage": {"model-a": a, "model-b": b},
    }


def write(path: Path, records: list, tail: bytes = b"") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes("".join(json.dumps(r) + "\n" for r in records).encode("utf-8") + tail)
    return path


MAIN = [
    {"type": "user", "isSidechain": False, "timestamp": "2026-01-01T00:00:00Z", "message": {"content": "SECRET-TEXT"}},
    assistant("m1", "model-a", usage(1, 1, 1, 1)),
    assistant("m1", "model-a", usage(5, 6, 7, 8), stamp="2026-01-01T00:00:05Z"),
    assistant("m2", "model-a", usage(1, 2, 3, 4), stamp="2026-01-01T00:01:00Z"),
]
SUMS = {"messages": 2, "input": 6, "output": 8, "cache_read": 10, "cache_write": 12}


def test_the_main_chain_counts_a_message_once_by_its_last_usage(tmp_path):
    session = sc.read_session(write(tmp_path / "aaaaaaaa-1.jsonl", MAIN))
    assert session["main_chain"] == {"model-a": SUMS}
    assert (session["first"], session["last"]) == ("2026-01-01T00:00:00Z", "2026-01-01T00:01:00Z")


def test_a_sidechain_record_stays_out_of_the_main_chain(tmp_path):
    records = MAIN + [assistant("s1", "model-b", usage(9, 9, 9, 9), side=True)]
    assert sc.read_session(write(tmp_path / "a.jsonl", records))["main_chain"] == {"model-a": SUMS}


def test_an_ended_session_gives_the_harness_total_by_model(tmp_path):
    session = sc.read_session(write(tmp_path / "a.jsonl", MAIN + [cost_state(12.5)]))
    assert session["state"] == "ended" and session["total_usd"] == 12.5
    assert session["by_model"]["model-a"] == {"input": 10, "output": 20, "cache_read": 30, "cache_write": 40, "usd": 12.0}


def test_a_running_session_has_no_total(tmp_path):
    session = sc.read_session(write(tmp_path / "a.jsonl", MAIN))
    assert session["state"] == "running" and session["total_usd"] is None and session["by_model"] == {}


def test_the_last_cost_record_wins(tmp_path):
    session = sc.read_session(write(tmp_path / "a.jsonl", MAIN + [cost_state(12.5), cost_state(20.0)]))
    assert session["total_usd"] == 20.0


def test_subagent_transcripts_are_summed_as_they_record(tmp_path):
    path = write(tmp_path / "a.jsonl", MAIN)
    write(tmp_path / "a" / "subagents" / "agent-1.jsonl", [assistant("x1", "model-b", usage(1, 2, 3, 4), side=True)])
    (tmp_path / "a" / "subagents" / "agent-1.meta.json").write_text('{"agentType": "general-purpose"}', encoding="utf-8")
    sums = {"messages": 1, "input": 1, "output": 2, "cache_read": 3, "cache_write": 4}
    agent = {"agent": "agent-1", "type": "general-purpose", "first": "2026-01-01T00:00:00Z", "models": {"model-b": sums}}
    assert sc.read_session(path)["subagents"] == [agent]


def test_a_file_with_neither_record_is_an_error_that_names_it(tmp_path, capsys):
    path = write(tmp_path / "notes.jsonl", [{"type": "user", "message": {"content": "SECRET-TEXT"}}])
    with pytest.raises(sc.LayoutError, match="notes.jsonl"):
        sc.read_session(path)
    assert sc.main([str(path)]) == 2
    assert "notes.jsonl" in capsys.readouterr().err


def test_lines_that_do_not_parse_are_skipped(tmp_path):
    path = write(tmp_path / "a.jsonl", MAIN, tail=b"\xff\xfe not json\n" + b'{"type": "assistant", "message": {"id": "m9", "mod')
    assert sc.read_session(path)["main_chain"] == {"model-a": SUMS}


def test_no_message_text_is_printed(tmp_path, capsys):
    path = write(tmp_path / "a.jsonl", MAIN + [cost_state(12.5)])
    for flags in ([], ["--json"], ["--line"]):
        assert sc.main([*flags, str(path)]) == 0
    assert "SECRET-TEXT" not in capsys.readouterr().out


def test_the_line_states_an_ended_session_by_total_and_a_running_one_by_tokens(tmp_path):
    ended = sc.read_session(write(tmp_path / "aaaaaaaa-1.jsonl", MAIN + [cost_state(12.5)]))
    running_path = write(tmp_path / "bbbbbbbb-2.jsonl", MAIN)
    write(tmp_path / "bbbbbbbb-2" / "subagents" / "agent-1.jsonl", [assistant("x1", "model-b", usage(1, 2, 3, 4), side=True)])
    assert sc.cost_line([ended, sc.read_session(running_path)]) == (
        "Cost: aaaaaaaa ended, 12.50 USD (model-a 12.00, model-b 0.50); "
        "bbbbbbbb running, main chain model-a in 6 out 8 cache read 10 cache write 12, "
        "subagents 1 recorded at least model-b in 1 out 2 cache read 3 cache write 4"
    )


def test_list_finds_sessions_by_a_word_of_the_directory_name(tmp_path, capsys):
    write(tmp_path / "-x-alpha" / "aaaaaaaa-1.jsonl", MAIN + [cost_state(12.5)])
    write(tmp_path / "-x-alpha-wt" / "bbbbbbbb-2.jsonl", MAIN)
    write(tmp_path / "-x-beta" / "cccccccc-3.jsonl", MAIN)
    assert sc.main(["--list", "alpha", "--projects-root", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "aaaaaaaa-1.jsonl" in out and "ended" in out and "bbbbbbbb-2.jsonl" in out and "running" in out
    assert "cccccccc-3.jsonl" not in out


def test_usage_after_the_last_cost_record_makes_the_session_resumed(tmp_path, capsys):
    later = assistant("m3", "model-a", usage(2, 2, 2, 2), stamp="2026-01-02T00:00:00Z")
    path = write(tmp_path / "-x-gamma" / "aaaaaaaa-1.jsonl", MAIN + [cost_state(12.5), later])
    agents = tmp_path / "-x-gamma" / "aaaaaaaa-1" / "subagents"
    write(agents / "agent-1.jsonl", [assistant("x1", "model-b", usage(9, 9, 9, 9), side=True, stamp="2026-01-01T00:00:30Z")])
    write(agents / "agent-2.jsonl", [assistant("x2", "model-b", usage(1, 2, 3, 4), side=True, stamp="2026-01-02T00:00:10Z")])
    session = sc.read_session(path)
    since = {"messages": 1, "input": 2, "output": 2, "cache_read": 2, "cache_write": 2}
    assert session["state"] == "resumed" and session["total_usd"] == 12.5 and session["since_total"] == {"model-a": since}
    assert session["closed_at"] == "2026-01-01T00:01:00Z" and [a["first"] for a in session["subagents"]] == [
        "2026-01-01T00:00:30Z",
        "2026-01-02T00:00:10Z",
    ]
    line = (
        "Cost: aaaaaaaa resumed, 12.50 USD at its last close (model-a 12.00, model-b 0.50), "
        "since then main chain model-a in 2 out 2 cache read 2 cache write 2, "
        "subagents 1 recorded at least model-b in 1 out 2 cache read 3 cache write 4"
    )
    assert sc.cost_line([session]) == line
    assert sc.main(["--line", str(path)]) == 0 and capsys.readouterr().out.strip() == line
    assert sc.main([str(path)]) == 0
    shown = capsys.readouterr().out
    assert "resumed" in shown and "ended" not in shown and "12.50 USD at its last close" in shown
    since_then = shown.split("since then", 1)[1]
    assert "model-a in 2 out 2 cache read 2 cache write 2" in since_then
    assert "subagents 1 recorded at least model-b in 1 out 2 cache read 3 cache write 4" in since_then
    assert sc.main(["--json", str(path)]) == 0
    printed = json.loads(capsys.readouterr().out)["sessions"][0]
    assert printed["state"] == "resumed" and printed["total_usd"] == 12.5 and printed["by_model"]["model-b"]["usd"] == 0.5
    assert printed["since_total"] == {"model-a": since} and printed["closed_at"] == "2026-01-01T00:01:00Z"
    assert [(a["agent"], a["first"]) for a in printed["subagents"]] == [
        ("agent-1", "2026-01-01T00:00:30Z"),
        ("agent-2", "2026-01-02T00:00:10Z"),
    ]
    assert sc.main(["--list", "gamma", "--projects-root", str(tmp_path)]) == 0
    listed = capsys.readouterr().out
    assert "aaaaaaaa-1.jsonl" in listed
    assert listed.strip().split("\t")[1:] == ["2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z", "resumed"]


def test_a_usage_without_a_count_is_a_layout_error_with_its_line(tmp_path):
    short = {"input_tokens": 1, "cache_read_input_tokens": 1, "cache_creation_input_tokens": 1}
    path = write(tmp_path / "a.jsonl", MAIN + [assistant("m3", "model-a", short)])
    with pytest.raises(sc.LayoutError, match=r"a\.jsonl.*line 5.*output_tokens"):
        sc.read_session(path)
    assert sc.main([str(path)]) == 2
    with pytest.raises(sc.LayoutError, match=r"line 5.*usage"):
        sc.read_session(write(tmp_path / "b.jsonl", MAIN + [assistant("m3", "model-a", None)]))


def test_a_cost_record_without_a_number_is_a_layout_error(tmp_path):
    bad_total = dict(cost_state(12.5), totalCostUSD="n/a")
    with pytest.raises(sc.LayoutError, match=r"a\.jsonl.*line 5.*totalCostUSD"):
        sc.read_session(write(tmp_path / "a.jsonl", MAIN + [bad_total]))
    bad_model = cost_state(12.5)
    del bad_model["modelUsage"]["model-b"]["costUSD"]
    with pytest.raises(sc.LayoutError, match=r"b\.jsonl.*line 5.*costUSD"):
        sc.read_session(write(tmp_path / "b.jsonl", MAIN + [bad_model]))


def test_json_prints_the_sessions_it_was_given(tmp_path, capsys):
    one = write(tmp_path / "aaaaaaaa-1.jsonl", MAIN + [cost_state(12.5)])
    two = write(tmp_path / "bbbbbbbb-2.jsonl", MAIN)
    assert sc.main(["--json", str(one), str(two)]) == 0
    sessions = json.loads(capsys.readouterr().out)["sessions"]
    assert [s["id"] for s in sessions] == ["aaaaaaaa-1", "bbbbbbbb-2"]
    assert sessions[0]["total_usd"] == 12.5 and sessions[1]["main_chain"] == {"model-a": SUMS}


def test_no_arguments_is_a_usage_error(capsys):
    assert sc.main([]) == 2


def test_an_assistant_record_without_an_id_or_a_model_is_a_layout_error_with_its_line(tmp_path):
    no_id = assistant("m3", "model-a", usage(1, 1, 1, 1))
    del no_id["message"]["id"]
    with pytest.raises(sc.LayoutError, match=r"a\.jsonl.*line 5.*message\.id"):
        sc.read_session(write(tmp_path / "a.jsonl", MAIN + [no_id]))
    no_model = assistant("m3", "model-a", usage(1, 1, 1, 1))
    del no_model["message"]["model"]
    with pytest.raises(sc.LayoutError, match=r"b\.jsonl.*line 5.*message\.model"):
        sc.read_session(write(tmp_path / "b.jsonl", MAIN + [no_model]))
    write(tmp_path / "c" / "subagents" / "agent-1.jsonl", [no_model])
    with pytest.raises(sc.LayoutError, match=r"agent-1\.jsonl.*line 1.*message\.model"):
        sc.read_session(write(tmp_path / "c.jsonl", MAIN))
    write(tmp_path / "d" / "subagents" / "agent-2.jsonl", [no_id])
    with pytest.raises(sc.LayoutError, match=r"agent-2\.jsonl.*line 1.*message\.id"):
        sc.read_session(write(tmp_path / "d.jsonl", MAIN))


def test_an_assistant_record_of_the_session_without_a_sidechain_flag_is_a_layout_error(tmp_path):
    flagless = assistant("m3", "model-a", usage(1, 1, 1, 1))
    del flagless["isSidechain"]
    with pytest.raises(sc.LayoutError, match=r"a\.jsonl.*line 5.*isSidechain"):
        sc.read_session(write(tmp_path / "a.jsonl", MAIN + [flagless]))


def test_the_session_closes_at_its_last_cost_record(tmp_path):
    first_close = [cost_state(12.5), assistant("m3", "model-a", usage(2, 2, 2, 2), stamp="2026-01-02T00:00:00Z")]
    after = [cost_state(20.0), assistant("m4", "model-a", usage(3, 3, 3, 3), stamp="2026-01-03T00:00:00Z")]
    path = write(tmp_path / "aaaaaaaa-1.jsonl", MAIN + first_close + after)
    agents = tmp_path / "aaaaaaaa-1" / "subagents"
    write(agents / "agent-1.jsonl", [assistant("x1", "model-b", usage(9, 9, 9, 9), side=True, stamp="2026-01-01T12:00:00Z")])
    write(agents / "agent-2.jsonl", [assistant("x2", "model-b", usage(1, 2, 3, 4), side=True, stamp="2026-01-03T00:00:10Z")])
    session = sc.read_session(path)
    assert session["state"] == "resumed" and session["closed_at"] == "2026-01-02T00:00:00Z"
    assert sc.cost_line([session]) == (
        "Cost: aaaaaaaa resumed, 20.00 USD at its last close (model-a 19.50, model-b 0.50), "
        "since then main chain model-a in 3 out 3 cache read 3 cache write 3, "
        "subagents 1 recorded at least model-b in 1 out 2 cache read 3 cache write 4"
    )


def test_the_default_output_names_each_sessions_state_and_total(tmp_path, capsys):
    ended = write(tmp_path / "aaaaaaaa-1.jsonl", MAIN + [cost_state(12.5)])
    running = write(tmp_path / "bbbbbbbb-2.jsonl", MAIN)
    write(tmp_path / "bbbbbbbb-2" / "subagents" / "agent-1.jsonl", [assistant("x1", "model-b", usage(1, 2, 3, 4), side=True)])
    assert sc.main([str(ended)]) == 0
    shown = capsys.readouterr().out
    assert shown.splitlines()[0].startswith("aaaaaaaa-1") and shown.splitlines()[0].endswith("ended")
    assert "12.50 USD" in shown and "model-a 12.00 USD" in shown and "model-b 0.50 USD" in shown
    assert sc.main([str(running)]) == 0
    shown = capsys.readouterr().out
    assert shown.splitlines()[0].startswith("bbbbbbbb-2") and shown.splitlines()[0].endswith("running")
    assert "no total" in shown and "USD" not in shown
    assert "(1 message)" in shown and "(1 messages)" not in shown and "(2 messages)" in shown


def test_a_running_session_without_a_subagent_says_so(tmp_path):
    line = sc.cost_line([sc.read_session(write(tmp_path / "aaaaaaaa-1.jsonl", MAIN))])
    assert line.endswith("subagents 0 recorded")


def test_a_session_file_that_is_missing_is_a_usage_error_that_names_it(tmp_path, capsys):
    assert sc.main([str(tmp_path / "missing.jsonl")]) == 2
    assert "missing.jsonl" in capsys.readouterr().err


def test_a_subagent_transcript_that_cannot_be_opened_is_left_out(tmp_path, capsys):
    ended = write(tmp_path / "aaaaaaaa-1.jsonl", MAIN + [cost_state(12.5)])
    (tmp_path / "aaaaaaaa-1" / "subagents").mkdir(parents=True)
    (tmp_path / "aaaaaaaa-1" / "subagents" / "agent-1.jsonl").symlink_to(tmp_path / "nowhere.jsonl")
    assert sc.main(["--line", str(ended)]) == 0
    assert capsys.readouterr().out.strip() == "Cost: aaaaaaaa ended, 12.50 USD (model-a 12.00, model-b 0.50)"
    running = write(tmp_path / "bbbbbbbb-2.jsonl", MAIN)
    agents = tmp_path / "bbbbbbbb-2" / "subagents"
    write(agents / "agent-2.jsonl", [assistant("x1", "model-b", usage(1, 2, 3, 4), side=True)])
    (agents / "agent-1.jsonl").symlink_to(tmp_path / "nowhere.jsonl")
    (agents / "agent-3.jsonl").mkdir()
    session = sc.read_session(running)
    assert [a["agent"] for a in session["subagents"]] == ["agent-2"]
    assert sc.cost_line([session]).endswith("subagents 1 recorded at least model-b in 1 out 2 cache read 3 cache write 4")


def test_list_marks_what_it_cannot_read_and_sorts_by_the_first_timestamp(tmp_path, capsys):
    later = [assistant("m1", "model-a", usage(1, 1, 1, 1), stamp="2026-01-03T00:00:00Z")]
    folder = tmp_path / "-x-delta"
    write(folder / "aaaaaaaa-1.jsonl", later)
    write(folder / "bbbbbbbb-2.jsonl", MAIN + [cost_state(12.5)])
    write(folder / "notes.jsonl", [{"type": "user", "message": {"content": "SECRET-TEXT"}}])
    (folder / "x.jsonl").mkdir()
    (folder / "dangling.jsonl").symlink_to(tmp_path / "nowhere.jsonl")
    assert sc.main(["--list", "delta", "--projects-root", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    rows = [line.split("\t") for line in out.splitlines()]
    assert [Path(r[0]).name for r in rows] == ["bbbbbbbb-2.jsonl", "aaaaaaaa-1.jsonl", "dangling.jsonl", "notes.jsonl", "x.jsonl"]
    assert [r[3] for r in rows] == ["ended", "running", "unreadable", "unreadable", "unreadable"]
    assert "SECRET-TEXT" not in out


def test_list_reads_each_sessions_own_file_only(tmp_path, capsys):
    folder = tmp_path / "-x-epsilon"
    write(folder / "aaaaaaaa-1.jsonl", MAIN + [cost_state(12.5)])
    broken = assistant("x1", "model-b", usage(1, 1, 1, 1), side=True)
    del broken["message"]["id"]
    write(folder / "aaaaaaaa-1" / "subagents" / "agent-1.jsonl", [broken])
    assert sc.main(["--list", "epsilon", "--projects-root", str(tmp_path)]) == 0
    assert capsys.readouterr().out.strip().split("\t")[3] == "ended"
    assert sc.main(["--list", "epsilon", "--projects-root", str(tmp_path / "missing")]) == 2
    assert "missing" in capsys.readouterr().err


def test_a_subagent_message_in_several_records_counts_once_by_its_last_usage(tmp_path):
    path = write(tmp_path / "a.jsonl", MAIN)
    records = [
        assistant("x1", "model-b", usage(1, 1, 1, 1), side=True),
        assistant("x1", "model-b", usage(5, 6, 7, 8), side=True),
        assistant("x2", "model-b", usage(1, 2, 3, 4), side=False),
    ]
    write(tmp_path / "a" / "subagents" / "agent-1.jsonl", records)
    sums = {"messages": 2, "input": 6, "output": 8, "cache_read": 10, "cache_write": 12}
    assert sc.read_session(path)["subagents"][0]["models"] == {"model-b": sums}


def test_a_total_the_harness_flags_is_marked_in_the_line_the_block_and_the_json(tmp_path, capsys):
    flagged = dict(cost_state(12.5), hasUnknownModelCost=True)
    path = write(tmp_path / "aaaaaaaa-1.jsonl", MAIN + [flagged])
    session = sc.read_session(path)
    assert session["unknown_model_cost"] is True
    assert sc.cost_line([session]) == "Cost: aaaaaaaa ended, 12.50 USD, a model's cost unknown (model-a 12.00, model-b 0.50)"
    assert sc.main([str(path)]) == 0
    assert "\n  12.50 USD, a model's cost unknown\n" in capsys.readouterr().out
    assert sc.main(["--json", str(path)]) == 0
    assert json.loads(capsys.readouterr().out)["sessions"][0]["unknown_model_cost"] is True
    later = assistant("m3", "model-a", usage(2, 2, 2, 2), stamp="2026-01-02T00:00:00Z")
    resumed = write(tmp_path / "bbbbbbbb-2.jsonl", MAIN + [flagged, later])
    assert sc.cost_line([sc.read_session(resumed)]) == (
        "Cost: bbbbbbbb resumed, 12.50 USD at its last close, a model's cost unknown (model-a 12.00, model-b 0.50), "
        "since then main chain model-a in 2 out 2 cache read 2 cache write 2, subagents 0 recorded"
    )
    assert sc.main([str(resumed)]) == 0
    assert "\n  12.50 USD at its last close, a model's cost unknown\n" in capsys.readouterr().out


def test_an_unflagged_total_prints_no_mark_and_a_running_session_has_no_flag(tmp_path, capsys):
    ended = write(tmp_path / "aaaaaaaa-1.jsonl", MAIN + [cost_state(12.5)])
    running = write(tmp_path / "bbbbbbbb-2.jsonl", MAIN)
    assert sc.read_session(ended)["unknown_model_cost"] is False
    assert sc.read_session(running)["unknown_model_cost"] is None
    assert sc.main([str(ended), str(running)]) == 0
    assert "unknown" not in capsys.readouterr().out
    assert sc.main(["--json", str(running)]) == 0
    assert json.loads(capsys.readouterr().out)["sessions"][0]["unknown_model_cost"] is None


def test_a_cost_record_whose_flag_is_missing_or_not_a_boolean_is_a_layout_error_with_its_line(tmp_path):
    missing = cost_state(12.5)
    del missing["hasUnknownModelCost"]
    with pytest.raises(sc.LayoutError, match=r"a\.jsonl.*line 5.*hasUnknownModelCost"):
        sc.read_session(write(tmp_path / "a.jsonl", MAIN + [missing]))
    for bad in ("false", 0, None):
        record = dict(cost_state(12.5), hasUnknownModelCost=bad)
        with pytest.raises(sc.LayoutError, match=r"b\.jsonl.*line 5.*hasUnknownModelCost"):
            sc.read_session(write(tmp_path / "b.jsonl", MAIN + [record]))


def test_a_count_of_a_thousand_or_more_is_printed_with_separators(tmp_path, capsys):
    path = write(tmp_path / "a.jsonl", [assistant("m1", "model-a", usage(1000, 1234567, 999, 12))])
    assert sc.main([str(path)]) == 0
    assert "in 1,000 out 1,234,567 cache read 999 cache write 12" in capsys.readouterr().out


def test_a_boolean_count_is_a_layout_error(tmp_path):
    with pytest.raises(sc.LayoutError, match=r"a\.jsonl.*line 5.*input_tokens"):
        sc.read_session(write(tmp_path / "a.jsonl", MAIN + [assistant("m3", "model-a", usage(True, 1, 1, 1))]))


@pytest.mark.parametrize("bad", [float("nan"), float("inf")])
def test_a_total_that_is_not_finite_is_a_layout_error(tmp_path, bad):
    with pytest.raises(sc.LayoutError, match=r"a\.jsonl.*line 5.*totalCostUSD"):
        sc.read_session(write(tmp_path / "a.jsonl", MAIN + [dict(cost_state(12.5), totalCostUSD=bad)]))


def test_an_ended_session_with_a_readable_subagent_names_no_subagent_in_its_line(tmp_path):
    path = write(tmp_path / "aaaaaaaa-1.jsonl", MAIN + [cost_state(12.5)])
    write(tmp_path / "aaaaaaaa-1" / "subagents" / "agent-1.jsonl", [assistant("x1", "model-b", usage(1, 2, 3, 4), side=True)])
    session = sc.read_session(path)
    assert len(session["subagents"]) == 1
    assert "subagent" not in sc.cost_line([session])


def test_the_models_are_ordered_by_usd_then_name_when_ended_and_by_name_when_running(tmp_path, capsys):
    def entry(usd: float) -> dict:
        return {"inputTokens": 1, "outputTokens": 1, "cacheReadInputTokens": 1, "cacheCreationInputTokens": 1, "costUSD": usd}

    cost = {
        "type": "cost-state",
        "totalCostUSD": 13.0,
        "hasUnknownModelCost": False,
        "modelUsage": {"model-a": entry(0.5), "model-c": entry(0.5), "model-b": entry(12.0)},
    }
    chain = [assistant(f"m{i}", model, usage(1, 1, 1, 1)) for i, model in enumerate(["model-c", "model-b", "model-a"])]
    ended = write(tmp_path / "aaaaaaaa-1.jsonl", chain + [cost])
    assert sc.cost_line([sc.read_session(ended)]) == "Cost: aaaaaaaa ended, 13.00 USD (model-b 12.00, model-a 0.50, model-c 0.50)"
    assert sc.main([str(ended)]) == 0
    shown = capsys.readouterr().out
    assert shown.index("model-b 12.00 USD") < shown.index("model-a 0.50 USD") < shown.index("model-c 0.50 USD")
    running = write(tmp_path / "bbbbbbbb-2.jsonl", chain)
    tokens = "in 1 out 1 cache read 1 cache write 1"
    assert sc.cost_line([sc.read_session(running)]) == (
        f"Cost: bbbbbbbb running, main chain model-a {tokens}, model-b {tokens}, model-c {tokens}, subagents 0 recorded"
    )


def test_an_integer_of_any_size_is_a_number_not_an_overflow(tmp_path, capsys):
    big = 10**400
    record = cost_state(12.5)
    record["modelUsage"]["model-a"]["inputTokens"] = big
    path = write(tmp_path / "a.jsonl", [assistant("m1", "model-a", usage(big, 1, 1, 1)), record])
    session = sc.read_session(path)
    assert session["by_model"]["model-a"]["input"] == big and session["main_chain"]["model-a"]["input"] == big
    assert sc.main([str(path)]) == 0
    assert f"in {big:,}" in capsys.readouterr().out
    assert sc.main(["--json", str(path)]) == 0 and sc.main(["--line", str(path)]) == 0


def test_a_line_nested_too_deep_is_a_layout_error_with_its_line(tmp_path, capsys, monkeypatch):
    # json.loads raises RecursionError on 3.9 at about this depth; newer Pythons read deeper, so the raise is forced too
    real = json.loads

    def loads(text, *args, **kwargs):
        if text.startswith("[[["):
            raise RecursionError("maximum recursion depth exceeded")
        return real(text, *args, **kwargs)

    monkeypatch.setattr(sc.json, "loads", loads)
    deep = b"[" * 3000 + b"]" * 3000 + b"\n"
    path = write(tmp_path / "a.jsonl", MAIN, tail=deep)
    with pytest.raises(sc.LayoutError, match=r"a\.jsonl.*line 5"):
        sc.read_session(path)
    assert sc.main([str(path)]) == 2
    err = capsys.readouterr().err
    assert "a.jsonl" in err and "line 5" in err and "Traceback" not in err


def test_whatever_else_fails_is_one_line_on_stderr_and_status_2(tmp_path, capsys):
    path = write(tmp_path / "a.jsonl", [assistant("m1", "model-\ud800", usage(1, 1, 1, 1))])
    assert sc.main([str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "UnicodeEncodeError" in captured.err and "Traceback" not in captured.err
    assert "a.jsonl" in captured.err
    record = cost_state(12.5)
    record["modelUsage"]["model-\ud800"] = {}
    assert sc.main([str(write(tmp_path / "b.jsonl", MAIN + [record]))]) == 2
    err = capsys.readouterr().err
    assert "b.jsonl" in err and "line 5" in err and "Traceback" not in err


def test_a_line_the_json_decoder_refuses_for_its_limits_is_a_layout_error_not_a_skip(tmp_path, capsys):
    """Only a line that is not JSON is skipped. Since Python 3.11 an integer of more than 4300 digits is valid JSON
    that the decoder still refuses with a ValueError, and the tool must not read that as a half-written line and
    show the earlier total as complete; Python 3.9 has no such limit and reads the line, so the record leaves out
    hasUnknownModelCost and fails the flag check there: both interpreters end in a LayoutError naming the line."""
    head = "".join(json.dumps(r) + "\n" for r in MAIN + [cost_state(12.5)])
    over = '{"type": "cost-state", "totalCostUSD": 20.0, "modelUsage": {"model-a": {"outputTokens": ' + "9" * 4301 + "}}}\n"
    path = tmp_path / "a.jsonl"
    path.write_text(head + over, encoding="utf-8")
    with pytest.raises(sc.LayoutError, match=r"a\.jsonl.*line 6"):
        sc.read_session(path)
    for flags in ([], ["--json"], ["--line"]):
        assert sc.main([*flags, str(path)]) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and "a.jsonl" in captured.err and "line 6" in captured.err
        assert "Traceback" not in captured.err


def test_a_usd_value_too_large_for_a_float_is_a_layout_error_with_its_line_and_field(tmp_path):
    with pytest.raises(sc.LayoutError, match=r"a\.jsonl.*line 5.*totalCostUSD"):
        sc.read_session(write(tmp_path / "a.jsonl", MAIN + [dict(cost_state(12.5), totalCostUSD=10**400)]))
    record = cost_state(12.5)
    record["modelUsage"]["model-b"]["costUSD"] = 10**400
    with pytest.raises(sc.LayoutError, match=r"b\.jsonl.*line 5.*costUSD"):
        sc.read_session(write(tmp_path / "b.jsonl", MAIN + [record]))


@pytest.mark.parametrize("flags", [[], ["--json"], ["--line"]])
def test_an_oversized_usd_in_the_second_session_names_that_file_and_prints_nothing(tmp_path, capsys, flags):
    first = write(tmp_path / "aaaaaaaa-1.jsonl", MAIN + [cost_state(12.5)])
    second = write(tmp_path / "bbbbbbbb-2.jsonl", MAIN + [dict(cost_state(12.5), totalCostUSD=10**400)])
    assert sc.main([*flags, str(first), str(second)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "bbbbbbbb-2.jsonl" in captured.err and "aaaaaaaa-1.jsonl" not in captured.err
    assert "Traceback" not in captured.err


@pytest.mark.parametrize("flags", [[], ["--line"]])
def test_an_unprintable_model_name_in_the_second_session_names_that_file_and_prints_nothing(tmp_path, capsys, flags):
    first = write(tmp_path / "aaaaaaaa-1.jsonl", MAIN + [cost_state(12.5)])
    # json.dumps writes the lone surrogate as the raw JSON escape \ud800, which the decoder reads back as a lone surrogate
    second = write(tmp_path / "bbbbbbbb-2.jsonl", [assistant("m1", "model-\ud800", usage(1, 1, 1, 1))])
    assert "\\ud800" in second.read_text(encoding="utf-8")
    assert sc.main([*flags, str(first), str(second)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "bbbbbbbb-2.jsonl" in captured.err and "aaaaaaaa-1.jsonl" not in captured.err
    assert "Traceback" not in captured.err


def test_an_unexpected_failure_while_reading_a_session_names_its_file(tmp_path, capsys, monkeypatch):
    path = write(tmp_path / "a.jsonl", MAIN)

    def broken(*args, **kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(sc, "_scan", broken)
    with pytest.raises(sc.LayoutError, match=r"a\.jsonl.*RuntimeError.*boom"):
        sc.read_session(path)
    assert sc.main([str(path)]) == 2
    assert "a.jsonl" in capsys.readouterr().err


@pytest.mark.parametrize("flags", [[], ["--json"], ["--line"]])
def test_a_read_error_without_a_filename_in_the_second_session_names_that_file_and_prints_nothing(
    tmp_path, capsys, monkeypatch, flags
):
    first = write(tmp_path / "aaaaaaaa-1.jsonl", MAIN + [cost_state(12.5)])
    second = write(tmp_path / "bbbbbbbb-2.jsonl", MAIN + [cost_state(12.5)])
    real = sc._scan

    def scan(path, own):
        if Path(path).name == "bbbbbbbb-2.jsonl":
            raise OSError(9, "Bad file descriptor")  # no filename, as a failed read of an open file gives
        return real(path, own)

    monkeypatch.setattr(sc, "_scan", scan)
    assert sc.main([*flags, str(first), str(second)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and str(second) in captured.err and "Bad file descriptor" in captured.err
    assert str(first) not in captured.err and "Traceback" not in captured.err


def test_an_oserror_that_already_names_the_file_does_not_name_it_twice(tmp_path, capsys):
    assert sc.main([str(tmp_path / "missing.jsonl")]) == 2
    assert capsys.readouterr().err.count("missing.jsonl") == 1


@pytest.mark.parametrize("flags", [[], ["--json"], ["--line"]])
def test_a_missing_file_whose_name_holds_a_backslash_is_named_once(tmp_path, capsys, flags):
    # an OSError shows its filename in repr form (the backslash doubled), so the raw path is not found in its text
    assert sc.main([*flags, str(tmp_path / "we\\ird.jsonl")]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err.count("ird.jsonl") == 1


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() == 0, reason="root reads any folder")
def test_list_names_a_folder_it_cannot_read_and_takes_a_word_that_begins_with_a_dash(tmp_path, capsys):
    write(tmp_path / "-x-zeta" / "aaaaaaaa-1.jsonl", MAIN)
    sealed = write(tmp_path / "-x-zeta-sealed" / "bbbbbbbb-2.jsonl", MAIN).parent
    sealed.chmod(0)
    try:
        assert sc.main(["--list=-x-zeta", "--projects-root", str(tmp_path)]) == 0
    finally:
        sealed.chmod(0o755)
    lines = capsys.readouterr().out.splitlines()
    assert len(lines) == 2 and lines[0].startswith(str(tmp_path / "-x-zeta" / "aaaaaaaa-1.jsonl"))
    assert lines[1] == f"{sealed}\t-\t-\tunreadable"
    assert "--list=WORD" in " ".join((sc.__doc__ or "").split())
    assert "--list=WORD" in " ".join(sc._parser().format_help().split())


# --- the chore PR's findings: refusals, validated stamps, zero rows, subagents by model, and the pins the mutation check lacked


@pytest.mark.parametrize("flags", [[], ["--json"], ["--line"]])
def test_a_subagents_own_transcript_given_as_a_session_is_refused_naming_the_file(tmp_path, capsys, flags):
    path = write(tmp_path / "a" / "subagents" / "agent-1.jsonl", [assistant("x1", "model-b", usage(1, 2, 3, 4), side=True)])
    with pytest.raises(sc.LayoutError, match=r"agent-1\.jsonl.*every assistant record is a sidechain's.*subagent's transcript"):
        sc.read_session(path)
    assert sc.main([*flags, str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and str(path) in captured.err and "sidechain" in captured.err and "Traceback" not in captured.err


def test_a_session_with_a_cost_record_or_a_main_record_is_not_taken_for_a_subagents_transcript(tmp_path):
    side = assistant("x1", "model-b", usage(1, 2, 3, 4), side=True)
    assert sc.read_session(write(tmp_path / "a.jsonl", [side, cost_state(12.5)]))["state"] == "ended"
    assert sc.read_session(write(tmp_path / "b.jsonl", [side] + MAIN))["state"] == "running"


@pytest.mark.parametrize("flags", [[], ["--json"], ["--line"]])
def test_a_file_given_twice_is_a_usage_error_that_names_it_and_prints_nothing(tmp_path, capsys, flags):
    path = write(tmp_path / "d" / "a.jsonl", MAIN)
    other = write(tmp_path / "d" / "b.jsonl", MAIN)
    other_spelling = str(tmp_path / "d" / ".." / "d" / "a.jsonl")
    for names in ([str(path), str(path)], [str(path), str(other), other_spelling]):
        assert sc.main([*flags, *names]) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and "a.jsonl" in captured.err and "given twice" in captured.err
        assert "b.jsonl" not in captured.err and "Traceback" not in captured.err
    assert sc.main([*flags, str(path), str(other)]) == 0


def test_a_symlink_to_a_file_already_given_is_given_twice(tmp_path, capsys):
    path = write(tmp_path / "a.jsonl", MAIN)
    (tmp_path / "link.jsonl").symlink_to(path)
    assert sc.main([str(path), str(tmp_path / "link.jsonl")]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "given twice" in captured.err


def _resumed(tmp_path: Path, close: str, firsts: list) -> Path:
    """A session whose last close is stamped CLOSE and that resumed later, with one subagent per stamp in FIRSTS."""
    records = [
        assistant("m1", "model-a", usage(1, 1, 1, 1), stamp=close),
        cost_state(12.5),
        assistant("m2", "model-a", usage(2, 2, 2, 2), stamp="2026-01-02T00:00:00Z"),
    ]
    path = write(tmp_path / "aaaaaaaa-1.jsonl", records)
    for number, first in enumerate(firsts, 1):
        agent = assistant(f"x{number}", "model-b", usage(number, 2, 3, 4), side=True, stamp=first)
        write(tmp_path / "aaaaaaaa-1" / "subagents" / f"agent-{number}.jsonl", [agent])
    return path


@pytest.mark.parametrize("bad", ["yesterday", "2026-01-02T00:00:10", "2026-13-45T00:00:00Z", "00:00:10Z"])
@pytest.mark.parametrize("flags", [[], ["--json"], ["--line"]])
def test_a_subagents_first_stamp_that_is_not_a_timestamp_with_a_zone_fails_loudly(tmp_path, capsys, flags, bad):
    path = _resumed(tmp_path, "2026-01-01T00:00:05Z", ["2026-01-02T00:00:10Z", bad])
    with pytest.raises(sc.LayoutError, match=r"aaaaaaaa-1\.jsonl.*agent-2.*" + bad):
        sc._since_close(sc.read_session(path))
    assert sc.main([*flags, str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and str(path) in captured.err and "agent-2" in captured.err and bad in captured.err
    assert "Traceback" not in captured.err


def test_a_close_stamp_that_is_not_a_timestamp_with_a_zone_fails_loudly(tmp_path, capsys):
    for number, bad in enumerate(["noon", "2026-01-01T00:00:05"]):
        path = _resumed(tmp_path / str(number), bad, ["2026-01-02T00:00:10Z"])
        with pytest.raises(sc.LayoutError, match=r"aaaaaaaa-1\.jsonl.*close.*" + bad):
            sc._since_close(sc.read_session(path))
        assert sc.main(["--line", str(path)]) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and str(path) in captured.err and bad in captured.err


def test_stamps_of_different_fractional_precision_are_split_as_instants_not_as_strings(tmp_path):
    # as strings "05Z" sorts after "05.500Z" ('Z' follows '.'), and "05.500Z" before "05Z"
    path = _resumed(
        tmp_path / "x",
        "2026-01-01T00:00:05.500Z",
        ["2026-01-01T00:00:05Z", "2026-01-01T00:00:05.750Z", "2026-01-01T00:00:05.5Z", "2026-01-01T01:00:05+01:00"],
    )
    assert [a["agent"] for a in sc._since_close(sc.read_session(path))] == ["agent-2"]
    path = _resumed(tmp_path / "y", "2026-01-01T00:00:05Z", ["2026-01-01T00:00:05.500Z", "2026-01-01T00:00:04.999999Z"])
    assert [a["agent"] for a in sc._since_close(sc.read_session(path))] == ["agent-1"]


SYNTHETIC = assistant("s1", "<synthetic>", usage(0, 0, 0, 0))


def test_the_line_leaves_out_a_model_row_of_all_zeros_but_the_block_and_the_json_keep_it(tmp_path, capsys):
    path = write(tmp_path / "aaaaaaaa-1.jsonl", MAIN + [SYNTHETIC, assistant("z1", "model-z", usage(0, 0, 0, 0))])
    session = sc.read_session(path)
    assert sc.cost_line([session]) == (
        "Cost: aaaaaaaa running, main chain model-a in 6 out 8 cache read 10 cache write 12, subagents 0 recorded"
    )
    assert sc.main(["--line", str(path)]) == 0 and "<synthetic>" not in capsys.readouterr().out
    assert sc.main([str(path)]) == 0
    shown = capsys.readouterr().out
    assert "<synthetic> in 0 out 0 cache read 0 cache write 0" in shown and "model-z in 0 out 0" in shown
    assert sc.main(["--json", str(path)]) == 0
    assert set(json.loads(capsys.readouterr().out)["sessions"][0]["main_chain"]) == {"model-a", "model-z", "<synthetic>"}


def test_a_row_is_left_out_by_its_zeros_never_by_the_models_name(tmp_path):
    spoken = assistant("s2", "<synthetic>", usage(0, 1, 0, 0))
    line = sc.cost_line([sc.read_session(write(tmp_path / "aaaaaaaa-1.jsonl", [spoken]))])
    assert line == "Cost: aaaaaaaa running, main chain <synthetic> in 0 out 1 cache read 0 cache write 0, subagents 0 recorded"


def test_a_main_chain_of_zeros_alone_reads_main_chain_none(tmp_path):
    line = sc.cost_line([sc.read_session(write(tmp_path / "aaaaaaaa-1.jsonl", [SYNTHETIC]))])
    assert line == "Cost: aaaaaaaa running, main chain none, subagents 0 recorded"


def test_zero_rows_are_left_out_of_the_since_then_text_and_the_subagents_text_of_the_line(tmp_path, capsys):
    later = [assistant("m3", "model-a", usage(2, 2, 2, 2), stamp="2026-01-02T00:00:00Z"), SYNTHETIC]
    path = write(tmp_path / "aaaaaaaa-1.jsonl", MAIN + [cost_state(12.5)] + later)
    write(
        tmp_path / "aaaaaaaa-1" / "subagents" / "agent-1.jsonl",
        [
            assistant("x1", "model-b", usage(1, 2, 3, 4), side=True, stamp="2026-01-02T00:00:10Z"),
            assistant("x2", "<synthetic>", usage(0, 0, 0, 0), side=True, stamp="2026-01-02T00:00:11Z"),
        ],
    )
    assert sc.cost_line([sc.read_session(path)]) == (
        "Cost: aaaaaaaa resumed, 12.50 USD at its last close (model-a 12.00, model-b 0.50), "
        "since then main chain model-a in 2 out 2 cache read 2 cache write 2, "
        "subagents 1 recorded at least model-b in 1 out 2 cache read 3 cache write 4"
    )
    assert sc.main([str(path)]) == 0
    assert "<synthetic> in 0 out 0 cache read 0 cache write 0" in capsys.readouterr().out.split("since then", 1)[1]
    only_zeros = write(tmp_path / "bbbbbbbb-2.jsonl", MAIN + [cost_state(12.5), SYNTHETIC])
    zeros = assistant("x1", "<synthetic>", usage(0, 0, 0, 0), side=True, stamp="2026-01-02T00:00:10Z")
    write(tmp_path / "bbbbbbbb-2" / "subagents" / "agent-1.jsonl", [zeros])
    assert sc.cost_line([sc.read_session(only_zeros)]).endswith("since then main chain none, subagents 1 recorded")


def test_the_lines_subagents_are_summed_by_model_across_subagents(tmp_path, capsys):
    path = write(tmp_path / "aaaaaaaa-1.jsonl", MAIN)
    agents = tmp_path / "aaaaaaaa-1" / "subagents"
    write(
        agents / "agent-1.jsonl",
        [
            assistant("x1", "model-c", usage(10, 20, 30, 40), side=True),
            assistant("x2", "model-b", usage(1, 2, 3, 4), side=True),
        ],
    )
    write(agents / "agent-2.jsonl", [assistant("y1", "model-b", usage(100, 200, 300, 400), side=True)])
    line = sc.cost_line([sc.read_session(path)])
    assert line == (
        "Cost: aaaaaaaa running, main chain model-a in 6 out 8 cache read 10 cache write 12, "
        "subagents 2 recorded at least model-b in 101 out 202 cache read 303 cache write 404, "
        "model-c in 10 out 20 cache read 30 cache write 40"
    )
    assert sc.main(["--line", str(path)]) == 0 and capsys.readouterr().out.strip() == line


def test_a_cost_record_holding_a_boolean_where_a_number_belongs_is_a_layout_error(tmp_path, capsys):
    def with_model(field: str) -> dict:
        record = cost_state(12.5)
        record["modelUsage"]["model-a"][field] = True
        return record

    cases = {
        "inputTokens": with_model("inputTokens"),
        "cacheCreationInputTokens": with_model("cacheCreationInputTokens"),
        "costUSD": with_model("costUSD"),
        "totalCostUSD": dict(cost_state(12.5), totalCostUSD=True),
    }
    for field, record in cases.items():
        path = write(tmp_path / f"{field}.jsonl", MAIN + [record])
        with pytest.raises(sc.LayoutError, match=rf"{field}\.jsonl.*line 5.*{field}"):
            sc.read_session(path)
        assert sc.main([str(path)]) == 2
        captured = capsys.readouterr()
        assert captured.out == "" and f"{field}.jsonl" in captured.err


def test_a_subagent_file_with_no_assistant_record_is_left_out_of_the_subagents(tmp_path):
    path = write(tmp_path / "aaaaaaaa-1.jsonl", MAIN)
    write(tmp_path / "aaaaaaaa-1" / "subagents" / "agent-1.jsonl", [{"type": "user", "message": {"content": "SECRET-TEXT"}}])
    session = sc.read_session(path)
    assert session["subagents"] == []
    assert sc.cost_line([session]).endswith("subagents 0 recorded")


def test_list_together_with_session_files_is_a_usage_error(tmp_path, capsys):
    path = write(tmp_path / "a.jsonl", MAIN)
    assert sc.main(["--list", "alpha", str(path), "--projects-root", str(tmp_path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "--list takes no session files" in captured.err


def test_projects_root_without_list_is_a_usage_error(tmp_path, capsys):
    path = write(tmp_path / "a.jsonl", MAIN)
    assert sc.main(["--projects-root", str(tmp_path), str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "--projects-root is for --list" in captured.err


def test_a_cost_record_without_model_usage_is_a_layout_error_naming_the_file_and_line(tmp_path, capsys):
    record = cost_state(12.5)
    del record["modelUsage"]
    path = write(tmp_path / "a.jsonl", MAIN + [record])
    with pytest.raises(sc.LayoutError, match=r"a\.jsonl.*line 5.*modelUsage"):
        sc.read_session(path)
    assert sc.main([str(path)]) == 2
    captured = capsys.readouterr()
    assert captured.out == "" and "a.jsonl" in captured.err and "line 5" in captured.err
