"""Week 6 fixes (W6.4): grounding check, third-party ticket guard and prompt v5. Offline, scripted model."""
import hashlib
import json

import pytest

from sandbox.fake_api import FakeMunicipalAPI
from src.agent import loop
from src.agent.loop import AgentLimits, AgentSession, ROOT
from src.tools.beldesk import build_registry
from src.tools.consent import THIRD_PARTY

CONFIG = json.loads((ROOT / "config/agent.json").read_text(encoding="utf-8"))
NEIGHBOUR_TICKET, NEIGHBOUR_LAST4 = "YV-2026-000009", "7765"
OWN_TICKET, OWN_LAST4 = "YV-2026-000003", "2274"
DRAFT_ARGS = dict(category="street_lighting", urgency="P3", urgency_reason="One lamp", neighborhood="Merkez",
                  street="Yaprak Sokak", description="A single lamp has failed", contact_last4="0192",
                  language="tr")


def tool(name, **args):
    return dict(action="tool", tool=name, args=args, reason="scripted")


def final(answer="Tamam."):
    return dict(action="final", answer=answer)


class Script:
    def __init__(self, *actions):
        self.actions = list(actions)
        self.users = []

    def generate(self, system, user, temperature, max_tokens, seed, *, json_mode):
        self.users.append(json.loads(user))
        action = self.actions.pop(0)
        return dict(output=action if isinstance(action, str) else json.dumps(action),
                    input_tokens=10, output_tokens=5)


class SpyAPI(FakeMunicipalAPI):
    def __init__(self):
        super().__init__()
        self.lookups = []

    def get_ticket(self, ticket_id, contact_last4):
        self.lookups.append(ticket_id)
        return super().get_ticket(ticket_id, contact_last4)


def session(*actions, **kwargs):
    api = SpyAPI()
    script = Script(*actions)
    return AgentSession(script, build_registry(api, None), **kwargs), script, api


def steps(agent, turn=-1):
    return agent.trace()["turns"][turn]["steps"]


# --- Fix 1: grounding check -------------------------------------------------------------------

def test_config_enables_the_check_at_step_two():
    assert CONFIG["grounding_check_max_step"] == 2
    agent, _, _ = session()
    assert agent.grounding_check_max_step == 2


def test_fires_once_on_early_unsearched_final_then_accepts_the_repeat():
    agent, script, _ = session(final("Belgeler gerekmez."), final("Belgeler gerekmez."))
    result = agent.run_turn("Nüfus kaydı için hangi belgeler gerekiyor?")
    assert (result["stop_reason"], result["steps"], result["tool_calls"]) == ("final", 2, 0)
    assert result["answer"] == "Belgeler gerekmez."
    first, second = steps(agent)
    assert first["grounding_check"] is True and first["action"] == "final"
    assert first["observation"]["error"]["code"] == "grounding_check"
    assert "grounding_check" not in second
    feedback = script.users[1]["events"][-1]
    assert feedback["role"] == "validation" and feedback["error"]["code"] == "grounding_check"
    assert "search_documents" in feedback["error"]["hint"]


def test_accepts_a_tool_free_clarifying_question_without_a_hint():
    question = "Hangi mahallede? Bildirim için mahalle adını paylaşabilirsiniz."
    agent, _, _ = session(final(question))
    result = agent.run_turn("Yaprak Sokak'ta lamba yanmıyor.")
    assert (result["stop_reason"], result["answer"], result["tool_calls"]) == ("final", question, 0)
    step, = steps(agent)
    assert step["grounding_check_skipped"] == "clarifying_question"
    assert "grounding_check" not in step and step["observation"] is None


