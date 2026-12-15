# Runbook — the codex adversarial-review gate

*The rule is [process.md](../process.md) §Adversarial review protocol. How a session runs the codex gates — the design
gate at stage 4, the final gate at stage 6, the document-review variant — through the plugin runtime from Bash, and
what running them teaches about focus texts, dead rounds and usage windows. The durations and quotas it names are
typical observations, not limits.*

## 1. The invocation

```
git fetch origin                                     # first, every time
tools/codex_gate.sh FOCUS_FILE --base origin/main    # the usual base; Scopes names the base of each gate
tools/codex_gate.sh FOCUS_FILE --base <sha>          # a re-gate: the base the gate transitions give
```

The launcher is a bash script: run it directly, as above, never under the interpreter of the repository's Python tools.
Which base each gate takes, why each names one and what a gate reads (committed history only) are the protocol's
([process.md](../process.md) §Adversarial review protocol, Scopes; §II, Checkouts). The launcher runs nothing without
`--base`, and takes no option but that and `--cwd`. A detail the protocol leaves out: the companion's own default is the
local `main` (the plugin strips `origin/` from `origin/HEAD`), and a worktree cannot move that branch while the shared
checkout holds it.

The launcher resolves the plugin's versioned path at run time: `$CODEX_PLUGIN` when set, else the newest
`~/.claude/plugins/cache/openai-codex/codex/*/`. Its usage also names `--cwd DIR`, the companion's own option, passed
through to review DIR instead, which a session running its own checkout's launcher never needs.

Run the launcher in the harness's background mode and wait on the job as the protocol says (Waiting on a job). The
companion blocks the foreground until the job registers (over two minutes on a large branch) and `--background` still
tails the job, so the verdict block is at the end of the launch output. The companion's `result` command prints the
latest job's result and `status --all` lists the jobs; both are run as
`node <plugin>/scripts/codex-companion.mjs <command>`.

The focus text lives in a file (the scratchpad is fine) because a worktree-isolated session's harness refuses long
inline commands ([worktree-sessions.md](worktree-sessions.md) §3 lists what it refuses). The file carries no dash-led
token (the protocol's The gate package): the companion tokenizes arguments it gets as one quoted string, as the
plugin's slash command passes them, and a test command quoted in the text, `python -m pytest`, once became the model
flag ("The 'pytest' model is not supported"); write "as the pytest module, in module mode" instead. A dash-led token is
a hyphen followed by a letter (quotes, backslashes or more hyphens may sit between), at a line start or after
whitespace, a quote or a backslash; a hyphenated word, a list bullet and an em dash are not one. The launcher refuses
such a file, though it passes the options and the focus text as separate arguments, the text after `--`, so that a path
with a space stays whole.

## 2. The focus text

What the focus text carries is the protocol's ([process.md](../process.md) §Adversarial review protocol, The gate
package; the skeleton is [docs/skeletons/gate-focus.md](../skeletons/gate-focus.md)). Beyond the mandatory reads and the
questions, ask for the findings in priority order, say "open what the list under Mandatory reads names, in as few
commands as you can, and nothing else unless a finding needs it", and end with "END WITH A VERDICT; run the tests at
most once". A design gate on a plan with a binding block gets a code review of it: the companion loads the block into an
in-memory copy and runs read-only probes, so the plan must state the behaviour as the block does it.

