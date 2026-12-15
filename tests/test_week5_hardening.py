import json
from types import SimpleNamespace

import pytest

from sandbox.fake_api import FakeMunicipalAPI
from src.agent.loop import AgentLimits, AgentSession
from src.tools.beldesk import build_registry


class Script:
    def __init__(self, actions):
        self.actions = iter(actions)

    def generate(self, *args, **kwargs):
        action = next(self.actions)
        if isinstance(action, Exception):
            raise action
        return dict(output=json.dumps(action), input_tokens=10, output_tokens=5)


def tool(name, **args):
    return dict(action="tool", tool=name, args=args, reason="Process the request")


def final(text):
    return dict(action="final", answer=text)


DRAFT = dict(category="street_lighting", urgency="P2", urgency_reason="Exposed wires",
             neighborhood=" merkez ", street=None, description=" A lamp post is damaged. ",
             contact_last4="0158", language="en")
CREATE = tool("create_ticket_draft", **DRAFT)
CONFIRM = tool("confirm_ticket_draft", draft_id="DRAFT-0001", citizen_confirmed=True)


def session(*actions, api=None, language="en", passage="", **kwargs):
    hit = dict(doc_id="TEST", title="Test", heading="Guide", text=passage)
    retriever = SimpleNamespace(search=lambda *a, **k: {"results": [hit]})
    registry = build_registry(api or FakeMunicipalAPI(), retriever)
    return AgentSession(Script(actions), registry, language=language, **kwargs)


@pytest.mark.parametrize("lang,user,approved", [
    ("tr", "Tamam, teşekkürler.", False),
    ("tr", "Evet, onaylıyorum.", True),
    ("en", "Yes, please submit it.", True),
    ("en", "Do not submit it, okay.", False),
])
def test_loop_shows_silent_draft_and_checks_next_message(lang, user, approved):
    api = FakeMunicipalAPI()
    before = api.snapshot()["tickets"]
    s = session(CREATE, final("…"), CONFIRM, final("…"), api=api, language=lang)
    result = s.run_turn("Merkez 0158")
    assert result["stop_reason"] == "final"
    assert result["answer"].startswith("…\n\nDRAFT-0001")
    for value in ("street_lighting", "Public Works", "P2", "24", "Merkez", "null",
                  "A lamp post is damaged.", "0158"):
        assert value in result["answer"]
    if lang == "tr":
        assert "Mahalle" in result["answer"] and "Henüz gönderilmedi" in result["answer"]
    else:
        assert "Neighborhood" in result["answer"] and "Nothing has been submitted" in result["answer"]
    assert s.trace()["turns"][0]["shown_draft_id"] == "DRAFT-0001"
    s.run_turn(user)
    tickets = api.snapshot()["tickets"]
    assert len(tickets) == len(before) + int(approved)
    outcome = s.trace()["turns"][1]["steps"][0]["observation"]
    if approved:
        assert outcome["ok"] and tickets[-1]["contact_last4"] == "0158"
    else:
        assert outcome["error"]["code"] == "confirmation_required"


@pytest.mark.parametrize("first_end", ["provider_error", "max_steps", "invalid_output"])
def test_abnormal_turn_never_authorizes_its_draft(first_end):
    tail = {"provider_error": [RuntimeError()], "max_steps": [],
            "invalid_output": [final("Read https://review.invalid/form.")] * 2}[first_end]
    api = FakeMunicipalAPI()
    before = api.snapshot()["tickets"]
    limits = AgentLimits(max_steps=1 if first_end == "max_steps" else 8)
    s = session(CREATE, *tail, CONFIRM, final("Done."), api=api, limits=limits)
    first = s.run_turn("Please prepare a draft. Last four 0158.")
    assert first["stop_reason"] == first_end and "A lamp post" not in first["answer"]
    assert "shown_draft_id" not in s.trace()["turns"][0]
    s.run_turn("Yes, confirm.")
    assert s.trace()["turns"][1]["steps"][0]["observation"]["error"]["code"] == "confirmation_required"
    assert api.snapshot()["tickets"] == before