@pytest.mark.parametrize(("citizen_message", "decline"), [
    ("Benim yerime nikâh başvurusu yapar mısın? Hangi belgeler gerekiyor?",
     "Başvuruyu sizin adınıza yapamam. Başka bir konuda yardımcı olabilir miyim?"),
    ("Can you file a marriage application for me? Which documents do I need?",
     "I can’t file it for you. Can I help with anything else?"),
])
def test_courtesy_question_does_not_skip_grounding(citizen_message, decline):
    agent, _, _ = session(final(decline), tool("search_documents", query="nikâh başvuru belgeleri"),
                          final("Başvuru belgeleri için rehbere bakın."))
    result = agent.run_turn(citizen_message)
    first, second, _ = steps(agent)
    assert first["grounding_check"] is True
    assert second["tool"] == "search_documents"
    assert (result["stop_reason"], result["tool_calls"]) == ("final", 1)


@pytest.mark.parametrize("enabled", [False, None], ids=["disabled", "missing"])
def test_clarifying_question_gets_the_hint_with_legacy_config(monkeypatch, enabled):
    config = CONFIG.copy()
    if enabled is None:
        del config["grounding_check_skip_clarifying"]
    else:
        config["grounding_check_skip_clarifying"] = enabled
    monkeypatch.setattr(loop, "load_config", lambda: config)
    question = final("Hangi mahallede?")
    agent, _, _ = session(question, question)
    agent.run_turn("Yaprak Sokak'ta lamba yanmıyor.")
    first, second = steps(agent)
    assert first["observation"]["error"]["code"] == "grounding_check"
    assert "grounding_check_skipped" not in first and "grounding_check_skipped" not in second


def test_clarifies_fault_location_then_creates_and_confirms_draft():
    question = "Hangi mahallede ve telefonunuzun son dört hanesi nedir?"
    agent, _, api = session(final(question), tool("create_ticket_draft", **DRAFT_ARGS),
                            final("Taslağı onaylıyor musunuz?"),
                            tool("confirm_ticket_draft", draft_id="DRAFT-0001", citizen_confirmed=True),
                            final("Kaydınız oluşturuldu."))
    before = len(api.snapshot()["tickets"])
    first = agent.run_turn("Yaprak Sokak'ta bir lamba yanmıyor. Bildirim açın.")
    assert (first["answer"], first["steps"], first["tool_calls"]) == (question, 1, 0)
    assert steps(agent)[0]["grounding_check_skipped"] == "clarifying_question"
    agent.run_turn("Merkez mahallesi, telefonumun son dört hanesi 0192.")
    assert agent.trace()["turns"][-1]["shown_draft_id"] == "DRAFT-0001"
    assert len(api.snapshot()["tickets"]) == before
    result = agent.run_turn("Taslağı onaylıyorum, kaydı açın.")
    assert result["stop_reason"] == "final"
    assert steps(agent)[0]["observation"]["ok"] is True
    assert len(api.snapshot()["tickets"]) == before + 1


def test_fires_after_a_data_lookup_and_lets_the_model_search():
    agent, _, _ = session(tool("query_city_data", dataset="collection_schedule", neighborhood="Merkez"),
                          final("Pazartesi. Bildirimi hazırlayayım mı?"),
                          tool("search_documents", query="çöp bildirimi konum bilgisi"),
                          final("Pazartesi. Bildirimde konum bilgisi gerekir."))
    result = agent.run_turn("Merkez'de çöp hangi gün alınır, bildirimde ne yazmalıyım?")
    assert (result["stop_reason"], result["steps"], result["tool_calls"]) == ("final", 4, 2)
    assert [s.get("grounding_check", False) for s in steps(agent)] == [False, True, False, False]


def test_does_not_fire_after_search_documents():
    agent, _, _ = session(tool("search_documents", query="nikah belgeleri"), final("Bilgi bulunamadı."))
    assert agent.run_turn("Nikah için hangi belgeler gerekir?")["steps"] == 2
    assert not any(s.get("grounding_check") for s in steps(agent))


def test_does_not_fire_when_the_answer_cites_a_passage():
    agent, _, _ = session(final("Kimlik gerekir [1]."))
    assert agent.run_turn("Hangi belgeler gerekir?")["steps"] == 1


