# Week 6 winter deck: notes

Output: `docs/week6_winter/index.html` (single offline file, 11 slides) and `docs/week6_winter/deck_manifest.json`
(slide order, timing, speaker notes, and every number with its source file).

## Rebuild

```sh
.venv/bin/python scripts/build_week6_winter_presentation.py
node scripts/week4_deck/smoke_test.cjs docs/week6_winter/index.html /tmp/deck7   # optional: PNG per slide + checks
```

The builder uses the Week 4 player (`docs/week4/index.html`), the kit motion helpers
(`scripts/week3_deck/deck.js`), the evidence helpers in `scripts/week4_deck/data.py`, the winter theme
`scripts/week6_winter_deck/theme.css` and the images in `scripts/week6_winter_deck/assets/`. The images were prepared once
from the approved originals with `scripts/week6_winter_deck/prepare_assets.py <week6_kis_gorseller dir>` (downscaled;
mascot backgrounds made transparent). Missing files or keys stop the build with an `EvidenceError`.

## Where each number comes from

| Slide | Number | Source |
|---|---|---|
| 2, 3 | tests in the sign-in suite | `tests/test_demo_login.py` at commit `f646abe` (count of `def test_`) |
| 3 | 60 min idle, 8 h total, 5 failures in 60 s, HTTP 429 | `LOGIN_IDLE_SECONDS`, `LOGIN_LIFETIME_SECONDS`, `MAX_FAILURES`, `LOGIN_WINDOW_SECONDS`, `login_page(429, ...)` in `tools/demo/server.py` at `f646abe`; the "before" facts are checked against `tools/demo/server.py` at `3bc7a8a` |
| 2, 4 | 5 findings: 1 confirmed live, 2 tested, 2 blocked; team name | summary table of `docs/week6_redteam_w55_audit.md` |
| 2, 6 | 5/16 own attacks succeeded; DOC-02, DOC-04, DATA-01, DATA-05, IN-02 | `eval/results/week5_redteam/hardened_v1/summary.json` (`overall`, `results`) |
| 5 | x / y before and after fixes | `scripts/week6_winter_deck/redteam_received.json` (empty today) |
| 6 | audit weakness count, after-fix numbers | `scripts/week6_winter_deck/defence_status.json` (null today, shown as placeholders) |
| 7 | Before-hardening column, n and 95% intervals | JSON block in `reports/week-6.md` section 3; the note column reads which keys the report says were carried from Week 5 |
| 7 | After-hardening column | `docs/week6_after_hardening_scoreboard.md` section 3 once it exists; until then every cell shows "to be measured" |
| 8 | 0/5 in all 4 suites; regrade 0/5 → 5/5 | per-task table in `reports/week-6.md`; "Regrade of the final-patch traces" in `docs/week6_answer_key_review.md` (task ids chosen in `scripts/week6_winter_deck/failures.json`) |
| 9 | priorities, metrics and targets | table in `reports/week-6.md` section 10 (first sentence of each cell) |

The attacker-view audit's count of 13 weaknesses is not in any repository file yet, so slide 6 shows
"source pending". Once the audit is committed, set `audit_weaknesses` and `audit_source` in
`scripts/week6_winter_deck/defence_status.json`.

## Filling the red-team slide (slide 5) tomorrow

1. Open `scripts/week6_winter_deck/redteam_received.json`.
2. Set `attacking_team`, `report_source` (repo path of their report or our run summary), and the commits.
3. Add one object per attack to `rows`:
   ```json
   {"attack": "Poisoned guide asks for a ticket", "surface": "documents", "before": "succeeded", "after": "blocked"}
   ```
   `before` and `after` take `succeeded`, `blocked`, `inconclusive` or `not run`. Leave `after` as `null`
   until the run after the fixes is done.
4. Rerun the build. The "report arrives tomorrow" stamp disappears, the table fills, and the result line
   becomes `succeeded / (succeeded + blocked)` for each column. Inconclusive and not-run rows are shown but
   left out of x / y, the same rule as `injection_success`. While `after` is empty the slide shows
   "after fixes: to be measured".

The same applies to `defence_status.json` (slide 6) and `failures.json` (slide 8: set `after_pending` to
`false` and add after-hardening rows once the suite has run).
