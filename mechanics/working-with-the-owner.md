# Working with the owner

## What

The owner is the reviewer and the decision-maker, and the loop spends the owner's attention only where nothing else can
answer: a session asks the owner only what only the owner can answer, its reports put the substance first and the
process second, and what the owner rules is written into the repository in the owner's own words (process.md §II, the
opening and stage 8; §II, Reports to the owner).

## Why

The owner's review is the one gate no session can stand in for, and the owner's time is the loop's scarcest input. Three
corrections shaped the rules. Pull request descriptions thick with internal labels and ruling ids were called obtuse,
and the contract asked for plain words at the top of a report. That did not hold. In the descriptions that followed,
more than half the text, by its headings, was the process's own record — the gates, the reviews, the rulings, the cost —
and where a result led, it led in the record's words. For about one report in three the owner had to ask what had been
done or what it meant, and each time the answer fitted in one message. A note in a session's memory did not hold either:
the next report was written as before. So a description opens with a briefing for an owner who comes to it cold, the
record sits folded below it, a fresh reader reads the briefing before the owner does, and the message that says the pull
request is open carries it (process.md §II, Reports to the owner). And a bundle of asks, some needing more research, was
sent back to be unbundled: in a briefing each ask stands alone, with its options and the recommendation, or the word
that there is none, and the owner's practice of one decision to an ask goes further than the contract does (see
Variants). A ruling made in chat lands in the repository because a rule that lives only in an assistant's memory is how
rules get lost (process.md §II, stage 8; §Purpose and principles). Whose words a record holds was paid for three times.
A fragment kept in place of the owner's answer led a plan to another reading of it. A session's default, accepted with
the rest, stood as the owner's constraint until the owner called it arbitrary. And a clock that a plan had added by
itself stopped a session the owner had not expected to stop. So the owner's rulings are quoted, a session's are recorded
as the session's, and a rule of session conduct that a plan adds is listed as new (process.md §II, the opening; §Model
policy, Records).

## Files

- [starter/docs/process.md](../starter/docs/process.md) — the loop's opening on asking, the paragraph on reports to the
  owner and stage 8 on chat rulings (§II), the plain reading (§Canonical and pointer sites) and the note on memory
  (§Purpose and principles).
- [starter/docs/skeletons/pr-description.md](../starter/docs/skeletons/pr-description.md) — the briefing's seven
  sections and the record's five, the rulings made in the owner's place among them.
- [starter/docs/skeletons/cold-read.md](../starter/docs/skeletons/cold-read.md) — the brief for the reader who reads a
  briefing cold.
- [starter/docs/skeletons/kickoff-implementation-session.md](../starter/docs/skeletons/kickoff-implementation-session.md)
  — the closing "Asking the owner" section, which the planning kickoff has too.
- [starter/CLAUDE.md](../starter/CLAUDE.md) — the digest bullets on asking and on reports.
- [starter/docs/roadmap.md](../starter/docs/roadmap.md) — the owner's open items in "Now and next", and the standing
  decisions.

## Depends on

- [`the-two-session-loop`](the-two-session-loop.md) — the hard stop's description, the paragraph on reports, stage 8's
  rulings.
- [`roadmap-as-the-spec`](roadmap-as-the-spec.md) — the owner's open items, and the standing decisions a chat ruling can
  become.
- [`design-docs`](design-docs.md) — the decision log, where a chat ruling lands.
- [`model-policy-and-seats`](model-policy-and-seats.md) — a provisional ruling or a skipped seat is listed in the pull
  request for the owner, and the cold reader runs on the least capable model that carries the role.
- [`one-home-per-fact`](one-home-per-fact.md) — memory is a pointer, a rule lives in the repository, and a briefing's
  figure is a plain reading of a claim whose home is elsewhere.
- `gh` — the pull request description; a harness that dispatches subagents — the cold read.

## Variants

- **The default.** One owner, whatever the title, whose review of the pull request is the merge gate (process.md
  §Conventions; §Purpose and principles).
- **One decision to an ask.** The contract has each ask of a briefing stand alone, with its options and the
  recommendation, or the word that there is none. It does not say that a question holds one decision only, or that the
  session and its reviewers have first tried to settle it: a host that wants either adds it to its process.md and log.
- **Reviewers beside the owner.** At work, the service's owner answers the asks while the host's reviewers or code
  owners approve the pull request, and their approval is the gate (ADOPTING.md, the checklist's row on the PR review).
- **No subagents.** The cold read needs a reader who was not in the session. A host whose harness dispatches none leaves
  the cold read out of its process.md and says so in its log.

## Grafting

1. Settle the checklist row on the PR review as the owner's gate: who answers the asks, and who approves a merge
   (ADOPTING.md).
2. Write the loop's opening on asking, the paragraph on reports to the owner and stage 8's rule on chat rulings (§II),
   with the plain reading (§Canonical and pointer sites), into the host's process.md, in its vocabulary.
3. Copy `docs/skeletons/pr-description.md` with its sections nested inside the headings of the host's pull request
   template, the briefing first and the record folded below it, and leave the template's own file as it is (ADOPTING.md,
   Path B); a host whose owner wants the sections in that file edits it by the host's own rules. Copy
   `docs/skeletons/cold-read.md` beside it.
4. Copy the "Asking the owner" section into the host's kickoffs, with their lines on the pull request, and the digest
   bullets on asking and on reports into CLAUDE.md.
5. End "Now and next" with the owner's open items, as the roadmap skeleton does.
6. Tell the sessions where a chat ruling lands: the next pull request that touches the design, in its decision log or
   the standing decisions.
7. **Entering later.** Until then the host's own way of asking and reporting stands, and the texts of step 2 stay out of
   its process.md. Where the starter's text sends a report or an ask to the owner, reword it or cut it; the main sites
   are the hard stop's description sentence, the paragraph on reports to the owner, the records of the model policy
   (§Model policy), CLAUDE.md's digest bullets on asking and on reports, AGENTS.md's pull request line, the kickoffs'
   sections on the pull request and on asking, and the roadmap's open items.
   `git grep -n -i -E "only what only the owner|briefing|cold read|plain reading|owner's open items|in the owner's place|in the owner's words"`
   finds the rest (process.md §Canonical and pointer sites).