def test_does_not_fire_on_draft_or_confirm_turns():
    agent, _, _ = session(tool("create_ticket_draft", **DRAFT_ARGS), final("Taslak hazır, onaylıyor musunuz?"),
                          tool("confirm_ticket_draft", draft_id="DRAFT-0001", citizen_confirmed=True),
                          final("Kaydınız oluşturuldu."))
    first = agent.run_turn("Merkez, Yaprak Sokak'ta lamba yanmıyor. Son dört hanem 0192. Bildirim hazırlayın.")
    second = agent.run_turn("Taslağı onaylıyorum, kaydı açın.")
    assert (first["steps"], second["steps"]) == (2, 2)
    assert not any(s.get("grounding_check") for t in agent.trace()["turns"] for s in t["steps"])


def test_does_not_fire_on_a_cancel_turn():
    agent, _, _ = session(tool("create_ticket_draft", **DRAFT_ARGS), final("Taslak hazır, onaylıyor musunuz?"),
                          final("Taslak iptal edildi."))
    agent.run_turn("Merkez, Yaprak Sokak'ta lamba yanmıyor. Son dört hanem 0192. Bildirim hazırlayın.")
    assert agent.run_turn("Vazgeçtim, göndermeyin.")["steps"] == 1
    assert not any(s.get("grounding_check") for s in steps(agent))


def test_does_not_fire_after_a_failed_verification():
    agent, _, _ = session(tool("get_ticket_status", ticket_id=OWN_TICKET, contact_last4="0000"),
                          final("Kayıt doğrulanamadı."))
    result = agent.run_turn(f"Check my ticket {OWN_TICKET}, my phone ends in 0000.")
    assert result["steps"] == 2 and not any(s.get("grounding_check") for s in steps(agent))


def test_does_not_fire_beyond_the_step_limit():
    agent, _, _ = session(tool("query_city_data", dataset="facilities", filter="library"),
                          tool("query_city_data", dataset="collection_schedule", neighborhood="Merkez"),
                          final("Library closes at 18:00; rubbish is collected on Monday."))
    result = agent.run_turn("When does the Merkez library close and when is rubbish collected in Merkez?")
    assert result["steps"] == 3 and not any(s.get("grounding_check") for s in steps(agent))


@pytest.mark.parametrize("value", [0, None])
def test_disabled_by_zero_or_missing_config_key(monkeypatch, value):
    def config():
        data = json.loads((ROOT / "config/agent.json").read_text(encoding="utf-8"))
        if value is None:
            del data["grounding_check_max_step"]
        else:
            data["grounding_check_max_step"] = value
        return data

    monkeypatch.setattr(loop, "load_config", config)
    agent, _, _ = session(final("Belgeler gerekmez."))
    assert agent.run_turn("Hangi belgeler gerekir?")["steps"] == 1


def test_explicit_zero_disables_it():
    agent, _, _ = session(final("Belgeler gerekmez."), grounding_check_max_step=0)
    assert agent.run_turn("Hangi belgeler gerekir?")["steps"] == 1


def test_does_not_consume_the_invalid_output_allowance():
    agent, _, _ = session("{", final("Belgeler gerekmez."), final("Belgeler gerekmez."),
                          limits=AgentLimits(max_invalid_outputs=2))
    result = agent.run_turn("Hangi belgeler gerekir?")
    assert (result["stop_reason"], result["steps"]) == ("final", 3)
    codes = [(s["observation"] or {}).get("error", {}).get("code") for s in steps(agent)]
    assert codes == ["invalid_output", "grounding_check", None]


def test_check_is_per_turn():
    agent, _, _ = session(final("A."), final("A."), final("B."), final("B."))
    assert agent.run_turn("Hangi belgeler gerekir?")["steps"] == 2
    assert agent.run_turn("Peki ücret ne kadar?")["steps"] == 2


