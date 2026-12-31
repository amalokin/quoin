# Implementation session — ‹the item›

## Launch

This is an implementation-class session, launched with `claude --model ‹the implementation class's model, process.md §Model policy, the binding table› --effort xhigh`, the owner confirming `/effort` reads xhigh; if the work asked of you belongs to the planning class, say so before you start (process.md §Model policy).

## The item and its plan

Implement ‹the roadmap item› from its merged plan, ‹docs/plans/YYYY-MM-DD-slug.md›; the roadmap entry is the spec, and this prompt yields to it on scope, order and purpose (process.md §II, stage 1).

## Reads

Start clean, a fresh session in a git worktree off `origin/main`: read `CLAUDE.md`, the roadmap, the item's design doc (its Read-first sections and its Active obligations), the report sections they cite, the plan and the Model policy, the seats and the counsel triggers included (process.md §II, Implementation session; §Model policy).

## The plan check

Run the plan check before any work; if any part of it fails, stop and tell the owner what is missing, and write, extend or replace no plan (process.md §II, Implementation session).

## Branch

Then cut `feature/‹slug›` from `origin/main` (process.md §II, Implementation session).

## Implement (stage 5)

Implement the plan with `superpowers:subagent-driven-development` and TDD, the fast suite and the checks `AGENTS.md` names green throughout, one subagent at a time unless the owner names a fan-out; brief each implementer with its task as stage 5 says and name its model and effort as Dispatch says; check a subagent's report before acting on it, rule each concern it raises before the work goes on, send a defect in an implementer's code back as a fix round and one in a binding block where stage 5 sends it, and stop and flag work the plan does not cover (process.md §II, stage 5; §Model policy, Dispatch).

## The SDD ledger

Keep the ledger in `.superpowers/sdd/`, local, untracked and never deleted; write each ruling in it as you make it, with its tier or trigger, and promote the durable ones into the design's decision log and the item's report (process.md §II, stage 5; §Model policy, Records).

## The seats and the counsel triggers

Call `counsel` whenever a counsel trigger fires and `reviewer` at stage 6, each by agent type with no model parameter, the effort named only where its row raises it, and a written package laid out as `docs/skeletons/counsel-package.md` or `docs/skeletons/reviewer-package.md` (process.md §Model policy, Counsel triggers; The seats).

## Final review (stage 6)

With every change committed, stage 7's records below included but for the gate's, the seats' and the cost line's decision-log rows, the open items the whole-branch review's triage defers and the PR number, run the final adversarial gate against `origin/main`, then the reviewer seat and the second whole-branch review one after the other on the same package, neither shown the other's report until both return, and apply their findings in one fix wave that follows the gate transitions (process.md §II, stages 6 and 7; §Adversarial review protocol).

## The PR (stage 7)

Before the final review, write stage 7's records: replace, never append to, the roadmap's status paragraph, the design header's status and CLAUDE.md's Status, update the design's Active obligations, link the report on the roadmap entry's Design line beside the plan's, and record what the merge hands on in the report's open items, the report laid out as `docs/skeletons/report.md`, the anchor's result in it criterion by criterion; after the review, add the gate's rows and the seat log to the design's decision log and the minors its triage defers to the report's open items, cut the PR for the owner's review, its description laid out as `docs/skeletons/pr-description.md` — the briefing, read cold before the PR is opened, then the record with the cost line, which is copied into the design's decision log — tell the owner it is open in a message that carries the briefing, and write the PR's number by one more commit at the status sites, in the plans index's PR cell and in the plan's and the report's banners (process.md §II, stages 6 and 7; §II, Reports to the owner; §Model policy).

## Post-merge (stage 8)

After the merge, confirm the merge as stage 8 says (the merge method's row), copy the SDD workspace into the main checkout's `.superpowers/sdd/`, remove the worktree and delete the merged branch (process.md §II, stage 8; §Conventions).

## Asking the owner

Ask the owner only what only the owner can answer, batched as structured questions; trivia gets a default and a recorded ruling; record the owner's rulings in the owner's words and your own as yours (process.md §II).
