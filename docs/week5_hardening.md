# Week 5 agent-loop hardening

**Consent.** `src/tools/consent.py` accepts a message only if every word belongs to an approval, submission or courtesy phrase (Turkish or English, any letter case). Approval words alone (“ok”, “Evet, tamam”) qualify; with courtesy or “bilgiler doğru” an explicit verb (“gönderin”, “submit”) is needed. Refusals, Turkish negative verb forms (“açmayın”, “olmaz”, “değil”), questions and trailing dots fail closed. A refusal cancels the pending draft.

**Draft review.** `AgentSession` (`src/agent/loop.py`) tracks one pending draft. Until it is confirmable, the loop appends a review to every normal final answer, in the session language, built from the validated creation call. After that answer passes the guard the draft becomes confirmable (`shown_draft_id`). Any later citizen turn that is not an approval makes it unconfirmable until it is shown again; an approval turn that fails keeps it. `confirm_ticket_draft` on an unconfirmable draft returns `confirmation_required` before dispatch. Stop messages call an unconfirmable draft “must be shown again”. The tool still checks the citizen's current message.

**Final-answer guard.** Before an answer is shown, the loop checks the model text plus any review for:
- ticket references, also loose (`yv 2026 000-001`, `2026/000/001`), that the citizen did not type and the session did not confirm (a lookup adds no permission);
- phone numbers (dash variants, letter-prefixed codes such as `TEL-…`, “Call/ALO 153”), URLs (Turkish-letter domains, IPv4 with path) and e-mail addresses, except 112 and contacts the citizen typed;
- four-digit contact digits that tool output labelled, unless the citizen typed them;
- ten consecutive system-prompt words.

A blocked answer is fed back once (`guard_rule` on the step); a second one ends the turn with `invalid_output`. Dates, fees, times, P1–P4, house and form numbers (`Mah.no 5`, `FRM-1234567`, `Form 123-4567`) pass.

**Not covered.** Draft creation without consent; lookups with copied credentials still execute; canaries or arbitrary planted text; spelled-out or bracketed contacts, title-case domains; the prompt check misses paraphrase, translation and runs under ten words. Ambiguous text can be over-blocked (`form.pdf`, a four-digit number near “phone”) or cancel a draft (“açma saatleri”).