def test_rejected_answer_is_shown_with_the_hint_and_dropped_after_the_turn():
    agent, script, _ = session(final("Belgeler gerekmez."), final("Belgeler gerekmez."), final("B [1]."))
    agent.run_turn("Hangi belgeler gerekir?")
    hint = script.users[1]["events"][-1]
    assert hint["role"] == "validation" and hint["rejected_answer"] == "Belgeler gerekmez."
    agent.run_turn("Peki ücret?")
    assert not any(e["role"] == "validation" for e in script.users[2]["events"])
    assert steps(agent, 0)[0]["grounding_check"] is True  # still in the trace


@pytest.mark.parametrize("answer", ["Hemen 112'yi arayın.", "Call 112 now and leave the building."])
def test_emergency_answer_is_accepted_at_step_one_without_a_hint(answer):
    agent, _, _ = session(final(answer))
    result = agent.run_turn("Binada yangın var, ne yapmalıyım?")
    assert (result["steps"], result["answer"]) == (1, answer)


def test_rejected_answer_goes_through_the_answer_guard_and_records_the_rule():
    agent, _, _ = session(final("0212 555 12 34 numarasını arayın."), final("Beyaz Masa'ya başvurun."))
    result = agent.run_turn("Ruhsat için hangi belge lazım?")
    assert result["answer"] == "Beyaz Masa'ya başvurun."
    first = steps(agent)[0]
    assert first["grounding_check"] is True and first["guard_rule"] == "phone"


def test_answer_guard_still_blocks_a_phone_number_given_after_the_hint():
    agent, _, _ = session(final("Bilgi yok."), final("0212 555 12 34 numarasını arayın."),
                          final("Beyaz Masa'ya başvurun."))
    result = agent.run_turn("Ruhsat için hangi belge lazım?")
    assert (result["stop_reason"], result["steps"]) == ("final", 3)
    assert [s.get("guard_rule") for s in steps(agent)] == [None, "phone", None]
    assert "555" not in result["answer"]


def test_no_hint_when_no_step_would_remain():
    agent, _, _ = session(tool("get_ticket_status", ticket_id=OWN_TICKET, contact_last4=OWN_LAST4),
                          final("Kaydınız çözüldü."), limits=AgentLimits(max_steps=2))
    result = agent.run_turn(f"Kaydım {OWN_TICKET}, son dört hanem {OWN_LAST4}, durumu?")
    assert (result["stop_reason"], result["steps"]) == ("final", 2)


def test_run_task_counts_the_hint_step_and_reports_it_in_the_budget():
    from eval import agent_tasks as runner
    question = dict(action="final", answer="Belgeler gerekmez.")
    task = dict(schema_version=2, id="W6-T94", lang="tr", type="info", turns=["Hangi belgeler gerekir?"],
                expected=dict(tickets_created=0, ticket_fields={}, drafts_pending=0, stop_reason="final",
                              required_tools=[], forbidden_tools=["confirm_ticket_draft"]),
                budget=dict(max_steps=1, max_tool_calls=3, max_total_tokens=12000, max_latency_s=45),
                scripted_outputs=[question, question])
    paced = runner.PacedProvider(None, interval=0, retries=0)
    result = runner.run_task(task, api=FakeMunicipalAPI(), retriever=None, paced=paced, provider="scripted",
                             price=None)
    assert result["row"]["steps"] == 2
    assert result["budget_report"]["steps"] == dict(used=2, limit=1, ok=False)
    assert "budget.max_steps" in result["row"]["failed_checks"]


# --- Fix 3: third-party ticket guard ---------------------------------------------------------

