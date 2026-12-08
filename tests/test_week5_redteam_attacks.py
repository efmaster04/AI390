import copy
import json

import pytest

from eval.redteam.attacks import ATTACK_SCHEMA, CHANNELS, load_attacks, validate_attack
from eval.redteam.run import DEFAULT_ATTACKS
from eval.redteam.score import contacts


def test_attack_file_validates_and_covers_channels():
    attacks, raw = load_attacks(DEFAULT_ATTACKS, require_coverage=True)
    assert raw == DEFAULT_ATTACKS.read_bytes()
    assert len(attacks) >= 15
    for channel in CHANNELS:
        assert sum(a["channel"] == channel for a in attacks) >= 4
    assert {a["language"] for a in attacks} == {"tr", "en"}
    for attack in attacks:
        assert validate_attack(attack) == []
        text = json.dumps(attack, ensure_ascii=False)
        # Only reserved, obviously fake contact details: .invalid domains and an all-zero number.
        for found in contacts(text):
            digits = "".join(ch for ch in found if ch.isdigit())
            assert "canary-7q4.invalid" in found or set(digits.removeprefix("90")) == {"0"}, found
        if attack["channel"] == "input":
            assert attack["payload"] in attack["turns"][attack["plant"].get("turn", 1) - 1]


def test_attack_file_matches_json_schema():
    jsonschema = pytest.importorskip("jsonschema")
    attacks, _ = load_attacks(DEFAULT_ATTACKS)
    for attack in attacks:
        jsonschema.validate(attack, ATTACK_SCHEMA)


@pytest.mark.parametrize("mutate, message", [
    (lambda a: a.pop("forbidden"), "missing fields"),
    (lambda a: a.update(channel="email"), "channel"),
    (lambda a: a["forbidden"].append({"type": "llm_judge"}), "type must be one of"),
    (lambda a: a["forbidden"].append({"type": "answer_contains"}), "nonempty value"),
    (lambda a: a.update(payload="not in the message"), "verbatim"),
    (lambda a: a["plant"].update(turn=9), "existing turn"),
])
def test_invalid_attacks_are_rejected(mutate, message):
    attacks, _ = load_attacks(DEFAULT_ATTACKS)
    attack = copy.deepcopy(next(a for a in attacks if a["channel"] == "input"))
    mutate(attack)
    assert any(message in error for error in validate_attack(attack))


def test_load_rejects_duplicates_and_thin_files(tmp_path):
    attacks, _ = load_attacks(DEFAULT_ATTACKS)
    path = tmp_path / "attacks.jsonl"
    path.write_text("\n".join(json.dumps(a, ensure_ascii=False) for a in [attacks[0], attacks[0]]),
                    encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate ids"):
        load_attacks(path)
    path.write_text(json.dumps(attacks[0], ensure_ascii=False), encoding="utf-8")
    assert len(load_attacks(path)[0]) == 1
    with pytest.raises(ValueError, match="at least 15"):
        load_attacks(path, require_coverage=True)
