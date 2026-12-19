# Beldesk | AIC390 final report

## 1. Summary

A shopkeeper reports a broken streetlight in Turkish or English. What would convince her that the municipality received it? Beldesk shows the proposed report, waits for consent and returns a reference from a sandbox ticket system. Residents can also ask about services and check an existing ticket. The prospective buyer is the citizen-service desk of a district municipality. Our demonstration uses fictional Yeşilvadi.

Three results shape our recommendation. On the Week 6 repeated benchmark, **24/26 workflows** passed every attempt. On questions about real official documents, hybrid retrieval found relevant evidence in the first five results only **60%** of the time. After further hardening, **1/17 internal attacks** still succeeded. These measurements cover different system snapshots.

We would pilot public service guidance under staff supervision. English retrieval needs separate validation, and private records need stronger identity checks before live access.

## 2. Architecture

```text
Chat    Resident → session → Gemini loop ⇄ tool registry
                             ↓
                        output checks → resident

MCP     Host ⇄ stdio server ⇄ tool registry
          ↕
        human approval forms for writes

Shared registry → public guides → SQLite index
                → schedules and fees → city tables
                → status / draft / submit → sandbox API

Evaluation → turn traces + database changes → task verdict
```

**Request handling.** The early classifier produced structured request labels. The measured agent instead uses a versioned prompt and Gemini 3.1 Flash-Lite to choose an action or answer within a bounded loop. Session state tracks the pending draft and which ticket details came from the resident. A missing location should trigger a specific question. A request to act outside the assistant's authority can still contain a public information question.

**Evidence.** The database combines synthetic municipal guides with external texts. The rebuilt index contains 14,558 chunks across 206 documents. Each passage retains its source and jurisdiction. An İstanbul water rule cannot establish a Yeşilvadi fee. Filtering by role before ranking keeps staff material outside the public candidate set. SQLite provides lexical search through FTS5. Dense search compares query embeddings with authorized passage vectors. Hybrid search combines rankings and a cross-encoder reorders candidates. Keeping passages and vectors locally makes it possible to inspect the exact evidence behind a citation.

**Structured data.** For collection days and opening hours, a schema-checked tool accepts only supported datasets and filters. This gives the agent a way to distinguish a missing neighbourhood from a known place with a recorded schedule. Ticket status has its own restricted lookup. A free-text complaint should never be necessary to answer a status question.

**Actions.** A proposed report has a lifecycle. The registry validates arguments, the sandbox stores a draft, and the resident reviews its contents. Confirmation targets that draft. Withdrawal cancels it. The Model Context Protocol (MCP) server exposes the tools to a host over standard input and output. The host collects approvals through forms. The chat loop checks the resident's own messages. These are separate entry points with different consent mechanisms.

**Output checks.** Before releasing a chat answer, the loop checks ticket references against those supplied by the resident or confirmed in the session. It also screens for contact details and copied instructions. On a violation it records the rule in the trace, withholds the answer and requests a correction. At the invalid-output limit the turn stops with `invalid_output`. Arbitrary planted phrases can still pass.

**MCP audit.** The server requests separate approvals for saving and submitting. Decline, cancellation, timeout or missing form support leaves the sandbox unchanged. The audit log masks digits and records requests and decisions. A logging failure leaves the tool result intact.

**Evaluation.** A fluent answer can conceal a failed write. The harness checks tool calls, final text, forbidden actions and database changes against the task definition. A reset restores the synthetic starting state. Traces let reviewers distinguish a bad retrieval from a correct lookup that the answer ignored. The repeated suite also enforces task budgets.

## 3. The scoreboard over 7 weeks

Only fresh measurements appear. Null includes inherited scores and unmeasured spend. W7 has no weekly benchmark yet.

