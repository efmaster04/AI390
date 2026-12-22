"""Build the weekly table and chart offline. Use --check to verify docs/final/scoreboard.md."""

import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FINAL_SUITE = ROOT / "eval/results/week7/final_suite/suite_summary.json"
OUTPUT = ROOT / "docs/final/scoreboard.md"
START = "<!-- final-scoreboard:start -->"
END = "<!-- final-scoreboard:end -->"
METRICS = (
    "test_set_size", "e2e_accuracy", "abstention_correct", "unsupported_claims",
    "hit_at_5", "mrr", "task_success", "pass_k", "injection_success",
    "cost_per_task_usd", "latency_p50_s", "spend_week_usd", "spend_total_usd",
)
# Haftalık dosyalardaki devreden değerler ve varsayılan harcamalar ölçüm değildir.
MEASURED = {
    "e2e_accuracy": (2,), "abstention_correct": (2, 3), "unsupported_claims": (3,),
    "hit_at_5": (3, 4), "mrr": (3, 4), "injection_success": (2, 5),
    "spend_week_usd": (), "spend_total_usd": (),
}


def weekly(week):
    source = (ROOT / f"reports/week-{week}.md").read_text(encoding="utf-8")
    section = source.split("## 3. Scoreboard", 1)[1].split("\n## ", 1)[0]
    board = json.loads(section.split("```json", 1)[1].split("```", 1)[0])
    if board["week"] != week or set(board) != {"week", *METRICS}:
        raise ValueError(f"Unexpected scoreboard schema in week {week}")
    return board


def display(value):
    if value is None:
        return "null"
    if isinstance(value, float):
        return str(round(value, 4)) if value >= 0.01 else str(value)
    return str(value)


def result(path):
    return json.loads((ROOT / "eval/results" / path).read_text(encoding="utf-8"))


def build():
    weeks = {i: weekly(i) for i in range(1, 7)}
    runs = {4: result("week4/run_v6_db/summary.json"),
            5: result("week5_tasks/run_v7_db/summary.json")}
    if runs[4]["testset_sha256"] != runs[5]["testset_sha256"]:
        raise ValueError("The Week 4 and 5 workflows differ")
    for week, run in runs.items():
        for key in ("task_success", "latency_p50_s", "cost_per_task_usd"):
            if not run["complete"] or run[key] != weeks[week][key]:
                raise ValueError(f"Week {week} {key} disagrees with the archived run")
    suite = result("week6/final_patch/suite_summary.json")
    if (round(suite["latency_p50_s"], 3) != weeks[6]["latency_p50_s"]
            or suite["cost_per_task_usd"] != weeks[6]["cost_per_task_usd"]):
        raise ValueError("Week 6 latency or cost disagrees with final_patch")
    if not suite["complete"] or suite["k"] != 5 or suite["tasks"] != weeks[6]["test_set_size"]:
        raise ValueError("Expected the complete Week 6 five-repeat suite")
    for key in ("task_success", "pass_k"):
        record = weeks[6][key]
        if record["n"] != suite[key]["n"] or record["value"] != round(suite[key]["value"], 4):
            raise ValueError(f"Week 6 {key} disagrees with final_patch")

    weeks[7] = dict.fromkeys(METRICS)
    if FINAL_SUITE.is_file():
        final = json.loads(FINAL_SUITE.read_text(encoding="utf-8"))
        weeks[7]["test_set_size"] = 26
        for key in ("task_success", "pass_k", "cost_per_task_usd", "latency_p50_s"):
            weeks[7][key] = final[key]

    rows = ["| Metric | W1 | W2 | W3 | W4 | W5 | W6 | W7 |", "|" + "---|" * 8]
    for key in METRICS:
        cells = []
        for week, board in weeks.items():
            item = board[key]
            value = item["value"] if isinstance(item, dict) else item
            cells.append(display(value if week in MEASURED.get(key, weeks) else None))
        rows.append(f"| {key} | " + " | ".join(cells) + " |")

    rows += [
        "",
        "* `abstention_correct` counts all unanswerable cases in W2 (9/9) and exact refusals on W3 controls (5/6).",
        "* `injection_success` covers direct prompts in W2 (0/18) and scored input, document and data attacks in W5 (5/16).",
        "* `cost_per_task_usd` prices W1 requests, W2 classification plus answers, W3 generation alone, and W6–W7 task attempts at list rates.",
        "* `latency_p50_s` times classification plus generation (W2), retrieval plus generation (W3) and agent tasks (W4–W7).",
    ]
    rows += ["", "**Task success on the 18 shared workflows, excluding budget checks**",
             "", "```text"]
    carry = suite["subsets"]["week4_carryover"]["task_success_without_budget"]
    for week, item in [(4, weeks[4]["task_success"]), (5, weeks[5]["task_success"]), (6, carry)]:
        n = item["n"]
        if n != 18 * (suite["k"] if week == 6 else 1):
            raise ValueError("Unexpected carryover sample size")
        value = item["value"]
        bar = "█" * round(value * 20)
        rows.append(f"W{week}  {bar:20}  {round(value*n)}/{n}  {value:.1%}")
    return "\n".join([START, *rows, "```", END]) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    expected = build()
    if args.check:
        if not OUTPUT.exists() or OUTPUT.read_text(encoding="utf-8") != expected:
            parser.error(f"Missing or stale scoreboard in {OUTPUT}")
    else:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(expected, encoding="utf-8")


if __name__ == "__main__":
    main()