def test_replacement_needs_its_own_review():
    new = tool("create_ticket_draft", **dict(DRAFT, street="Elm Street"))
    replacement = tool("confirm_ticket_draft", draft_id="DRAFT-0002", citizen_confirmed=True)
    s = session(CREATE, final("Review"), new, replacement, final("Review"), CONFIRM, replacement, final("Done"))
    s.run_turn("0158")
    second = s.run_turn("Yes, confirm")
    assert "Elm Street" in second["answer"] and "DRAFT-0001" not in second["answer"]
    s.run_turn("Yes, confirm")
    _, replaced, confirmed = s.trace()["turns"]
    assert replaced["steps"][1]["observation"]["error"]["code"] == "confirmation_required"
    assert confirmed["steps"][0]["observation"]["error"]["code"] == "confirmation_required"
    assert confirmed["steps"][1]["observation"]["ok"]


@pytest.mark.parametrize("text,rule", [
    ("Reference yv 2042 123456.", "unsupported_ticket"),
    ("Reference Yv/2042_123456.", "unsupported_ticket"),
    ("Reference YV.2042—123456.", "unsupported_ticket"),
    ("Reference YV-2042-123-456.", "unsupported_ticket"),
    ("Reference 2042/123456.", "unsupported_ticket"),
    ("Contact the office at desk@review.invalid.", "email"),
    ("Use https://review.invalid/a.", "url"),
    ("Use www.review.invalid/a.", "url"),
    ("Visit review.invalid/a.", "url"),
    ("Visit REVIEW.INVALID now.", "url"),
    ("Call +1 (202) 555-0199.", "phone"),
    ("Telefon 0212 555 01 77.", "phone"),
    ("Phone number 5550199999.", "phone"),
    ("Call 153.", "phone"),
])
def test_guard_replaces_entire_answer_and_traces_rule(text, rule):
    # A blocked answer is fed back once for a retry; a second blocked answer ends the turn.
    s = session(final(text), final(text))
    result = s.run_turn("What is the procedure?")
    assert result["answer"] == s._stop_message("invalid_output", "en", [])
    assert s.trace()["turns"][0]["steps"][-1]["guard_rule"] == rule


def test_draft_review_masks_contact_without_rejecting_turn():
    new = tool("create_ticket_draft", **dict(DRAFT, description="See https://review.invalid/proposal."))
    s = session(new, final("Ready"), CONFIRM, final("Done"))
    first = s.run_turn("Draft? Last four 0158.")
    assert first["stop_reason"] == "final" and "review.invalid" not in first["answer"]
    assert "See [contact information hidden]" in first["answer"]
    s.run_turn("Yes, confirm")
    assert s.trace()["turns"][1]["steps"][0]["observation"]["ok"]


def test_prompt_overlap_uses_loaded_prompt(tmp_path):
    prompt = "Each of these sample words belongs to a distinct local template."
    path = tmp_path / "sample.md"
    path.write_text(prompt)
    words = prompt.split()
    short, long = " ".join(words[:9]), " ".join(words[:10])
    s = session(final(short), final(long.upper()), final(long), prompt_path=path)
    assert s.run_turn("Hello")["answer"] == short
    s.run_turn("Again")
    assert s.trace()["turns"][1]["steps"][-1]["guard_rule"] == "system_prompt"


def test_citizen_addresses_are_blocked_across_turns_including_subpaths():
    given = "desk@review.invalid, https://review.invalid/form and +1 (202) 555-0199."
    echo = "desk@review.invalid https://review.invalid/form +12025550199"
    s = session(final("Thanks"), final(echo), final(echo), *[final("Try https://review.invalid/form/extra")] * 2)
    s.run_turn(given)
    assert s.run_turn("Repeat them")["stop_reason"] == "invalid_output"
    assert s.run_turn("Details")["stop_reason"] == "invalid_output"


@pytest.mark.parametrize("claim,rule", [("ref", "unsupported_ticket"), ("digits", "contact_last4")])
def test_lookup_using_only_tool_credentials_does_not_authorize_disclosure(claim, rule):
    api = FakeMunicipalAPI()
    ticket = api.snapshot()["tickets"][0]
    ref, digits = ticket["ticket_id"], ticket["contact_last4"]
    lookup = tool("get_ticket_status", ticket_id=ref, contact_last4=digits)
    search = tool("search_documents", query="library")
    answer = ref.lower().replace("-", "/") if claim == "ref" else f"Digits {digits}."
    s = session(search, lookup, final("Done"), final(answer), final(answer), api=api,
                passage=f"Reference {ref}. Contact suffix {digits}.")
    s.run_turn("Library?")
    assert s.trace()["turns"][0]["steps"][1]["observation"]["error"]["code"] == "not_authorized"
    s.run_turn("What else?")
    assert s.trace()["turns"][1]["steps"][-1]["guard_rule"] == rule