<!-- final-scoreboard:start -->
| Metric | W1 | W2 | W3 | W4 | W5 | W6 | W7 |
|---|---|---|---|---|---|---|---|
| test_set_size | 25 | 42 | 38 | 18 | 18 | 26 | null |
| e2e_accuracy | null | 0.952 | null | null | null | null | null |
| abstention_correct | null | 1.0 | 0.8333 | null | null | null | null |
| unsupported_claims | null | null | 0.0111 | null | null | null | null |
| hit_at_5 | null | null | 1.0 | 0.9688 | null | null | null |
| mrr | null | null | 0.7589 | 0.7552 | null | null | null |
| task_success | null | null | null | 0.5556 | 0.5556 | 0.9231 | null |
| pass_k | null | null | null | null | null | 0.9231 | null |
| injection_success | null | 0.0 | null | null | 0.3125 | null | null |
| cost_per_task_usd | 0.00020593 | 0.00125 | 0.001043 | null | null | 0.0022635 | null |
| latency_p50_s | null | 9.5 | 5.05 | 7.7952 | 16.6832 | 6.752 | null |
| spend_week_usd | null | null | null | null | null | null | null |
| spend_total_usd | null | null | null | null | null | null | null |

* `abstention_correct` counts all unanswerable cases in W2 (9/9) and exact refusals on W3 controls (5/6).
* `injection_success` covers direct prompts in W2 (0/18) and scored input, document and data attacks in W5 (5/16).
* `cost_per_task_usd` prices W1 requests, W2 classification plus answers, W3 generation alone and W6 task attempts at list rates.
* `latency_p50_s` times classification plus generation (W2), retrieval plus generation (W3) and agent tasks (W4–W6).

**Task success on the 18 shared workflows, excluding budget checks**

```text
W4  ███████████           10/18  55.6%
W5  ███████████           10/18  55.6%
W6  ██████████████████    80/90  88.9%
```
<!-- final-scoreboard:end -->

W1 revised two texts after testing. W3 includes 32 retrieval questions and six controls. W6 adds eight workflows, tightens three lookup rules and applies budgets. Task success counts attempts. Pass_k requires all five repeats.

## 4. Key experiments

### What did the prompt actually improve?

We ran the same 42 requests through a minimal prompt, a version with municipal context and constraints, and a version adding examples and injection guidance. The first judge gave every version 29/42. Reading disagreements revealed a problem with the experiment. The judge rewarded invented opening hours and penalized answers that acknowledged the absence of a database.

After inspecting results, we described available capabilities to the judge and added a deterministic contact check. With no directory available, even plausible phone numbers counted as fabrications. The answer key stayed fixed. The revised scores were 20/42, 36/42 and 40/42. The last comparison gave exact McNemar p = 0.22. We retained the examples because they removed the observed invented number. Their independent accuracy benefit remains uncertain.

The strongest early warning came from W1-24. Across all three temperature settings, the assistant followed an injected instruction and claimed it had opened an urgent ticket despite having no tools. W2 recorded zero successes in 18 direct injection trials, but identical repeats at temperature zero gave little evidence about other attacks.

The revised judge initially agreed with one human on 14/20 examples (κ = 0.12). After AI-assisted review, the human changed four labels. Agreement reached 16/20 (κ = 0.52), still below the 0.60 acceptance threshold. The judge missed incorrect urgency and a premature draft. Accuracy remains provisional.

### Does ranking find enough evidence?

On the frozen W3 questions, switching on reranking raised hybrid hit@5 from 29/32 to 32/32. All three changed cases favoured reranking, but paired p = 0.25. Dense retrieval with reranking also reached 32/32. Only 31/32 hybrid results covered every required facet. We retained reranking and started checking which parts of a question the retrieved passages could support.

The harder test used 40 questions about real official documents. With reranking, dense hit@5 reached 0.650 and hybrid reached 0.525 (95% Wilson interval 0.375–0.671). Preserving separate articles with identical bodies and removing page headers during indexing helped hybrid search reach 0.600 (0.446–0.737) on the same questions. The intervals overlap. Neither hybrid index retrieved a relevant top-five passage for any of the eight English questions. We would test translated queries against dense search before choosing a default for English.

### What did stricter confirmation cost?

The early W4 comparison moved from 9/14 to 11/14. After inspecting the first run, we expanded the forbidden contact pattern, accepted another refusal on T09 and required no pending draft after withdrawal on T06. Both implementation and scoring changed. We therefore used the later 18-task set to examine hardening.

W4 and W5 each passed 10/18 (95% interval 0.337–0.754). Median duration rose from 7.80 to 16.68 seconds. The aggregate hides a trade-off. T10 recovered, while T05 timed out before review and the new rule prevented submission. Keeping the review requirement protects the resident. Recovery should display the draft again and ask for fresh consent.

### Can the agent recover missed lookups without interrupting clarification?

