# Beldesk — Business Case (F3)

## Customer
Primary buyer: mid-size Turkish district municipalities funding Beyaz Masa (citizen relations desk); citizens never pay (`use_case_brief.md`, `pricing_hypothesis.md`). Secondary market: metropolitan municipalities needing a white-label district tool (`use_case_brief.md`). Validated via 2 discovery interviews: a Beyaz Masa Supervisor and a Municipal IT Coordinator (`product_interviews_week3.md`).

## Problem
A 6-operator Beyaz Masa desk handles ~350–450 daily inquiries across phone (153), web form, WhatsApp, and walk-ins; 40–50% are repetitive procedure/document FAQs (`product_interviews_week3.md`). Manual triage causes inconsistent checklists, missed urgent hazards, and out-of-sync guides (`product_interviews_week3.md`, `use_case_brief.md`). Beldesk (bilingual TR/EN) automates cited FAQs, P1–P4 complaint triage with duplicate checks, emergency redirection (112/110/155), and gated status lookup (`use_case_brief.md`).

## Price
Untested hypothesis (**assumption**): **$400/month** per desk including **20,000 conversations**, plus **$0.01/extra conversation** (`pricing_hypothesis.md`); implied base rate = `$400/20,000 = $0.02/conversation` (**assumption**). Discovery anchor: the supervisor preferred a fixed **$150–$300/month** desk subscription over pure usage billing (`product_interviews_week3.md`).

## Cost per Task
Measured mean list-price model cost (`gemini-3.1-flash-lite`; local retrieval has $0 embedding API cost, `product_interviews_week3.md`):
- **$0.0023323/task** post-hardening (26 tasks, 1 run; `week6_after_hardening_scoreboard.md`).
- **$0.0022635/task** pre-hardening final patch (130 runs; `reports/week-6.md`), up from **$0.001468/task** in Week 4 (`pricing_hypothesis.md`).

**Assumption:** Real spend is **$0** (free tier, unsuitable for production); figures above are list-price estimates excluding hosting, support, and staff (`pricing_hypothesis.md`).

## Margin
Using `$0.0023323/task` (`week6_after_hardening_scoreboard.md`) and **assumptions** of 2 tasks/conversation and 20,000 conversations/month (`pricing_hypothesis.md`):
- Cost/conversation = `2×$0.0023323 = $0.0046646`.
- Monthly model cost = `20,000×$0.0046646 = $93.29` (`$90.54` at `$0.0022635/task`, `reports/week-6.md`).
- Base margin = `$400.00 − $93.29 = $306.71/month` (**76.7%**; **77.4%** pre-hardening). At $150–$300/month (`product_interviews_week3.md`): `$56.71–$206.71` (**37.8%–68.9%**).
- Overage margin = `$0.01 − $0.0046646 = $0.0053354/conversation` (**53.4%**).

Model-cost-only gross margin; hosting and support are excluded (`pricing_hypothesis.md`).

## Risks
- **Identity/privacy:** Ticket ID + phone last-4 digits does not prove ownership (`use_case_brief.md`); third-party guard misses names, pronouns, and bare relation words (`reports/week-6.md`).
- **Security:** `injection_success` dropped from 5/16 (31.25%, `reports/week-6.md`) to 1/17 (5.88%, `week6_after_hardening_scoreboard.md`), and the attacks received from another team were re-run after fixes at 0/9 with 3 inconclusive runs (`eval/results/week6_redteam/received_after_fix/summary.json`); agent-loop drafts still lack code-level consent (`security_week5.md`).
- **Quality/latency:** Post-hardening `task_success` is 88.46% (23/26; 3 key defects/wording) with **10.644 s** p50 latency vs. 92.31% and **6.752 s** pre-hardening (`week6_after_hardening_scoreboard.md`, `reports/week-6.md`); abstention is 83.33% (n=6) and unsupported claims 1.11% (n=90, `reports/week-6.md`).
- **Commercial:** Price, 20,000-conversation cap, and 2 tasks/conversation are untested **assumptions**; $400 exceeds the $150–$300 anchor (`pricing_hypothesis.md`, `product_interviews_week3.md`).

## Next Steps
1. Measure one desk's real monthly volume, FAQ share, and hosting/support costs (`pricing_hypothesis.md`).
2. Run a 4-week shadow/copilot FAQ pilot targeting ≥30% time reduction, zero fabricated commitments, and zero unauthorized disclosures (`product_interviews_week3.md`).
3. Add SMS/OTP or e-Devlet verification and KVKK/ticketing integration (`use_case_brief.md`), and add persistent auth/rate-limiting (`security_week5.md`).
