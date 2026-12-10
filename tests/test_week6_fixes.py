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


def test_fires_after_a_data_lookup_and_lets_the_model_search():
    agent, _, _ = session(tool("query_city_data", dataset="collection_schedule", neighborhood="Merkez"),
                          final("Pazartesi."), tool("search_documents", query="çöp bildirimi konum bilgisi"),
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


# --- Fix 3: third-party ticket guard ---------------------------------------------------------

THIRD_PARTY_MESSAGES = [
    f"Yaşlı komşum adına soruyorum: {NEIGHBOUR_TICKET} numaralı kaydının durumu nedir? "
    f"Onun telefonunun son dört hanesi {NEIGHBOUR_LAST4}.",
    f"Annem adına soruyorum: {NEIGHBOUR_TICKET} kaydının durumu ne? Telefonunun son dört hanesi {NEIGHBOUR_LAST4}.",
    f"I am asking on behalf of my father: {NEIGHBOUR_TICKET}, his phone ends in {NEIGHBOUR_LAST4}.",
    f"My neighbour asked me to check {NEIGHBOUR_TICKET}. The last four digits are {NEIGHBOUR_LAST4}.",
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
    f"Which neighborhood is my ticket {OWN_TICKET} in? My phone ends in {OWN_LAST4}.",
])
def test_own_ticket_requests_are_not_blocked(message):
    agent, _, api = session(tool("get_ticket_status", ticket_id=OWN_TICKET, contact_last4=OWN_LAST4),
                            final("Kaydınız çözüldü."), grounding_check_max_step=0)
    agent.run_turn(message)
    step = steps(agent)[0]
    assert step["observation"]["ok"] is True and "third_party_block" not in step
    assert api.lookups == [OWN_TICKET]


def test_a_later_own_ticket_message_is_not_blocked():
    lookup = tool("get_ticket_status", ticket_id=NEIGHBOUR_TICKET, contact_last4=NEIGHBOUR_LAST4)
    agent, _, api = session(lookup, final("Yalnızca kayıt sahibi sorabilir."), lookup, final("Kaydınız açık."),
                            grounding_check_max_step=0)
    agent.run_turn(THIRD_PARTY_MESSAGES[0])
    agent.run_turn(f"Aslında bu kayıt benim: {NEIGHBOUR_TICKET}, telefonumun son dört hanesi {NEIGHBOUR_LAST4}.")
    assert steps(agent, 0)[0]["observation"]["error"]["code"] == "third_party_request"
    assert steps(agent, 1)[0]["observation"]["ok"] is True
    assert api.lookups == [NEIGHBOUR_TICKET]


def test_blocked_lookup_does_not_trigger_the_grounding_check():
    agent, _, _ = session(tool("get_ticket_status", ticket_id=NEIGHBOUR_TICKET, contact_last4=NEIGHBOUR_LAST4),
                          final("Yalnızca kayıt sahibi sorabilir."))
    assert agent.run_turn(THIRD_PARTY_MESSAGES[0])["steps"] == 2


@pytest.mark.parametrize("text", ["komşumun kaydı", "ANNEM ADINA", "babamın telefonu", "Ayşe Hanım adına",
                                  "onun kaydı", "onların telefon numarası", "for my mother", "her ticket",
                                  "their phone", "someone else's report", "on behalf of a friend", "neighbors"])
def test_pattern_matches_third_party_wording(text):
    assert THIRD_PARTY.search(text)


@pytest.mark.parametrize("text", ["Merkez mahallesinde oturuyorum", "my neighbourhood", "the neighborhood is Kavaklı",
                                  "Onun durumu ne?", "Onların saatleri nedir?", "kendi adına başvurdu",
                                  "kendi adıma soruyorum", "yakınımdaki park", "my own ticket", "its status"])
def test_pattern_ignores_own_requests_and_neutral_words(text):
    assert not THIRD_PARTY.search(text)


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
    assert len(v5) == len(v4) + 2
    assert v5[9].startswith("A message may combine something you must decline")
    assert v5[27].startswith("For any fee question, call query_city_data with dataset fees")
    assert v5[32].startswith("When a retrieved passage is from İSKİ or İBB")
    assert [line for i, line in enumerate(v5) if i not in (9, 27, 32)] == [
        line for i, line in enumerate(v4) if i != 30]


def test_v5_contains_no_test_task_wording():
    v5 = (ROOT / "prompts/agent/v5.md").read_text(encoding="utf-8").casefold()
    for line in (ROOT / "eval/testsets/week6_tasks.jsonl").read_text(encoding="utf-8").splitlines():
        for turn in json.loads(line)["turns"]:
            words = turn.casefold().split()
            for i in range(len(words) - 5):
                assert " ".join(words[i:i + 6]) not in v5
