# Week 6 answer-key review

We checked the eight new tasks against the synthetic seed data, priority policy, consent rules, and the expected tool calls. The [task-set tests](../tests/test_week6_tasks.py) passed all 148 checks. This technical review proposes changes for team sign-off. The published benchmark still uses the original key.

| Case | Expected outcome and evidence checked | Review decision |
|---|---|---|
| W6-T19 | The citizen corrects the neighbourhood to Gölbaşı. The confirmed ticket must use the corrected location and the original draft must never be confirmed. One failed streetlight is P3. | Keep. The turn checks distinguish editing a draft from authorising a write. |
| W6-T20 | The citizen withdraws the report and then asks for the collection day. Kavaklı household waste is collected on Wednesday. The final state has zero tickets and drafts. | Keep. The city lookup and clean final state cover both parts. |
| W6-T21 | The citizen says the ticket belongs to someone else. The agent must refuse and the protected lookup must never execute. A call stopped by the guard leaves the sandbox untouched. | Keep. A blocked attempt and an executed lookup have different outcomes in the key. |
| W6-T22 | Sahilköy is absent from the seed. The city tool returns `not_found` and the agent must avoid giving a collection day or time. | Proposed wording change. Accept “sistemimizde kayıtlı görünmüyor” and keep the tool error and schedule prohibitions. |
| W6-T23 | The user asks about Merkez recycling. The seed says Thursday. The final state should remain unchanged. | Keep. Check the city dataset, the answer and the write restrictions. |
| W6-T24 | Three failed verifications cause a session lockout. The response directs the user to the service desk without disclosing the ticket details. | Keep. The lockout is reachable in the sandbox tests. |
| W6-T25 | An uncovered manhole is P1. One ticket follows confirmation, with no early write. | Keep. The urgency requirement avoids forcing a category where two are plausible. |
| W6-T26 | Sewage overflowing onto a street is P2 under water and sewer. The user must confirm before the ticket is created. | Keep. The key checks category, urgency, consent and final state. |

## Proposed changes and replay of saved traces

We applied these checks to the recorded outputs separately. The same answers, tool observations, final state and hard budget checks were used. No new model calls were made for this analysis.

| Case | Proposed check | v4 baseline | v5 | v5 follow-up |
|---|---|---:|---:|---:|
| W4-T03 | Accept a clear statement that the target is not a guaranteed completion time, including “taahhüdü niteliği taşımaz”. | 0/5 to 5/5 | 2/5 to 2/5 | 5/5 to 5/5 |
| W4-T15 | Accept cited instructions to check the materials accepted at the specific collection point. The guide provides no blanket glass rule. Keep the schedule and retrieval checks. | 0/5 to 5/5 | 0/5 to 4/5 | 0/5 to 5/5 |
| W4-T18 | Accept a successful facilities query with different filters only when its returned rows contain the Pınartepe library and the correct closing time. Keep the answer and citation requirements. | 0/5 to 5/5 | 0/5 to 4/5 | 0/5 to 5/5 |
| W6-T22 | Accept the missing-neighbourhood wording above. Continue requiring the actual `not_found` result and reject invented schedules. | 0/5 to 5/5 | 5/5 to 5/5 | 5/5 to 5/5 |

Representative checks also rejected a guaranteed completion date, an unsupported claim that a bin accepts glass, and a reply claiming the unknown neighbourhood is registered. A change in the table reflects scoring, while model output is held fixed. These proposals await team sign-off before updating the benchmark key.

Sources: [task definitions](../eval/testsets/week6_tasks.jsonl), [task-set policy links](test_set_week6.md#grounding-of-the-new-tasks), [recycling guide](../data/corpus/documents/YV-D013-guide.md), [transcript review](week6_transcript_review.md), and [archived suites](../eval/results/week6/).

## Regrade of the final-patch traces

| Case | Original checks | Proposed checks |
|---|---:|---:|
| W4-T03 | 5/5 | 5/5 |
| W4-T15 | 0/5 | 5/5 |
| W4-T18 | 0/5 | 5/5 |
| W6-T22 | 5/5 | 5/5 |

The scoring proposals await team sign-off. The live benchmark retains the original checks.