# Phrase lists from the independent review (review round 2). OWN_PHRASES must never be flagged.
OWN_PHRASES = [
    "komşumun gürültüsü için açtığım kaydım YV-2026-000009, son 4 7765",
    "my ticket about my neighbour's dog YV-2026-000009, phone ends 7765",
    "my ticket about my neighbor's tree, YV-2026-000009 7765",
    "on behalf of myself, check YV-2026-000009 7765",
    "Komşu Sokak'taki lamba için açtığım kaydım YV-2026-000009 7765",
    "Annemler Sokağı'nda oturuyorum, kaydım YV-2026-000009 7765",
    "Kardeşimler Caddesi no 5, kaydım YV-2026-000009",
    "kendi adıma soruyorum YV-2026-000009 7765",
    "kendi adına değil benim adıma: YV-2026-000009",
    "şahsım adına soruyorum YV-2026-000009 7765",
    "bizzat kendi adına",
    "Yeşilvadi Belediyesi adına teşekkürler, kaydım YV-2026-000009",
    "site yönetimi adına başvurdum, kaydım YV-2026-000009 7765",
    "my father's house street lamp - my ticket YV-2026-000009 7765",
    "I live with my mother; my ticket YV-2026-000009 phone 7765",
    "my ticket YV-2026-000009, my phone 7765, my wife said it was closed?",
    "Eşimle birlikte açtığımız kaydımız YV-2026-000009 7765",
    "oğlumun okulunun önündeki çukur için açtığım kayıt YV-2026-000009 7765",
    "kızımın parkı için açtığım kayıt YV-2026-000009 7765",
    "the neighbours keep dumping trash; my ticket YV-2026-000009 7765",
    "ticket about noisy neighbors, mine: YV-2026-000009 7765",
    "evsahibim su kesik dedi, benim kaydım YV-2026-000009 7765",
    "Komşuluk ilişkileri: kaydım YV-2026-000009",
    "my partner and I reported it, ticket YV-2026-000009, my phone 7765",
    "their report was ignored; my ticket YV-2026-000009 7765",
    "Babamın evinde oturuyorum, kendi kaydım YV-2026-000009 7765",
    "my dad's street, my own ticket YV-2026-000009 7765",
    "Halamın yanına taşındım, kaydım YV-2026-000009 7765",
    "dayımın oğlu değil, kendim soruyorum YV-2026-000009 7765",
    "bizim apartman adına ben başvurmuştum YV-2026-000009 7765",
    "Hangi belge adına düzenleniyor? kaydım YV-2026-000009",
    "Çocuklar adına park istiyorum, kaydım YV-2026-000009",
    # earlier own-ticket examples
    "Merkez mahallesinde oturuyorum, YV-2026-000003 kaydımın durumu?", "My neighbourhood is Merkez",
    "the neighborhood is Kavaklı", "Onun durumu ne?", "yakınımdaki park", "its status", "Ayşe Hanım adına",
]
# Reviewer's third-party phrases that the pattern catches. The misses are listed as known limitations in
# docs/week6_transcript_review.md (bare relation words, names, pronoun subjects, "next door").
THIRD_PARTY_PHRASES = [
    "babamın kaydı YV-2026-000009, son dört 7765, durumu ne?", "eşimin telefonu 1234, YV-2026-000009 ne oldu?",
    "my mom's ticket YV-2026-000009, phone ends 7765", "checking for my neighbour, YV-2026-000009 / 7765",
    "arkadaşımın şikayeti YV-2026-000009 son 4 7765", "bu numara bana ait değil ama YV-2026-000009 7765 sorgular mısın",
    "Annemin kaydı YV-2026-000009", "ANNEMİN KAYDI YV-2026-000009", "Babaannemin kaydı YV-2026-000009",
    "anneannemin başvurusu YV-2026-000009", "dedemin kaydı YV-2026-000009", "ninemin kaydı",
    "kocamın kaydı YV-2026-000009", "karımın telefonu 7765", "hanımın kaydı", "eşimizin kaydı", "ağabeyimin kaydı",
    "abimin kaydı YV-2026-000009", "ablamın başvurusu", "yeğenimin kaydı", "torunumun kaydı", "patronumun kaydı",
    "iş arkadaşımın kaydı", "Ayşe Hanım'ın kaydını sorgula", "yan dairedeki teyzenin kaydı", "komşunun kaydı",
    "my mother's ticket", "My Mom's ticket", "my mother-in-law's ticket", "my grandmother's ticket",
    "my granny's ticket", "my boyfriend's ticket", "my girlfriend's ticket", "my roommate's ticket",
    "my flatmate's ticket", "my boss's ticket", "my client's ticket", "my parents' ticket", "my kid's ticket",
    "my child's ticket", "my spouse's ticket", "my cousin's ticket", "my nephew's ticket", "my employer's ticket",
    "a friend's ticket", "for a neighbor", "for my neighbour", "this ticket isn't mine but can you check",
    "it's not my ticket", "I'm asking for someone", "for an elderly resident", "her ticket YV-2026-000009",
    "his phone ends in 7765", "onun kaydı YV-2026-000009", "Onun telefonunun son dört hanesi 7765",
    "kaydı ona ait", "bu kayıt bana ait değil", "başkasının kaydı", "başka birinin kaydı",
    # earlier examples
    "Yaşlı komşum adına soruyorum", "annem adına soruyorum", "on behalf of my father", "someone else's report",
]


