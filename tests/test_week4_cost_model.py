import json

from scripts.week4_cost_model import build, compare_turn, NOTE


def step(n, chars=100, full=100):
    return dict(reported_input_tokens=n, prompt_chars=chars, prompt_chars_without_trimming=full)


def test_turn_model_resets_baseline_and_uses_untrimmed_growth(tmp_path):
    traces = tmp_path / "traces"
    traces.mkdir()
    trace = dict(task={"id": "fixture"}, token_source="fixture usage", result={"cost_usd": 0.01},
                 turns=[{"steps": [step(100), step(120), step(100, full=150)]}, {"steps": [step(300)]}])
    (traces / "fixture.json").write_text(json.dumps(trace))
    (tmp_path / "summary.json").write_text(json.dumps({"provider": "gemini", "model": "gemini-3.1-flash-lite"}))
    row = build(tmp_path)["tasks"][0]
    assert row["turns"][0]["delta"] == 25
    assert row["measured_input"] == 620 and row["model_input"] == 675
    assert row["difference_pct"] == 100 * 55 / 620 and row["trimming_savings_tokens"] == 50
    assert row["turns"][1]["model_input"] == 300
    assert row["model_cost_usd"] == 0.01 + 55 * 0.25 / 1e6
    assert json.loads((tmp_path / "cost_model.json").read_text())["note"] == NOTE
    assert (tmp_path / "cost_model.md").read_text().startswith(NOTE)


def test_missing_or_unmeasured_usage_stays_null():
    for steps, source in [([step(None)], "provider usage"), ([step(120)], "unmeasured"), ([], "fixture usage")]:
        row = compare_turn(steps, source)
        assert row["measured_input"] is row["model_input"] is row["trimming_savings_tokens"] is None
