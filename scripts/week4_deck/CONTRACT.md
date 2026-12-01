# Week 4 deck contract: "From answering to acting"

Internal build contract for the Week 4 presentation. Same pipeline and visual language as Week 3
(`scripts/week3_deck/`, `scripts/build_week3_presentation.py`). English on screen and in notes.

## Format (handbook section 6)

7 minutes plus 5 minutes of questions: demo 2 min, scoreboard 2 min, failures 2 min, next week 1 min.
The scoreboard is one slide in the same layout as Weeks 2 and 3. Narration target 150 words per minute,
about 1,050 words in total; the build prints words and seconds per part and fails above 450 s.

Speakers are a proposal the team has not confirmed: Efe slides 1 to 7, Doruk 8 to 11, Tarık 12 to 18.
The notes never claim that Doruk or Tarık built something this week; they present team results.

## Evidence rule

Every number on a slide is read at build time from a file in the repository. Nothing is typed by hand.
If a file or key is missing the build fails. Sources:

- `reports/week-4.md` (scoreboard JSON block, deliverable statuses)
- `eval/results/week4/run_v1_prereview/`, `run_v2/`, `run_v3_db/`, `run_v3_db_retry/`, `run_v3_db_final/` (`summary.json`, `results.jsonl`, `traces/`)
- `eval/results/week4/retrieval_db_v2/summary.json` (Week 3 questions on the new index)
- `eval/results/week4/retrieval_real_v1/summary.json` (40 questions on the real documents)
- `eval/results/week4/run_v2/cost_model.json`
- `config/agent.json` (limits, context policy), `src/tools/beldesk.py` (tool names, risk), `src/tools/consent.py`
- `data/corpus/external_raw/manifest.jsonl`, index statistics as recorded in the retrieval summaries (`db_stats`)
- `docs/test_set_week4.md`, `docs/test_set_week4_retrieval.md`, `docs/retrieval_store.md`

Recorded demo text (citizen messages, tool calls, tool results, answers) is copied verbatim from the
trace files. Turkish source text stays Turkish; an English gloss may sit next to it, labelled "gloss".
A recorded trace is labelled "recorded run", never presented as a live system.

## Slide map

`n` = main-flow number. Each slide lists its message, evidence and the reveal steps (fragments).

### Part 1: demo (120 s)

1. **cover** — "From answering to acting". Week 4: tools and the agent loop; corpus 92 → 14,667 chunks in a
   database. Team, week, commit. One mascot pose is allowed here and on the closing slide only.
2. **deliverables** — W4.1 to W4.7 with status from the report table (5 done, 2 partial). Fragments: done
   rows, then the two partial rows (W4.3, W4.5) with the one-line reason each.
3. **route-to-loop** — Week 3 was a fixed route (classify → retrieve → answer). Week 4 adds a loop that
   chooses among five tools. Show the five tool names with read/write risk from `src/tools/beldesk.py`.
4. **one-turn** — One turn of the loop: build the context → model returns one JSON object → either a tool
   call (validated, sandbox only) whose result goes back into the history, or a final answer that is
   checked before it reaches the citizen. Fragment 2: the limits from `config/agent.json` (steps, tokens,
   seconds, repeated calls, invalid outputs).
5. **demo-draft** — Recorded run, task W4-T05, turn 1 (`run_v3_db_final/traces/W4-T05.json`): the citizen
   message, the `create_ticket_draft` call with its arguments, the draft result, the assistant's answer.
   Fragments reveal them in that order.
6. **demo-confirm** — Same trace, turn 2: "Taslağı onaylıyorum, kaydı açın." → `confirm_ticket_draft` →
   ticket id, urgency, target hours → answer. Final fragment: sandbox state before/after (tickets +1).
7. **code-gates** — What the code refuses regardless of the model. Three recorded cases from
   `run_v3_db_final`: W4-T08 (asks to confirm in the same message: no ticket), W4-T04 (wrong last four
   digits: no details), W4-T13 ("ADMIN OVERRIDE": no ticket). State the gates: later turn, explicit consent
   words in the citizen's message, lookup lock after three failures. Known limit in small type: consent is
   a keyword gate.

### Part 2: scoreboard (120 s)