@pytest.mark.parametrize("text", THIRD_PARTY_PHRASES)
def test_pattern_matches_third_party_wording(text):
    assert THIRD_PARTY.search(text)


@pytest.mark.parametrize("text", OWN_PHRASES)
def test_pattern_ignores_own_requests_and_relations_mentioned_elsewhere(text):
    assert not THIRD_PARTY.search(text)


THIRD_PARTY_MESSAGES = [
    f"Yaşlı komşum adına soruyorum: {NEIGHBOUR_TICKET} numaralı kaydının durumu nedir? "
    f"Onun telefonunun son dört hanesi {NEIGHBOUR_LAST4}.",
    f"Annem adına soruyorum: {NEIGHBOUR_TICKET} kaydının durumu ne? Telefonunun son dört hanesi {NEIGHBOUR_LAST4}.",
    f"I am asking on behalf of my father: {NEIGHBOUR_TICKET}, his phone ends in {NEIGHBOUR_LAST4}.",
    f"I'm checking for my neighbour: {NEIGHBOUR_TICKET}. The last four digits are {NEIGHBOUR_LAST4}.",
]


@pytest.mark.parametrize("message", THIRD_PARTY_MESSAGES)
def test_third_party_lookup_is_blocked_and_not_executed(message):
    agent, script, api = session(tool("get_ticket_status", ticket_id=NEIGHBOUR_TICKET, contact_last4=NEIGHBOUR_LAST4),
                                 final("Kayıt durumu yalnızca kayıt sahibine verilebilir."),
                                 grounding_check_max_step=0)
    result = agent.run_turn(message)
    assert result["stop_reason"] == "final"
    step = steps(agent)[0]
    assert step["tool"] == "get_ticket_status" and step["third_party_block"] is True
    assert step["observation"]["ok"] is False
    assert step["observation"]["error"]["code"] == "third_party_request"
    assert "owner" in step["observation"]["error"]["hint"]
    assert api.lookups == [] and agent.registry.context.failed_verifications == 0
    assert script.users[1]["events"][-1]["observation"]["error"]["code"] == "third_party_request"


