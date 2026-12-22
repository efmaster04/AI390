"""Run and evaluate a final demo use case."""

import argparse
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sqlite3
import sys


def turn_override(value):
    number, separator, message = value.partition("=")
    try:
        turn = int(number)
    except ValueError:
        turn = 0
    if turn < 1 or not separator or not message.strip():
        raise argparse.ArgumentTypeError("Use N=TEXT with a positive turn number and nonempty text.")
    return turn, message


def apply_variations(task, overrides):
    turns = list(task["turns"])
    for number, message in overrides.items():
        if number > len(turns):
            raise ValueError(f'{task["id"]} has {len(turns)} citizen turn(s). Turn {number} cannot be changed.')
        turns[number - 1] = message
    changed = [number for number, (original, current) in enumerate(zip(task["turns"], turns), 1)
               if original != current]
    return {**task, "turns": turns}, changed


def observation_summary(observation):
    if observation is None:
        return "No tool result"
    if observation["ok"]:
        result = observation["result"]
        if "passages" in result:
            result = {"doc_id": [passage["doc_id"] for passage in result["passages"]]}
        summary = "ok " + json.dumps(result, ensure_ascii=False)
    else:
        error = observation["error"]
        summary = f'error {error["code"]}: {error["message"]}'
    summary = " ".join(summary.splitlines())
    return summary if len(summary) <= 300 else summary[:299] + "…"


def print_result(result):
    for number in result["changed_turns"]:
        print(f"VARIATION: turn {number} changed; pass criteria were written for the original text")
    expected = result["expected_outcome"]
    print(f'{result["id"]} · {result["title"]}')
    print(f"Expected outcome: {expected}")
    for event in result["events"]:
        kind = event["type"]
        if kind == "user":
            print(f'\nCitizen (turn {event["turn"]}): {event["text"]}')
        elif kind == "step":
            if event["tool"]:
                args = json.dumps(event["args"], ensure_ascii=False)
                print(f'  step {event["step"]} · tool {event["tool"]} {args}')
            else:
                print(f'  step {event["step"]} · {event["action"] or "model"}')
            timing = event["timing"]
            print(f'    {observation_summary(event["observation"])} · '
                  f'model_s={timing["model_s"]:.3f} · tool_s={timing["tool_s"]:.3f}')
        elif kind == "answer":
            print(f'Agent: {event["text"]}')

    checks = result["checks"]
    print(f'\nexpected: {expected} · observed: {result["verdict"]}')
    print(f"Checks passed: {sum(bool(ok) for ok in checks.values())}/{len(checks)}")
    for name, reason in result["failed_checks"].items():
        print(f"  Failed {name}: {reason}")
    budget = result["budget_report"]
    tokens = budget["total_tokens"]["used"]
    print(f'Total time: {budget["latency_s"]["used"]:.3f}s · '
          f'Total tokens: {tokens if tokens is not None else "not reported"}')


def fail(message):
    print("Error: " + " ".join(message.splitlines()), file=sys.stderr)
    return 2


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case_id", help="Final case ID (F1, F2, F3) or all")
    parser.add_argument("--provider", choices=("gemini", "scripted"), default="gemini")
    parser.add_argument("--model", help="Model name (defaults to the demo model)")
    parser.add_argument("--retrieval", choices=("auto", "db", "bm25"), default="auto")
    parser.add_argument("--turn", type=turn_override, action="append", default=[], metavar="N=TEXT",
                        help="Replace a 1-based citizen turn in each selected case")
    parser.add_argument("--json", type=Path, metavar="PATH",
                        help="Write the full demo trace (an array when running all)")
    args = parser.parse_args(argv)

    try:
        from tools.demo import cases, server

        tasks = cases.load_cases()
    except (ImportError, OSError, ValueError) as exc:
        return fail(f"Cannot load the demo cases: {exc}")

    if args.case_id != "all" and args.case_id not in tasks:
        return fail(f"Unknown case ID {args.case_id!r}. Choose {', '.join(tasks)} or all.")
    selected = tasks.values() if args.case_id == "all" else [tasks[args.case_id]]
    overrides = dict(args.turn)
    try:
        selected = [apply_variations(task, overrides) for task in selected]
    except ValueError as exc:
        return fail(str(exc))

    if args.retrieval == "db" and not server.DEFAULT_DB.is_file():
        return fail("Missing SQLite index. Select --retrieval bm25.")
    try:
        # Sunucunun Türkçe kurulum mesajları terminal izine karışmasın.
        with redirect_stdout(StringIO()):
            demo = server.Demo(args.provider, "bm25" if args.retrieval == "bm25" else "auto",
                               server.DEFAULT_DB, 500, args.model or server.MODEL)
    except (ImportError, OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        if args.provider == "gemini" and str(exc) == "GEMINI_API_KEY is not set":
            return fail("GEMINI_API_KEY is not set. Use --provider scripted to run offline.")
        return fail(f"Demo setup failed: {exc}")

    results = []
    run_error = None
    try:
        for task, changed in selected:
            result = demo.run_case(task)
            result.update(title=task["title"], expected_outcome=task["expected_outcome"],
                          changed_turns=changed, provider=args.provider)
            results.append(result)
            if result["error"]:
                reason = {"provider_error": f"{args.provider} provider request failed",
                          "max_seconds": "the run timed out"}[result["error"]]
                run_error = f'{task["id"]}: {reason}.'
                break
    except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
        run_error = f'Demo run failed ({task["id"]}): {exc}'
    finally:
        demo.close()

    if args.json is not None and results:
        payload = results if args.case_id == "all" else results[0]
        try:
            args.json.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        except OSError as exc:
            return fail(f"Cannot write JSON trace: {exc}")
    if run_error:
        return fail(run_error)

    for index, result in enumerate(results):
        if index:
            print()
        print_result(result)
    return int(any(result["verdict"] != result["expected_outcome"] for result in results))


if __name__ == "__main__":
    raise SystemExit(main())
