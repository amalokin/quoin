# ‹The PR's title, in the commit style (process.md §Conventions): a squash merge makes it the commit's subject›

*For a planning or an implementation PR, a survey's and an adoption's: the briefing first — the seven sections below, a section with nothing to say left out — then the record, the five sections after them, folded; a small change's description is one paragraph and none of this (process.md §II, Reports to the owner; §Small-change lane).*

*The briefing is for an owner who comes to it cold, as the PR is opened; it selects, and is no second copy of the report or the plan — a list of every task, every check or every ruling is the record's; it says no more than the record does — a statement keeps its record's limits, exceptions and counts and who did what, and says "every", "only" or "nothing" only where the record does — and it is in everyday words; a yardstick, not a limit: a large item's briefing reads in about five minutes, and most are shorter (process.md §II, Reports to the owner).*

## What this is

*The item and its upshot in a few sentences the owner could stop after: what it answers or builds, why now, what came before it, and how it ended — done, part done or failed — with the main result in a clause; a term the briefing needs is defined where it first appears, here or later (process.md §II, Reports to the owner).*

## What was done

*What exists now that did not, in everyday words — the parts the owner will meet or build on, not every file or task; for a measurement, what was measured, on what and how, and in a sentence or two how the method itself was checked; in a planning PR, what will be different once the plan is built, stage by stage and not task by task, what building it costs with what is priced and what is not, what it leaves out, and the choices that shape the result (process.md §II, Reports to the owner; the hard stop).*

## What was found

*The findings that bear on what the item claims or on what the owner decides, the most important first — a handful, not all — each in a sentence or two, a plain reading with a pointer to the record that holds the exact claim and the caveat that changes it beside it; in a sentence, whether the anchor passed and what that certifies; then how sure, a short paragraph of its own, with the caveats that bear on more than one finding; in a planning PR, what the session's reads and spikes found that shaped the plan; for something visible the heading reads "What it does now" and shows it, a screenshot or a before and an after (process.md §II, Reports to the owner; §Canonical and pointer sites; §Purpose and principles).*

## What it means

*For the project, in a few sentences: what this unlocks or blocks, and what is known now that was not (process.md §II, Reports to the owner).*

## What's next

*The next session or step and what this PR hands on to it, in a few sentences; the list of everything handed on is the report's, in its open items (process.md §II, stage 7; §Roadmap upkeep).*

## What I need from you

*Each ask standing alone — what is asked, why and by when, the options, what each costs, the recommendation or that there is none, whether it blocks the merge; then, a line each, the rulings made without the owner, the session's or a seat's, that change what the item does, claims, costs or leaves out, and, in a planning PR, each rule of session conduct the plan adds to process.md's, marked new; last, in a sentence or two, what a merge without comment does — what lands, which asks take their default, what stays open (process.md §II, the opening; Reports to the owner; §Model policy, Records).*

## How it was checked

*Short: first, a line each, whatever weakens the merge — a gate that did not approve, a change no gate round read, a review that did not run, a failing test — or that nothing does; then, in a sentence or two, which gates, reviews and tests ran and how each ended; the five sections below are the record, which sits under this one in one folded block, a `<details>` element whose summary reads "The record" (process.md §II, Reports to the owner; §Adversarial review protocol, The gate transitions).*

## Test evidence and gates

*The anchor's result criterion by criterion, each headline verbatim with its label; each command run with its outcome; each gate that ran with its stage, scope, job id, rounds and verdict; and the cold read, how many reads and what each changed (process.md §II, stages 6 and 7; Reports to the owner; §Adversarial review protocol, Waiting on a job; §Canonical and pointer sites).*

## Rulings made in the owner's place

*The tier-1 rulings on open questions and the orchestrator's dismissals, each with its reason, a default taken under a blanket approval among them and, in a planning PR, each rule of session conduct the plan adds, marked new; a reading of a value from a committed source is listed, not reviewed (process.md §Model policy, Records; §II, the opening).*

## Seat log

*The seat log, as Records defines it, with each provisional ruling and skipped seat (process.md §Model policy, Records; Rules for a seat call).*

## Cost

*The cost line for the item's sessions, as `tools/session_cost.py --line` prints it; only a planning or an implementation PR carries one; any other — a small change, a chore PR, an adoption's — has none (process.md §Model policy, Review of this policy).*

## Open and ungated

*What no seat reviewed, each change made after a gate's cap as ungated with its scoped re-review, any inline work that belonged in the loop, and anything still open as the owner's (process.md §Model policy, The binding table and The cap; §Adversarial review protocol, The gate transitions; §Small-change lane).*