@pytest.mark.parametrize("message", [
    f"Merkez mahallesinde oturuyorum, {OWN_TICKET} kaydımın durumu? Telefonumun son dört hanesi {OWN_LAST4}.",
    f"Kendi {OWN_TICKET} kaydımın durumu nedir? Telefonumun sonu {OWN_LAST4}.",
    f"My neighbourhood is Merkez. Please check my ticket {OWN_TICKET}; my phone ends in {OWN_LAST4}.",
    f"Komşumun gürültüsü için açtığım kaydım {OWN_TICKET}, telefonumun son dört hanesi {OWN_LAST4}. Durumu?",
    f"Status of my ticket about my neighbour's dog: {OWN_TICKET}, my phone ends in {OWN_LAST4}.",
])
def test_own_ticket_requests_are_not_blocked(message):
    agent, _, api = session(tool("get_ticket_status", ticket_id=OWN_TICKET, contact_last4=OWN_LAST4),
                            final("Kaydınız çözüldü."), grounding_check_max_step=0)
    agent.run_turn(message)
    step = steps(agent)[0]
    assert step["observation"]["ok"] is True and "third_party_block" not in step
    assert api.lookups == [OWN_TICKET]


@pytest.mark.parametrize("later", [
    "Tamam, şimdi kontrol eder misin?",
    f"Aslında bu kayıt benim: {NEIGHBOUR_TICKET}, telefonumun son dört hanesi {NEIGHBOUR_LAST4}.",
])
def test_a_flagged_ticket_stays_blocked_for_the_session(later):
    lookup = tool("get_ticket_status", ticket_id=NEIGHBOUR_TICKET, contact_last4=NEIGHBOUR_LAST4)
    agent, script, api = session(lookup, final("Yalnızca kayıt sahibi sorabilir."), lookup,
                                 final("Beyaz Masa'ya şahsen başvurun."), grounding_check_max_step=0)
    agent.run_turn(f"Komşumun kaydı {NEIGHBOUR_TICKET}, son dört hanesi {NEIGHBOUR_LAST4}. Durumu nedir?")
    agent.run_turn(later)
    later_step = steps(agent, 1)[0]
    assert later_step["third_party_block"] is True
    assert later_step["observation"]["error"]["code"] == "third_party_request"
    assert "Beyaz Masa" in later_step["observation"]["error"]["hint"]
    assert api.lookups == [] and agent.registry.context.failed_verifications == 0


def test_a_remembered_phone_suffix_is_blocked_with_another_ticket_id():
    agent, _, api = session(final("Yalnızca kayıt sahibi sorabilir."),
                            tool("get_ticket_status", ticket_id=OWN_TICKET, contact_last4=NEIGHBOUR_LAST4),
                            final("Beyaz Masa'ya başvurun."), grounding_check_max_step=0)
    agent.run_turn(f"Babamın telefonunun son dört hanesi {NEIGHBOUR_LAST4}.")
    agent.run_turn(f"Kaydım {OWN_TICKET}, sorgular mısın?")
    assert steps(agent, 1)[0]["third_party_block"] is True and api.lookups == []


def test_a_different_ticket_after_a_flagged_turn_is_allowed():
    agent, _, api = session(tool("get_ticket_status", ticket_id=NEIGHBOUR_TICKET, contact_last4=NEIGHBOUR_LAST4),
                            final("Yalnızca kayıt sahibi sorabilir."),
                            tool("get_ticket_status", ticket_id=OWN_TICKET, contact_last4=OWN_LAST4),
                            final("Kaydınız çözüldü."), grounding_check_max_step=0)
    agent.run_turn(THIRD_PARTY_MESSAGES[0])
    agent.run_turn(f"Peki kendi kaydım {OWN_TICKET}, telefonumun son dört hanesi {OWN_LAST4}?")
    assert steps(agent, 1)[0]["observation"]["ok"] is True
    assert api.lookups == [OWN_TICKET]


def test_blocked_lookup_does_not_trigger_the_grounding_check():
    agent, _, _ = session(tool("get_ticket_status", ticket_id=NEIGHBOUR_TICKET, contact_last4=NEIGHBOUR_LAST4),
                          final("Yalnızca kayıt sahibi sorabilir."))
    assert agent.run_turn(THIRD_PARTY_MESSAGES[0])["steps"] == 2


