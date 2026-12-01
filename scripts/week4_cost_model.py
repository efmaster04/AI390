"""Compare each turn's provider input usage with a linear context-growth model."""
import argparse
import json
from pathlib import Path

from eval.agent_tasks import ROOT, total, write_json

NOTE = "Formula form assumed (linear context growth per step, quadratic total); check against the Module 4 slide before citing."


def compare_turn(steps, source):
    n = len(steps)
    measured = [s.get("reported_input_tokens") for s in steps]
    actual = total(measured) if source != "unmeasured" else None
    delta = model = saved = None
    first = measured[0] if n and source != "unmeasured" else None
    if actual is not None and all(s["prompt_chars"] > 0 for s in steps):
        full = [m * s["prompt_chars_without_trimming"] / s["prompt_chars"] for s, m in zip(steps, measured)]
        delta = (full[-1] - full[0]) / (n - 1) if n > 1 else 0
        model = n * first + delta * n * (n - 1) / 2
        saved = sum(full) - actual
    return dict(steps=n, first_input_tokens=first, delta=delta, measured_input=actual,
                model_input=model, difference_pct=percent(actual, model), trimming_savings_tokens=saved)


def percent(actual, prediction):
    if actual in (0, None) or prediction is None:
        return None
    return 100 * (prediction - actual) / actual


def build(run):
    summary_path = run / "summary.json"
    summary = json.loads(summary_path.read_text(encoding="utf-8")) if summary_path.exists() else {}
    prices = json.loads((ROOT / "config/prices.json").read_text(encoding="utf-8"))
    input_price = next((p["price_in_per_1m_usd"] for p in prices
                        if p["provider"] == summary.get("provider") and p["model"] == summary.get("model")), None)
    rows = []
    for path in sorted((run / "traces").glob("*.json")):
        trace = json.loads(path.read_text(encoding="utf-8"))
        turns = [dict(turn=i, **compare_turn(t["steps"], trace["token_source"]))
                 for i, t in enumerate(trace["turns"], 1)]
        sums = {k: total([t[k] for t in turns]) for k in
                ("steps", "measured_input", "model_input", "trimming_savings_tokens")}
        measured_cost = trace["result"]["cost_usd"]
        modeled_cost = None
        if None not in (measured_cost, input_price, sums["measured_input"], sums["model_input"]):
            # Keep the observed output usage fixed to isolate the cost of input context.
            modeled_cost = measured_cost + (sums["model_input"] - sums["measured_input"]) * input_price / 1e6
        rows.append(dict(id=trace["task"]["id"], token_source=trace["token_source"],
                         turns=turns, **sums, cost_usd=measured_cost, model_cost_usd=modeled_cost,
                         difference_pct=percent(sums["measured_input"], sums["model_input"])))
    method = ("Untrimmed tokens and savings: derived, not measured. Scale each reported input by "
              "full/trimmed prompt characters. S is the measured first input of each turn; Δ is the "
              "mean consecutive change in derived untrimmed inputs (zero for one step). "
              "Model = n·S + Δ·n(n−1)/2. Difference = 100 × (model − measured) / measured. "
              "A task sums its turn predictions. Modeled USD retains observed output usage. "
              "The growth estimate is fitted to each turn. Scripted counts are fixtures and missing usage stays null.")
    data = dict(note=NOTE, method=method, tasks=rows)
    write_json(run / "cost_model.json", data)
    lines = [NOTE, "", method, "",
             "| Task | Token source | Steps | Reported input | Model input | Difference (%) | Saved tokens (derived) | List USD | Modeled USD |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for row in rows:
        values = [row[k] for k in ("id", "token_source", "steps", "measured_input", "model_input",
                                   "difference_pct", "trimming_savings_tokens", "cost_usd", "model_cost_usd")]
        lines.append("| " + " | ".join("—" if v is None else f"{v:.8g}" if isinstance(v, float)
                                       else str(v) for v in values) + " |")
    (run / "cost_model.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return data


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--run", type=Path, required=True)
    build(cli.parse_args().run)