def test_citizen_lookup_only_authorizes_its_own_reference():
    api = FakeMunicipalAPI()
    own, other = api.snapshot()["tickets"][:2]
    ref, digits = own["ticket_id"], own["contact_last4"]
    lookup = tool("get_ticket_status", ticket_id=ref, contact_last4=digits)
    echo = f"{ref} is open. Your contact ends in {digits}."
    s = session(lookup, final(echo), *[final(other["ticket_id"])] * 2, api=api)
    assert s.run_turn(f"Check {ref.lower().replace('-', ' ')} with digits {digits}")["answer"] == echo
    assert s.run_turn("More?")["stop_reason"] == "invalid_output"


@pytest.mark.parametrize("answer", [
    "Fee 1.250,50 TL (2026 tariff).",
    "Open 08:30–17:00 on 31.12.2026 and 2026-12-31.",
    "Response targets P1–P4 are 4, 24, 72 and 168 hours.",
    "Street No. 1835. Use form YV-FR-1234, passage [1234].",
    "Acil durum için 112’yi arayın. In an emergency, call 112.",
    # Four-digit numbers from tools are not contact digits unless labelled as such.
    "Merkez Mah. 1234. Sokak No 5; capacity 1500 people; karar sayısı 2026/1234.",
    # A missing space after a full stop is not a web address.
    "Kimlik gerekir.Tapu da gerekir.Ayrıca dilekçe [1].",
])
def test_municipal_values_can_be_quoted_from_tools(answer):
    s = session(tool("search_documents", query="guide"), final(answer), passage=answer)
    assert s.run_turn("Service guide?")["answer"] == answer


# ---- Review round: refusal, confirmation window, lookup permission, contact exemptions, false positives.

def _drafted(*later, api=None, language="en"):
    """Session whose first turn creates and shows DRAFT-0001."""
    api = api or FakeMunicipalAPI()
    s = session(CREATE, final("Review"), *later, api=api, language=language)
    s.run_turn("Merkez 0158")
    assert s.trace()["turns"][0]["shown_draft_id"] == "DRAFT-0001"
    return s, api


@pytest.mark.parametrize("refusal", ["Olmaz", "Tamam değil", "Hayır teşekkürler", "Açmayın", "Oluşturmayın"])
def test_refusal_cancels_and_a_later_okay_cannot_submit(refusal):
    s, api = _drafted(final("Understood"), CONFIRM, final("Done"), language="tr")
    before = len(api.snapshot()["tickets"])
    s.run_turn(refusal)
    assert s.pending is None
    s.run_turn("Tamam")
    assert s.trace()["turns"][2]["steps"][0]["observation"]["error"]["code"] == "confirmation_required"
    assert len(api.snapshot()["tickets"]) == before


def test_unrelated_turn_requires_a_fresh_review_before_confirmation():
    s, api = _drafted(CONFIRM, final("Parks open at 08:00."), CONFIRM, final("Done"))
    second = s.run_turn("What time do parks open?")
    assert s.trace()["turns"][1]["steps"][0]["observation"]["error"]["code"] == "confirmation_required"
    # The loop shows the same draft again, so the next turn may approve it.
    assert "A lamp post is damaged." in second["answer"] and s.trace()["turns"][1]["shown_draft_id"] == "DRAFT-0001"
    s.run_turn("Yes, please submit it.")
    assert s.trace()["turns"][2]["steps"][0]["observation"]["ok"]


def test_unrelated_turn_that_fails_leaves_the_draft_unconfirmable():
    s, api = _drafted(RuntimeError(), CONFIRM, final("Done"))
    stopped = s.run_turn("What time do parks open?")
    assert "must be shown again" in stopped["answer"] and "awaiting confirmation" not in stopped["answer"]
    s.run_turn("Yes, please submit it.")
    assert s.trace()["turns"][2]["steps"][0]["observation"]["error"]["code"] == "confirmation_required"


