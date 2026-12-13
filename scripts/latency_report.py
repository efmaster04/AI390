"""Beldesk JSON/JSONL izlerinden saniye cinsinden gecikme dağılımları."""
import argparse
import json
import math
from pathlib import Path


def percentile(values, fraction):
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * fraction
    low = math.floor(position)
    return ordered[low] + (ordered[math.ceil(position)] - ordered[low]) * (position - low)


def read_traces(root):
    paths = [root] if root.is_file() else sorted(root.rglob("*"))
    for path in paths:
        if path.suffix not in {".json", ".jsonl"} or not path.is_file():
            continue
        with path.open(encoding="utf-8") as stream:
            records = (json.loads(line) for line in stream if line.strip()) if path.suffix == ".jsonl" else [json.load(stream)]
            for record in records:
                if isinstance(record, dict):
                    trace = record.get("trace", record)
                    if isinstance(trace, dict) and isinstance(trace.get("turns"), list):
                        if all(isinstance(t, dict) and isinstance(t.get("steps"), list) for t in trace["turns"]):
                            yield trace


def summarize(root):
    metrics = ("turn", "step", "model", "tool")
    groups = {name: {m: [] for m in metrics} for name in ("all", "error", "clean", "unknown")}
    for trace in read_traces(root):
        turns = trace["turns"]
        errors = trace.get("result", {}).get("provider_errors", trace.get("provider_errors"))
        failed = any(t.get("stop_reason") == "provider_error" for t in turns)
        group = "error" if errors or failed else "clean" if errors == 0 else "unknown"

        def add(metric, value):
            if type(value) in (float, int) and math.isfinite(value) and value >= 0:
                for name in ("all", group):
                    groups[name][metric].append(value)

        for turn in turns:
            wall = turn.get("elapsed_s")
            if wall is None and len(turns) == 1:
                wall = trace.get("totals", {}).get("elapsed_s")
            add("turn", wall)
            for step in turn["steps"]:
                timing = step.get("timing") or {}
                model = timing.get("model_s", step.get("elapsed_s"))
                add("model", model)
                tool = timing.get("tool_s")
                if step.get("tool"):
                    if tool is None:
                        obs = step.get("observation") or {}
                        result = obs.get("result") or {}
                        if isinstance(result, dict):
                            tool = result.get("timings_s", {}).get("total")
                    obs = step.get("observation") or {}
                    blocked = (obs.get("error") or {}).get("code") in {"repeated_call", "third_party_request"}
                    if not blocked and (tool != 0 or obs.get("ok")):
                        add("tool", tool)
                else:
                    tool = 0
                if model is not None and tool is not None:
                    add("step", model + tool)
    return {g: {m: {"n": len(v), "p50": percentile(v, .5), "p90": percentile(v, .9)}
                for m, v in values.items()} for g, values in groups.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    if not args.path.exists():
        parser.error("İz yolu bulunamadı.")
    print("group\tmetric\tn\tp50_s\tp90_s")
    for group, metrics in summarize(args.path).items():
        for metric, stats in metrics.items():
            values = ["null" if stats[p] is None else f"{stats[p]:.4f}" for p in ("p50", "p90")]
            print(group, metric, stats["n"], *values, sep="\t")


if __name__ == "__main__":
    main()
