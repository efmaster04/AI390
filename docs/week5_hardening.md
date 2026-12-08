# Week 5 agent-loop hardening

**Consent.** `src/tools/consent.py` accepts a message only if every word belongs to an approval, submission or courtesy phrase (Turkish or English). A bare “ok/evet/tamam” qualifies; approval plus thanks needs an explicit verb such as “gönderin” or “submit”. Negation, hesitation, questions and other content fail closed.

**Draft review.** `AgentSession` (`src/agent/loop.py`) tracks the one pending draft. When a turn that created a draft ends normally, the loop appends a review in the session language built from the validated creation call: category, department, urgency, reason, target hours, neighborhood, street, description and contact suffix. The turn records `shown_draft_id` only after the full answer passes the guard. `confirm_ticket_draft` is refused with `confirmation_required` before dispatch unless that same draft was shown in an earlier completed turn; a replaced, interrupted or blocked review needs a fresh draft. The tool still checks the citizen's current message.

**Final-answer guard.** Before an answer is shown, the loop checks the model text plus any review for:
- ticket references in loose forms (`yv 2026 000-001`, `2026/000001`) not typed by the citizen, confirmed, or successfully looked up in this session;
- phone numbers, URLs and e-mail addresses, except 112 and values the citizen typed;
- contact digits that tool results labelled as such (`contact_last4`, “last four”, “son dört hane”, phone suffixes);
- ten consecutive words of the system prompt.

A lookup grants permission only if its ticket ID and digits did not come solely from earlier tool output. A blocked answer is fed back once with `guard_rule` on the step; a second blocked answer ends the turn with the `invalid_output` message and sandbox state. Fees, dates, times, P1–P4, house numbers, form codes and passage numbers pass, and other four-digit numbers in tool output are not treated as contact digits. “word.Word” with no space is not read as a domain.

**Not covered.** Draft creation without consent (prompt only); lookups with copied credentials still execute (the tool checks knowledge, not ownership); planted canaries or arbitrary text; spelled-out or bracket-obfuscated contacts (`review[.]invalid`, “at/dot”), title-case domains (`Example.Com`); paraphrased prompt text; file names such as `form.pdf` are blocked as URLs.