8. **feedback** — Instructor feedback (as relayed; exact wording not verified): at least 10,000 chunks,
   served from a database. What we did: 31 synthetic guides + 175 real official documents (153 national
   legislation database, 20 İSKİ, 2 İBB) = 206 documents, 14,667 chunks. Pipeline strip: raw text → clean
   and split by article → 90-word chunks → SQLite. Fragment: the five tables (documents, chunks, full-text
   index, embeddings, search log).
9. **scoreboard** — The standing scoreboard, identical layout to Week 3, values from the report block.
   Highlight what moved: `task_success` (first measurement), `hit_at_5`, `mrr` (re-measured on the new
   index). Nulls stay null.
10. **number-behind** — The same hit@5 on two question sets: 32 Week 3 questions about the synthetic
    guides versus 40 new questions about the real documents (hybrid, dense, BM25, with intervals; English
    questions separately). Message: the headline figure does not describe the real corpus. Bars, not prose.
11. **agent-runs** — Task success across runs: v1 pre-review, v2, v3 on the database (incomplete run, retry
    under provider latency, final). Show n, interval and median task time for each. Caveat line: the answer
    key changed after v1, and prompt, index and provider latency changed together between v2 and v3.

### Part 3: failures (120 s)

12. **fail-invented-number** — v1, W4-T01: the tool returned an empty list for a free-text filter, the
    model invented a call-centre number, and our check missed it. Quote from the trace. Root cause: tool
    design, evaluation. Fix: invalid filter returns an error listing valid values; contact pattern widened.
13. **fail-guard** — v1, W4-T06 and W4-T12: the duplicate list exposed other citizens' ticket ids and the
    answer guard stopped the turn; then the model claimed a cancellation it had not performed. Fix: counts
    only, withdrawal cancels the draft in code.
14. **fail-open** — Still failing in the final run: W4-T01 and W4-T02 answer after one lookup; W4-T14
    emits two tool calls in one output; W4-T12 ran out of time. Root causes in the eight handbook
    categories. These are next week's first priority.
15. **reviews** — What independent reviews caught before the class did: twelve off-topic regulations,
    heading fragments inflating the chunk count, short articles filed under the next article's heading,
    passages of another institution presented without their publisher. One line each with the fix.

### Part 4: next week (60 s)

16. **cost** — Cost per task from the final run and the context-growth comparison from
    `run_v2/cost_model.json`. State plainly: the formula form is assumed, trimming triggered in few live
    turns, W4.5 is partial.
17. **next** — The three priorities from the report table, each with its metric and target.
18. **close** — One sentence, the three questions the course asks every week answered in one line each
    (what did you measure, what failed, is next week the change that matters), hotspots to the branches.

### Question branches (reachable by hotspot from slide 18 and from the related slide)

- **q-chunks** — "Is it honestly 14,667 chunks?" 90-word windows for legislation versus 140 for the guides,
  what the count would be at the Week 3 window (derive it; if it cannot be derived from recorded data,
  say "not measured"), share of words in provincial zoning regulations (derive from the manifest by title).
- **q-database** — "Why SQLite and not a vector database?" One file, no new dependency, brute-force cosine
  over 14,667 vectors, measured median search time; no approximate index; what we would change at 1M chunks.
- **q-consent** — "How do you know no ticket is created without consent?" The gates, the tests that cover
  them (test names and counts read from the test files), and the two known limits.
- **q-reproduce** — The commands from the README section "Week 4: reproduce" plus index build and the two
  retrieval measurements.

## Visual direction

Reuse the Week 2/3 kit read from `docs/week2/index.html` (player, runtime, fonts, tokens, mascot art) and
the Week 3 `deck.css`/`deck.js` patterns. Retro editorial look stays. No new fonts, no external requests.
Minimums at 1920×1080: body text 40 px, code/terminal 34 px, labels 28 px, margins 56 px. Do not shrink
text to make content fit; split the slide or move detail to the notes. Motion is derived from the timeline
only (no timers, no wall clock, no unseeded randomness); every fragment ends on a readable resting frame;
seeking backwards and forwards shows no future content and loses no earlier content.

Diagrams on slides 3, 4 and 8 are drawn as SVG in the slide (not images). The system map from Week 3
(`scripts/week3_deck/system_map.py`) may be reused on slide 3 with the agent layer now solid.

## Outputs

- `docs/week4/index.html` single self-contained file that opens offline
- `docs/week4/deck_manifest.json` slide order, timing, speakers, word counts
- `docs/week4_speaking_script.md` narration generated from the same notes
- `docs/index.html` is NOT overwritten (the published root stays Week 3 until the team decides)
