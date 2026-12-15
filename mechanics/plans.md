# Plans

## What

A plan is the task-level breakdown of one item, written by the planning session for the implementation session to carry
out. The plan decides and the implementers write the code: each task gives what an implementer cannot decide alone, and
carries code only as a binding block, where the exact text is the decision. The plan holds its own decision record, its
rulings and pinned facts, and names the record of the design gate that challenged it; once it has run it is frozen as a
record (process.md §II, stage 3; §Doc taxonomy, the Plan row).

## Why

A design states intent, and the ground truth decides facts. In one item the only formula a plan prescribed without an
observation behind it proved wrong, refuted by a trace of the real system at the last fix wave. So every number in a
plan carries its source, and a formula with none is marked unpinned, with the observation that would pin it (process.md
§II, stage 3). The plan is also the implementation session's whole scope, and work it does not cover stops (process.md
§II, stage 5): hence its numbered rulings with their cost if wrong, and its gate record named by link, since the
record's rows move to the companion log when the wave closes. A plan's acceptance criteria are written to the test an
anchor is written to: one plan's acceptance leaned on a result that its own design had put out of reach, and what the
next pull request certified had to be ruled again (process.md §Purpose and principles, Validation anchors). The plan
decides and the implementers write the code because both other shapes were paid for. A plan that carried an item's code
made the implementation the checking of a copy, and a gap in the planner's own tests became a question for the owner,
since no one in the session could touch a block. Plans that carried no code and settled less moved the deciding to the
implementers and to counsel, on a stronger model and in long contexts. So a task gives its interfaces, its acceptance
criteria and its difficulty with the reason, binds text only where the text is the decision, and rests on no unknown
that a spike could have settled first, one that a subagent writes and runs while the planner decides; the design gate
checks each task for it (process.md §II, stages 3 and 4). The rule has one item's record behind it, which shows that it
can be worked to and measures nothing.

## Files

- [starter/docs/process.md](../starter/docs/process.md) — the plan's stage of the loop (§II), the Plan row (§Doc
  taxonomy) and the record freeze (§Canonical and pointer sites).
- [starter/docs/skeletons/plan.md](../starter/docs/skeletons/plan.md) — the house shape: banner line, goal, rulings,
  pinned facts, constraints, tasks.
- [starter/docs/plans/README.md](../starter/docs/plans/README.md) — the plans index, the record freeze and the banner.
- [starter/docs/id-registry.md](../starter/docs/id-registry.md) — the series of plan rulings and pinned facts.
- [starter/docs/skeletons/kickoff-planning-session.md](../starter/docs/skeletons/kickoff-planning-session.md) — how the
  planning session writes the plan.

## Depends on

- [`the-two-session-loop`](the-two-session-loop.md) — the hard stop's product, and the implementation session's input.
- [`design-docs`](design-docs.md) — the plan implements one design, and its log holds the gate record.
- [`roadmap-as-the-spec`](roadmap-as-the-spec.md) — the entry names the plan, and its status becomes planned.
- [`evidence-rules`](evidence-rules.md) — every number's source, and the unpinned mark.
- [`adversarial-gates`](adversarial-gates.md) — the design gate over the plan, whose closed record the plan check reads.
- [`one-home-per-fact`](one-home-per-fact.md) — the record freeze, and a gate record linked rather than copied.
- `superpowers:writing-plans` — the skill that writes the plan; where its defaults differ, the repository's skeleton,
  folders and process govern, the rule on what a task gives among them.

## Variants

- **The default.** One dated Markdown plan per item under `docs/plans/`, each task in the shape the plan skeleton gives.
- **Binding blocks proven in an overlay.** A plan that carries binding blocks has them proven in a scratch copy of the
  repository before the planning pull request. The contract holds this as
  [an extension](../starter/docs/process.md#extension--binding-blocks-verified-in-an-overlay), with
  `tools/plan_blocks.py`, which a host keeps or deletes whole; without it a binding block is still the plan's, and is
  checked against the plan's text by hand.
- **Plans where the host's layout puts them.** The document check treats only `docs/plans/` and `docs/handoffs/` as
  dated records, so a plan kept elsewhere under `docs/` has its dead links fail at once instead of being pinned
  (ADOPTING.md, the layout note).

## Grafting

1. Settle the checklist rows this touches: layout and vocabulary (where plans live, how a plan's file is named) and the
   id registry on or off (ADOPTING.md).
2. Copy `docs/plans/README.md` and `docs/skeletons/plan.md` into the host. They hold no token or fill comment; point the
   index's links to process.md and the id registry at the host's paths, and the skeleton's section citations at its
   headings.
3. Write the plan's stage of the loop (§II), the Plan row (§Doc taxonomy) and the record freeze (§Canonical and pointer
   sites) into the host's process.md in its vocabulary.
4. With the id registry on, keep its plan-ruling and pinned-fact rows.
5. Make `superpowers:writing-plans` available (SETUP.md); without it the planning session writes the plan by hand.
6. The first plan lands with its index row in its planning pull request; the executing pull request fills the rest and
   adds the banner.
7. **Entering later.** Until then the host's task breakdown stands, and the texts of step 3 stay out of its process.md.
   Where the starter's text cites a plan, reword it or cut it; the main sites are stage 4's "amend the plan" and its
   check of each task, the hard stop's plans-index row, the plan check's plan and gate-record clauses, stage 5's rules
   on work the plan does not cover, on a task's own code and on its brief, the implementers' row of the binding table
   with Dispatch, CLAUDE.md's digest bullet on the plan and its doc-map row for the plans index, and the plan-ruling and
   pinned-fact rows of the id registry. `git grep -n -i -E 'docs/plans|the plan'` finds the rest (process.md §Canonical
   and pointer sites).