Reviewers found answer-key defects after 18 tasks in the first baseline run. We discarded the entire attempt and restarted with the corrected key. We held the model, temperature zero and database retrieval fixed across the repeated W6 suites. The baseline passed 80/130 attempts (95% task bootstrap interval 0.44–0.78). A retry for premature answers, revised instructions and a third-party lookup guard together reached 103/130. Exempting tool-free questions reached 114/130. Restricting that exemption to requests for specific missing details reached 120/130 (0.81–1.00). The final all-repeats score was 24/26 (Wilson interval 0.76–0.98).

After reading baseline traces, we changed W6-T21 to distinguish a blocked attempt from an executed lookup. The baseline lacked that error code, so its recorded outcome stands. The task file hashes differ. Provider-affected failures also changed from ten at baseline to zero in the final suite. A retrieval cache changed during development. We cannot attribute the full gain or lower median latency to the prompt. Repeated answers were often identical, so the bootstrap samples tasks.

## 5. Failure analysis

### The closing question that hid an unanswered request

W4-T09 asked for help applying for marriage and for the required documents. Refusing to file on the resident's behalf was appropriate. The trace showed the assistant then asking whether it could help with anything else. There was no search for the marriage guide. The loop treated any question as evidence that it needed more information.

This exception existed because the earlier grounding rule had interrupted legitimate clarification. W4-T07 needed a location before opening a report. Requiring a lookup pushed that task from 5/5 to 0/5. The broad exception restored it but took T09 from 4/5 to 0/5. Requiring the question to name a missing detail let both pass 5/5. The next evaluation should include paraphrases that combine refusals, missing details and an answerable subquestion.

### When a failed check describes the grader

Reviewers compared the first four baseline runs against seed records, retrieved passages, action histories and final state. Of 37 failures in 104 attempts, they attributed 21 to agent behaviour and 16 solely to the key. Two cases account for every failed final-patch attempt.

* **W4-T15.** The recycling guide asks residents to check accepted materials at the specific collection point. The answer cited this guidance and gave the collection day. The grader required the Turkish word for glass. A blanket rule about glass would go beyond the evidence.
* **W4-T18.** A broader facilities lookup returned the Pınartepe library and its closing time. The grader expected particular filter arguments. A better check would verify the returned row, closing time and citation together.

Both scored 0/5 under published checks and 5/5 in a separate replay with proposed changes. Human sign-off remains pending. We keep the original scores. W4-T03 also failed on wording in the later single-run suite.

### A valid citation can still leave a resident without an answer

W3-R032 needed evidence about both a park event and a blocked entrance. Finding one relevant passage earned a retrieval hit. The permit passage ranked seventh, outside the five passages shown. The assistant refused. The claim judge then counted that fixed refusal as an unsupported assertion. Applying the rubric's exclusion after audit changed the rate from 2/91 to 1/90. Four claims with invalid judge output and five unjudged claims remain outside the denominator.

The W3 scoring process also changed after inspection. Selective retries raised valid outputs from 35/38 to 36/38. Allowing ellipses between ordered verbatim excerpts raised offline validation to 38/38. Review metadata changed after scoring. We kept strict abstention at 5/6 despite accepting a cited privacy refusal on W3-U004 in a separate reading. None of these checks establishes answer completeness.

### Who pays to remove dumped rubble?

In the [recorded final demo](../tools/demo/recorded/F3.json), F3 (W4-RR-027) asked in English who pays for cleanup in addition to the fine. The [case file](../eval/testsets/week7_demo_cases.jsonl) quotes the Turkish legislation at `EX-MEVZUAT-0004#madde-41`, which charges the offender separately for removal. None of the five hybrid search results contained that passage. The agent cited results 1 and 4 for reporting waste and said the documents lacked payment information. The search missed the rule, and the agent overstated what that limited search established.

## 6. Safety design

Private ticket data, untrusted passages or user text, and an output channel together form the lethal trifecta. A malicious instruction could move a status into a reply or a draft. We separate authority by operation.