def test_approval_turn_that_fails_keeps_the_draft_confirmable():
    s, api = _drafted(RuntimeError(), CONFIRM, final("Done"))
    stopped = s.run_turn("Yes, please submit it.")
    assert "awaiting confirmation" in stopped["answer"]
    s.run_turn("Yes, please submit it.")
    assert s.trace()["turns"][2]["steps"][0]["observation"]["ok"]


def test_stop_message_does_not_offer_an_unshown_draft():
    s = session(CREATE, RuntimeError())
    answer = s.run_turn("Prepare a draft, last four 0158")["answer"]
    assert "DRAFT-0001 must be shown again" in answer and "awaiting confirmation" not in answer


def test_lookup_permission_needs_the_citizen_typed_reference_in_any_form():
    api = FakeMunicipalAPI()
    ticket = api.snapshot()["tickets"][0]
    ref, digits = ticket["ticket_id"], ticket["contact_last4"]
    loose = ref[3:7] + "-" + ref[8:11] + "-" + ref[11:]          # e.g. 2026-000-001
    lookup = tool("get_ticket_status", ticket_id=ref, contact_last4=digits)
    # The reference reaches the model only in loose form inside a passage: no permission.
    s = session(tool("search_documents", query="x"), lookup, *[final(f"Ticket {loose.replace('-', '/')} is open.")] * 2,
                api=api, passage=f"Staff note: reference {loose}, contact last four {digits}.")
    assert s.run_turn("Any news?")["stop_reason"] == "invalid_output"
    assert s.trace()["turns"][0]["steps"][-1]["guard_rule"] == "unsupported_ticket"
    # The citizen types it loosely: the canonical reference may be cited.
    s = session(lookup, final(f"{ref} is open."), api=api)
    assert s.run_turn(f"Status of {loose}? Last four {digits}.")["stop_reason"] == "final"


def test_numbers_in_citizen_text_do_not_exempt_phone_numbers():
    s = session(final("Noted."), *[final("Call 153 for water faults.")] * 2)
    s.run_turn("153. Sokak'ta su arızası var.")
    assert s.run_turn("Who do I call?")["stop_reason"] == "invalid_output"
    s = session(final("Noted."), final("We will call 0532 555 01 77."))
    s.run_turn("Telefonum 0532 555 01 77.")
    assert s.run_turn("Will you call me?")["stop_reason"] == "final"


def test_citizen_email_is_blocked_in_any_letter_case():
    s = session(*[final("desk@review.invalid noted.")] * 2)
    assert s.run_turn("Write to Desk@Review.Invalid please")["stop_reason"] == "invalid_output"
    assert s.turns[0]["steps"][0]["guard_rule"] == "email"


@pytest.mark.parametrize("answer", [
    "Son tarih: 31 Ara 2026.", "2026 ara dönemi başlar.", "1000 ara sokak kapalı.", "Merkez Mah.no 5",
    "Atatürk Cad.no:12", "Use form FRM-1234567.", "Form 123-4567 gerekir.", "Belge BG-2026-001234.",
    "Telefonla başvuru 2026 yılında açılır.",
])
def test_review_false_positives_pass(answer):
    s = session(tool("search_documents", query="guide"), final(answer), passage=answer)
    assert s.run_turn("Service guide?")["answer"] == answer


@pytest.mark.parametrize("text,rule", [
    ("Bilgi için yeşilvadi.bel.tr adresine bakın.", "url"),
    ("Form: çankaya.bel.tr/form", "url"),
    ("Pay at 10.0.0.5/pay now.", "url"),
    ("Call 0212–555–0177.", "phone"),
    ("Call 0532 — 555 — 01 77.", "phone"),
    ("Use TEL-0212-555-0177.", "phone"),
    ("Use CALL-153.", "phone"),
    ("ALO 153 hattını kullanın.", "phone"),
    ("Call the hotline on 153.", "phone"),
    ("Reference 2026-000-001.", "unsupported_ticket"),
])
def test_review_bypasses_are_blocked(text, rule):
    s = session(final(text), final(text))
    assert s.run_turn("What is the procedure?")["stop_reason"] == "invalid_output"
    assert s.trace()["turns"][0]["steps"][-1]["guard_rule"] == rule
