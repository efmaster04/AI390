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
* `cost_per_task_usd` prices W1 requests, W2 classification plus answers, W3 generation alone, and W6–W7 task attempts at list rates.
* `latency_p50_s` times classification plus generation (W2), retrieval plus generation (W3) and agent tasks (W4–W7).

**Task success on the 18 shared workflows, excluding budget checks**

```text
W4  ███████████           10/18  55.6%
W5  ███████████           10/18  55.6%
W6  ██████████████████    80/90  88.9%
```
<!-- final-scoreboard:end -->