On a **re-gate**, add "do not reopen confirmed areas unless the fix broke them" to what the package already carries
(the protocol's The gate package): a focused round takes a few minutes where a first round on a large branch takes
about twenty minutes. A fix that adds an assumption (a date, a default, a lookahead) gets probed the next round; state
the invariant and make the input required instead. A fix that makes something happen "at once" must list the readers
of the changed state and refresh each.

The **document-review variant** opens with "Document review, not a code diff: read … at <absolute path>" and a
numbered review charter (correctness of named claims first, then skipped steps, then structure); it works for a
document on `main` or committed on the branch, named by its absolute path in the worktree. The launcher weighs only
what stands under `## Mandatory reads`, so the document is an item of that list too, by the same path.

The codex sandbox runs no tests ("execution outside the sandbox" required): run the covered tests yourself and record
it in the log row. A check the gate greps for that has documented exceptions needs them named in the focus text, or
the gate reports them as false hits.

## 3. Rounds, dead rounds and the usage window

Codex usage is metered in a window of some hours, and a handful of full reviews of a large branch can exhaust it; a
round can die during its run ("You've hit your usage limit … try again at HH:MM") or on "model at capacity"
("Selected model is at capacity"), usually at launch, before it has captured anything. A dead round is not a verdict.
Whether it counts and what runs in its place are [the gate transitions](../process.md#the-gate-transitions); what this
runbook adds is the harvest. The launch log still holds every `[codex] Assistant message captured: …` line and the
reasoning summaries: read them all, judge each as a finding, verify the hinted ones yourself, and record in the round's
row that the round was cut short.

**Why the package is weighed.** The tool sends everything it has opened again at every step, so what a round spends is
about its context times its steps, and a wide package is paid for at each of them. A re-gate on a fix spends about a
quarter of what a first round does, and the widest rounds two to three times as much, which can be a whole window;
rounds on large diffs died on the limit about twice as often as rounds on small ones. The default cap is under half the
size of wide packages that died so. A brief that names paths is not yet small: one that called itself lean listed about
four times the cap, and died. What a round spends differs by model and by plan, so a repository sets its cap from its
own rounds (section 4).

**What the launcher does.** Before anything is spent it runs `tools/gate_package.py check`, which adds up the list under
`## Mandatory reads` (the protocol's The package's size; with no list it takes the whole diff) and refuses one over 240
KB, naming the largest reads. The companion sends the diff from the base whole when it is at most two files and 256 KB,
whatever the list says, and the launcher's figure leaves that out. The launcher then asks the CLI for the allowance
left, which spends nothing, and refuses, with exit 3, a round that needs more than is there; every other refusal is exit
2, for the package, and is the orchestrator's to fix. Another plan has another window: `GATE_READS_KB` sets the cap and
`GATE_NEED_PERCENT` the share of the short window that a full list is taken to need, 20 by default and 0 to turn that
refusal off. An allowance that cannot be read refuses nothing, and is said; a package that cannot be weighed is never
sent, unless `GATE_UNMEASURED=1` says so on a host with no Python to weigh it.

**Cutting a list that is over.** Take generated files, data, lockfiles and whole reports out first; then name sections
by their lines (`docs/design.md:120-260`) in place of whole documents; then give the tool the code whose failure would
cost most with its tests, and the stand-in the rest. The two run one after the other or side by side, on the same
questions, as two parts of one round (the gate transitions). Other sessions share the window, and a round they starve is
an ordinary dead round; the list is kept small so that no round starves itself.

Size the rounds to the work. A final gate can run beside the last task's review, since a gate job is a background job
and not a subagent ([process.md](../process.md) §Model policy, Dispatch). When two rounds in a row find lifecycle
corners in a mechanism described in prose, simplify the mechanism rather than patch the case.

## 4. Recording a round

Every round is a dated row in the design's decision log (or its companion log once the wave is closed): the scope, the
package's size, what the stand-in read in the tool's place, the allowance before the round, as the launcher prints it,
and after, as `{{INTERPRETER}} -I tools/gate_package.py allowance` does, any other cap or share it ran under, or that it
ran unmeasured, with the reason, the verdict and each finding's severity. Those figures are what a repository sets its
own cap from. How each finding is judged and logged, and that the review is advisory input and never an auto-apply, are
the protocol's ([process.md](../process.md) §Adversarial review protocol, Judging and Advisory); what follows the round
— whether a fix wave earns another round, what counts toward the cap, what replaces a round that died — is [the gate
transitions](../process.md#the-gate-transitions). Who is told the job id, and when, is the protocol's Waiting on a job.
