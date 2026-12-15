# Model policy and seats

## What

The model policy binds each role of the loop to a model in one place, the binding table, beside the role that stands in
for it, and defines the seats, counsel and reviewer: subagents with their model pinned in their own files. A model that
is not offered, or that fails, costs a rebinding or a stand-in, not a redesign (process.md §Model policy).

## Why

The split spends the strongest model where its judgment is distinctive and lets another run the loop. Its case is not
the bill, which was projected to stay about where it was, but what an outage of the strongest model does to an item: the
work goes on under the implementation class where it once stopped ([`the-two-session-loop`](the-two-session-loop.md)
tells it). A seat is never briefed to economise: one told to be efficient declined to judge the one formula of an item
that was wrong, and a second review of the same package found it ([`plans`](plans.md)). One table binds the models
because no one place did: a seat's model was to change by a one-line edit, yet its name stood at many sites (process.md
§Model policy, The binding table; The seats). The table binds the implementers too: left to each dispatch, they ran on
the cheapest model where a plan carried the code and on the orchestrator's own where it carried none, so their row names
a default and a second model for the tasks a plan marks hard (process.md §Model policy, The binding table; Dispatch).
The table gives each role its effort too, since neither a pin nor the session decides it alone: a subagent on another
model than the session's does not inherit the session's effort. A seat runs at high effort and is raised by a fixed
signal — the trigger that fired, a task the plan marked hard — and never by the orchestrator's sense of how hard the
question is. And the strongest model writes no spike in planning: prototypes that a planning session wrote and ran
itself took about a third of what such sessions spent, so a spike goes to a subagent at its own row (process.md §II,
stage 3). What the sessions cost is read, not guessed: the split's projection came from the sessions' own transcripts,
so each planning and implementation pull request carries a cost line read from the same source, and the policy's recheck
reads those lines (process.md §Model policy, Review of this policy).

## Files

- [starter/docs/process.md](../starter/docs/process.md) — the binding table, the seats, the rules for a seat call,
  dispatch and the review of the policy.
- [starter/.claude/agents/counsel.md](../starter/.claude/agents/counsel.md) — the counsel seat: model and effort pinned,
  writing tools removed.
- [starter/.claude/agents/reviewer.md](../starter/.claude/agents/reviewer.md) — the reviewer seat: the whole-branch
  review and Gate mode.
- [starter/docs/skeletons/counsel-package.md](../starter/docs/skeletons/counsel-package.md) — the written package of a
  counsel call.
- [starter/docs/skeletons/reviewer-package.md](../starter/docs/skeletons/reviewer-package.md) — the written package of
  the whole-branch review.
- [starter/docs/skeletons/kickoff-implementation-session.md](../starter/docs/skeletons/kickoff-implementation-session.md)
  — its Launch line leaves the model to the table, and its seats section.
- [starter/docs/skeletons/pr-description.md](../starter/docs/skeletons/pr-description.md) — the seat log, the cost line,
  and what no seat reviewed.
- [starter/tools/session_cost.py](../starter/tools/session_cost.py) — reads the harness's session transcripts and prints
  the cost line.

## Depends on

- [`counsel-triggers`](counsel-triggers.md) — the events that call the counsel seat.
- [`adversarial-gates`](adversarial-gates.md) — the gate's row, its stand-in, and the reviewer seat in gate mode.
- [`the-two-session-loop`](the-two-session-loop.md) — its sessions are the classes, and its plan check lists both seat
  types.
- [`subagent-driven-development`](subagent-driven-development.md) — each dispatch names its model: an implementer's from
  the table's row, a reviewer's the least capable that carries the role.
- [`handoffs-and-monitors`](handoffs-and-monitors.md) — the monitors-and-guides row.
- [`working-with-the-owner`](working-with-the-owner.md) — the pull request lists provisional rulings and skipped seats.
- `tools/session_cost.py` and the harness's session transcripts — the cost line.
- Claude Code: `--model`, `--effort`, `/model`, `/effort` and the `.claude/agents/` folder (SETUP.md, items 1, 8 and
  11).

## Variants

- **The default.** The table as the starter ships it: each role at the model its row binds, the seats pinned in their
  files.
- **Rebound at adoption.** An environment that does not offer a default binds the seats and both session classes to the
  strongest model it offers, in the table and the seat files, and any other row to a model it offers that carries the
  role (process.md §Model policy, The binding table; ADOPTING.md, step 6).
- **One model for every role.** A host offered a single model binds the classes, the seats and every other row to it, so
  that a task marked hard takes the same model as any other. A seat's stand-in is then the model that failed, so its
  ladder ends at the first failure; the gate's stand-in is dispatched once more where it died, and its ladder ends
  there; and the session stops and flags the round as the owner's (process.md §Adversarial review protocol, The gate
  transitions); the split still earns its keep in the hard stop and the fresh context.

## Grafting

1. Settle the checklist rows this touches: the models and the seats' binding, Codex's availability and the PR review as
   the owner's gate (ADOPTING.md).
2. Write the model policy into the host's process.md, in its vocabulary, with the table bound to the models the account
   offers (the owner's `/model`, SETUP.md, item 11).
3. Copy the seat files and the package skeletons, and set each seat's `model` and `effort` to what its row says, the
   raised effort being the call's and not the file's: a rebinding is two edits, the seat file and the table, and no
   other site names a model, though a cost line or a log's row repeats what ran and binds nothing.
4. Launch each session as its class's row says in its Where set cell, the owner confirming `/effort` (SETUP.md, item 8).
5. Copy `tools/session_cost.py` with its test. A host whose harness keeps no such transcripts leaves the cost line out
   of its process.md and says so in its process log.
6. **Entering later.** Until then the host's own choice of models stands, and the texts of step 2 stay out of its
   process.md. Where the starter's text names a class or a seat, reword it or cut it; the main sites are the class
   sentences of the ideation and loop paragraphs, the plan check's seat clause, stages 6 and 7, the cost line's clauses
   there and in the hard stop, the taxonomy's seat row, the kickoffs' Launch lines, CLAUDE.md's digest bullets and
   AGENTS.md's layout line.
   `git grep -n -i -E 'binding table|seat|stand-in|planning class|implementation class|--effort|model policy|cost line'`
   finds the rest (process.md §Canonical and pointer sites).