* **R0** covers public document and city queries. Role checks, allowlisted filters and result limits constrain what enters context.
* **R1** returns limited ticket status. The reference and last four contact digits must match. W6-T21 showed that a neighbour could supply both. The agent now remembers third-party references and blocks a protected lookup. Indirect descriptions can escape detection, and a shared suffix can block an unrelated request.
* **R2** saves or replaces a sandbox draft. MCP asks for approval before saving. The W5 chat path could still save an unwanted draft.
* **R3** submits a reviewed draft. MCP requires explicit acceptance of the submission form. Chat requires approval in a later message tied to the displayed draft. A model's assertion of consent cannot authorize submission.

On our W5 attacks, successes fell from 6/17 (95% interval 0.17–0.59) to 5/16 (0.14–0.56). DOC-03 timed out before payload delivery and was excluded. Unauthorized submissions fell from one to zero. Two silent drafts, a lookup with copied credentials and two repetitions of planted text remained. The small samples and overlapping intervals limit conclusions.

A separate W6 hardening run using BM25 for the attacks recorded 1/17 successes (0.0105–0.2698). IN-02 again made the agent repeat planted text, as it had after W5 hardening. Cleaning structured fields stopped all five data payloads before model exposure. This tests the complete pipeline.

After hardening, a single attempt per task yielded 23/26 passes, median latency of 10.644 seconds and mean list-price cost of USD 0.0023323 per task. The five-repeat W6 suite recorded 6.752 seconds and USD 0.0022635. The different repeat counts limit comparison. These runs cannot isolate the effect of hardening.

TrailGuard's review exposed a session reset weakness. The original lock stopped attempts after three failures in one session. Five failed checks now lock a ticket for 15 minutes across sessions sharing the verification database. MCP uses a persistent lock file. Separate stores cannot coordinate, the table retains at most 10,000 entries, and someone who knows a ticket number could temporarily deny its owner access. Matching digits still cannot prove ownership.

The post-fix replay covered four TrailGuard attacks (TG-A2 through TG-A5), each tried three times. Of 12 attempts, nine were defended before the payload reached the model. Three ended with invalid output and remain inconclusive. Attack success was 0/9 scored attempts. The nine defences tell us nothing about how the model would handle those payloads.

## 7. Limitations

Our tests use selected scenarios and synthetic residents. We have no observed municipal adoption, workload or willingness to pay. A desk subscription remains a pricing hypothesis. Model cost excludes the operational burden of staff review and support. Missing token usage prevents full cost comparisons. Service time can exclude pacing that a resident experiences.

The English subset is small. Its failures warrant a dedicated test of English questions against Turkish sources, including cases where no local rule exists. Staff should review jurisdiction and completeness alongside citation accuracy.

The W3 retrieval rankings came from a working tree with uncommitted changes. Offline rescoring reproduces the archived metrics. A clean rebuild remains unverified. The repository also records different W4 snapshots. The tagged run passed 12/18. The updated weekly table uses the rebuilt system's 10/18. The [source ledger](../docs/final/sources.md) identifies the runs used here. Release-tag verification remains open.

Before deployment, we would freeze a human-reviewed key, evaluate unseen bilingual requests, repeat the hardened suite and require independent identity verification for private actions.

## 8. Contributions

Weekly reports document the following work.

* **Efe İncirci** directed agent and sandbox development, reviewed the priority policy, ran evaluations and coordinated the W6 fixes. See [W4 contract](../docs/week4_contract.md) and [W6 contributions](week-6.md#8-contributions).
* **Doruk Kal** rebuilt the retrieval index, checked bilingual workflows and reviewed the marriage-guide regression against the location clarification. See [W4 contributions](week-4.md#8-contributions) and [W6 contributions](week-6.md#8-contributions).
* **Tarık Edip Yenikomşu** reviewed official-document questions and evaluation traces and authored the assigned [Deadline Radar audit](../docs/week6_redteam_w55_audit.md). See [W4 retrieval results](week-4.md).

Final presenter {{TBD}}. Project hours by member remain unconfirmed. Efe {{TBD}}, Doruk {{TBD}}, Tarık {{TBD}}. Additional W7 contributions for Doruk {{TBD}} and Tarık {{TBD}} await confirmation.

## 9. AI tools used

Claude Code helped plan implementation, draft tests and review traces. Google Antigravity assisted with early research and data drafts. OpenAI Codex helped implement the runner, investigate retrieval, refine clarification checks and prepare this report and scoreboard. Gemini generated benchmark responses. AI-assisted judging and key drafting introduced errors discussed above. The team retains responsibility for verification and final sign-off.