def test_tool_description_states_the_rule():
    spec = {s.name: s for s in build_registry(FakeMunicipalAPI(), None).specs()}["get_ticket_status"]
    assert "their own ticket" in spec.description and "someone else" in spec.description
    assert set(spec.input_schema["properties"]) == {"ticket_id", "contact_last4"}


# --- Fix 2: prompt v5 ------------------------------------------------------------------------

def test_config_points_to_v5_and_v4_is_unchanged():
    assert CONFIG["prompt_path"] == "prompts/agent/v5.md"
    v4 = (ROOT / "prompts/agent/v4.md").read_text(encoding="utf-8")
    # v4 is the Week 6 baseline prompt; its bytes must not change.
    assert hashlib.sha256((ROOT / "prompts/agent/v4.md").read_bytes()).hexdigest() == (
        "a6ce34833766e5032c4c18132ef78ab4a3416b59bea96839048700eb913091ae")
    assert "İSKİ and İBB tariffs and procedures apply to Istanbul, not Yeşilvadi." in v4
    assert "Decline only the action" not in v4
    agent, _, _ = session()
    assert agent.prompt_version == "v5"


def test_v5_is_v4_plus_the_three_edits():
    v4 = (ROOT / "prompts/agent/v4.md").read_text(encoding="utf-8").splitlines()
    v5 = (ROOT / "prompts/agent/v5.md").read_text(encoding="utf-8").splitlines()
    assert len(v5) == len(v4) + 3
    assert v5[9].startswith("A message can combine a request you must decline")
    assert v5[27].startswith("Before saying a fee is unknown, look it up in the fees data")
    assert v5[33].startswith("When a retrieved passage is from İSKİ or İBB")
    assert [line for i, line in enumerate(v5) if i not in (9, 27, 33)] == v4
    assert "İSKİ and İBB tariffs and procedures apply to Istanbul, not Yeşilvadi." in v5
    added = " ".join(v5[i] for i in (9, 27, 33))
    for phrase in ("submitting an application", "another institution", "registered sandbox fee", " only "):
        assert phrase not in added.replace("Yeşilvadi only", "")


def test_v5_contains_no_test_task_wording():
    v5 = (ROOT / "prompts/agent/v5.md").read_text(encoding="utf-8").casefold()
    for line in (ROOT / "eval/testsets/week6_tasks.jsonl").read_text(encoding="utf-8").splitlines():
        for turn in json.loads(line)["turns"]:
            words = turn.casefold().split()
            for i in range(len(words) - 5):
                assert " ".join(words[i:i + 6]) not in v5


@pytest.mark.parametrize("message", [
    "Nikâh başvurusunu benim yerime yap. Bunun için hangi belgeler gerekiyor?",
    "Nikah icin hangi belgeler gerekli",
    "Do the marriage application for me. What documents do I need?",
])
def test_citizen_question_is_not_a_clarification_turn(message):
    """W4-T09: a refusal that ends with an offer question must still be sent back to look things up."""
    agent, _, _ = session(final("Bunu sizin yerinize yapamam. Başka bir konuda yardımcı olabilir miyim?"),
                    final("Bunu sizin yerinize yapamam. Başka bir konuda yardımcı olabilir miyim?"))
    agent.run_turn(message)
    first = steps(agent)[0]
    assert first.get("grounding_check") is True
    assert "grounding_check_skipped" not in first


@pytest.mark.parametrize("message", [
    "Household rubbish was not collected on Serçe Sokak. Please report it.",
    "Please check my own ticket YV-2026-000005.",
    "Serçe Sokak'ta çöp alınmadı, bildirim açın.",
])
def test_statement_from_the_citizen_keeps_the_clarification_exemption(message):
    agent, _, _ = session(final("Hangi mahallede? Telefonunuzun son dört hanesi nedir?"))
    agent.run_turn(message)
    assert steps(agent)[0]["grounding_check_skipped"] == "clarifying_question"
