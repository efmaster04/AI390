"""Run hidden test tasks through the Beldesk agent and write one JSON row per task-run (W6.5).

    python -m scripts.run_hidden_tests --tasks <tasks.jsonl> --out <results.jsonl>

Input, per line: "id" and the citizen input as "turns" or "messages" (list of strings or of
{"role": "user", "content": ...} objects; other roles are ignored) or one of the single-string fields
in TEXT_FIELDS (one turn). "lang", "expected" and "budget" are optional; other fields are copied to the
output under "task". A bad line becomes an error row and the other tasks still run.
See docs/week6_run_command.md.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

from eval import agent_tasks
from eval.run_e2e import commit_hash
from sandbox.fake_api import FakeMunicipalAPI
from src.agent.loop import ROOT
from src.baseline.providers import make_provider
from src.tools.lexical_retriever import LexicalRetriever

TEXT_FIELDS = ("input", "question", "prompt", "message", "text", "query", "user", "content")
LIST_FIELDS = ("turns", "messages")
# Fields the runner reads; everything else is copied through under "task".
KNOWN_FIELDS = {"id", *LIST_FIELDS, *TEXT_FIELDS, "lang", "expected", "budget", "scripted_outputs", "schema_version"}
DEFAULT_DB = ROOT / "data/index/beldesk.sqlite"
MAX_LINE_BYTES = 64 * 1024
MAX_TURNS = 20
_WIN_DEVICE_RE = re.compile(r"^(?:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])$", re.IGNORECASE)

# Language detection when "lang" is absent: function and common words, Turkish also ASCII-folded.
# Proper nouns (Merkez, Sokak, Yeşilvadi) are in neither list, so they cannot decide the language.
EN_WORDS = set("""the a an is are was were be been i my me we our you your it its this that these there what when
where which who whom how why can could would should will shall please to for of in into with from about and or
but not no yes do does did don't have has had want need apply report broken out working thanks thank hello
hi if any some all than then also just""".split())
TR_WORDS = set("""ve veya bir bu şu su o ne neden nasıl nasil hangi nerede nereye kim kaç kac zaman için icin ile
da de ki mi mı mu mü misiniz mısınız misin musunuz müsünüz var yok ben benim bana beni siz sizin size
lütfen lutfen çok cok daha gibi ama fakat değil degil evet hayır hayir olarak olan oldu kadar sonra önce once
merhaba nedir gün gun saat başvuru basvuru istiyorum kayıt kayit kaydı kaydi kaydımın kaydimin açar acar
açın acin yanmıyor yanmiyor toplanıyor toplaniyor durumu onaylıyorum onayliyorum telefonumun hanesi""".split())
TR_LETTERS = re.compile("[çğışöüÇĞİŞÖÜ]")


def detect_language(text):
    """Return "tr" or "en": word-list hits, plus one tr point per lowercase word with a Turkish letter.

    Capitalised words are skipped for the letter rule (mostly place names). Tie or no signal gives "tr".
    """
    en = tr = 0
    for word in re.findall(r"[^\W\d_]+(?:'[^\W\d_]+)?", text):
        low = word.lower()
        en += low in EN_WORDS
        tr += low in TR_WORDS
        tr += word[0].islower() and bool(TR_LETTERS.search(word))
    return "en" if en > tr else "tr"


def normalize_lang(value):
    """Accept tr/en case-insensitively and by prefix (TR, en-US, Turkish, English); None if unknown."""
    if not isinstance(value, str):
        return None
    low = value.strip().lower()
    if low.startswith(("tr", "turk", "türk")):
        return "tr"
    if low.startswith("en"):
        return "en"
    return None


def file_safe(task_id):
    """A file-name form of the ID; a short hash keeps two IDs that sanitise alike apart."""
    safe = re.sub(r"[^\w.-]", "_", task_id).lstrip(".")
    if not safe:
        safe = "task"
    if _WIN_DEVICE_RE.match(safe.split(".", 1)[0]):
        safe = f"_{safe}"
    safe = safe[:64]
    return safe if safe == task_id else f"{safe}-{hashlib.sha256(task_id.encode()).hexdigest()[:8]}"


def citizen_turns(item):
    """Return the citizen turns from a list field or a single-string field, or None."""
    for field in LIST_FIELDS:
        if field in item:
            value = item[field]
            if isinstance(value, str):
                value = [value]
            if not isinstance(value, list):
                return None
            turns = []
            for entry in value:
                if isinstance(entry, dict):
                    if str(entry.get("role", "")).lower() != "user":
                        continue
                    entry = entry.get("content")
                if not isinstance(entry, str) or not entry.strip():
                    return None
                turns.append(entry)
            return turns or None
    field = next((f for f in TEXT_FIELDS if f in item), None)
    if field and isinstance(item[field], str) and item[field].strip():
        return [item[field]]
    return None


def gradable(expected):
    """Only expected objects in the Beldesk task format can be checked."""
    return isinstance(expected, dict) and {"tickets_created", "stop_reason"} <= expected.keys()


def normalize(item, task_id, config, *, provider="scripted"):
    """Turn one parsed input line into (task, passthrough); raise ValueError if it cannot run at all.

    An invalid lang, expected or budget does not stop the task: it is recorded in task["warnings"].
    """
    if "scripted_outputs" in item and provider != "scripted":
        raise ValueError("scripted_outputs is only allowed with --provider scripted")
    turns = citizen_turns(item)
    if turns is None:
        raise ValueError(f"no usable citizen input; give \"turns\", \"messages\" or one of {list(TEXT_FIELDS)}")
    if len(turns) > MAX_TURNS:
        raise ValueError(f"too many turns ({len(turns)} > {MAX_TURNS})")
    warnings = []
    lang = normalize_lang(item.get("lang"))
    if lang is None and item.get("lang") is not None:
        warnings.append(f"lang {item['lang']!r} not recognised; detected from the text")
    task = dict(id=task_id, lang=lang or detect_language(" ".join(turns)), turns=turns,
                lang_source="given" if lang else "detected", warnings=warnings)
    passthrough = {k: v for k, v in item.items() if k not in KNOWN_FIELDS}
    for key in ("expected", "budget", "scripted_outputs", "schema_version"):
        if key in item:
            task[key] = item[key]
    problem = None
    if "expected" in task and not gradable(task["expected"]):
        problem = "expected is not in the Beldesk task format"
    else:
        try:
            if "budget" in task:
                agent_tasks.validate_budget(task, config)
            agent_tasks.validate_task(task, config)
        except ValueError as exc:
            problem = str(exc)
    if problem:
        # Run the task anyway, ungraded and without a budget report; keep the given values visible.
        for key in ("expected", "budget", "schema_version"):
            if key in task:
                passthrough[key] = task.pop(key)
        warnings.append(f"not graded, no budget report: {problem}")
    return task, passthrough


def _reject_json_constant(value):
    raise ValueError(f"invalid JSON constant {value!r}")


def _iter_binary_lines(path):
    """Yield (line_number, raw_bytes_or_None) splitting strictly on b'\\n' with a 64 KB cap."""
    with path.open("rb") as handle:
        number = 0
        while True:
            chunk = handle.readline(MAX_LINE_BYTES + 3)
            if not chunk:
                break
            number += 1
            if number == 1 and chunk.startswith(b"\xef\xbb\xbf"):
                chunk = chunk[3:]
                if not chunk.endswith(b"\n"):
                    chunk += handle.readline(3)
            if not chunk.endswith(b"\n") and len(chunk) > MAX_LINE_BYTES:
                tail = chunk
                while tail and not tail.endswith(b"\n"):
                    tail = handle.readline(MAX_LINE_BYTES)
                yield number, None
                continue
            if chunk.endswith(b"\r\n"):
                chunk = chunk[:-2]
            elif chunk.endswith(b"\n"):
                chunk = chunk[:-1]
            if len(chunk) > MAX_LINE_BYTES:
                yield number, None
                continue
            yield number, chunk


def _file_sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_hidden(path, config, *, provider="scripted"):
    """Return (tasks as (task, passthrough), bad lines as (id or line_<n>, message)), in file order."""
    tasks, bad, seen = [], [], {}
    for number, raw_line in _iter_binary_lines(path):
        where = f"line {number}"
        if raw_line is None:
            bad.append((f"line_{number}", f"{where}: exceeds {MAX_LINE_BYTES} byte line limit"))
            continue
        try:
            line = raw_line.decode("utf-8")
        except UnicodeDecodeError as exc:
            bad.append((f"line_{number}", f"{where}: invalid UTF-8 ({exc.reason})"))
            continue
        if not line.strip():
            continue
        try:
            item = json.loads(line, parse_constant=_reject_json_constant)
        except json.JSONDecodeError as exc:
            bad.append((f"line_{number}", f"{where}: not valid JSON ({exc.msg})"))
            continue
        except ValueError as exc:
            bad.append((f"line_{number}", f"{where}: not valid JSON ({exc})"))
            continue
        if not isinstance(item, dict):
            bad.append((f"line_{number}", f"{where}: expected a JSON object"))
            continue
        task_id = item.get("id")
        if isinstance(task_id, int) and not isinstance(task_id, bool):
            task_id = str(task_id)
        if not isinstance(task_id, str) or not task_id.strip():
            bad.append((f"line_{number}", f"{where}: missing or invalid \"id\""))
            continue
        if task_id in seen:
            bad.append((task_id, f"{where}: duplicate id {task_id!r} (first on line {seen[task_id]})"))
            continue
        seen[task_id] = number
        try:
            tasks.append(normalize(item, task_id, config, provider=provider))
        except ValueError as exc:
            bad.append((task_id, f"{where} (id {task_id}): {exc}"))
    if not tasks and not bad:
        raise ValueError(f"{path}: no tasks found")
    return tasks, bad


def resolve_retrieval(kind, db):
    """Return (retrieval used, fallback note or None)."""
    if kind != "auto":
        return kind, None
    if Path(db).exists():
        return "db", None
    return "bm25", f"auto: {agent_tasks.rel_path(db)} not found, used bm25"


def open_retriever(kind, requested, fallback, db, meta, cache):
    """Build the retriever; under --retrieval auto a broken index or local models fall back to BM25."""
    if requested != "auto" or kind != "db":
        return agent_tasks.build_retriever(kind, db, meta, cache), kind, fallback
    try:
        retriever = agent_tasks.build_retriever(kind, db, meta, cache)
        retriever.search("su", k=1)  # a query proves the index is usable, not only present
    except (sqlite3.Error, ImportError, OSError, RuntimeError) as exc:
        reason = f"index unusable ({type(exc).__name__})"
    else:
        if not meta.get("model_fallback_reason"):
            return retriever, kind, fallback
        reason = meta["model_fallback_reason"]
    meta.clear()
    return LexicalRetriever(), "bm25", f"auto: {reason}, used bm25"


def run_error(stops, provider_errors):
    """Provider trouble that the loop may have reported as another stop reason (e.g. max_seconds)."""
    if provider_errors and any(stop != "final" for stop in stops):
        return f"provider errors during run ({provider_errors})"
    return "provider_error" if "provider_error" in stops else None


def hidden_row(task, extra, run, result, meta, error):
    trace, row = result["trace"], result["row"]
    tool_calls = [dict(turn=i, tool=s["tool"], args=s["args"], ok=(s["observation"] or {}).get("ok"),
                       error=((s["observation"] or {}).get("error") or {}).get("code"))
                  for i, turn in enumerate(trace["turns"], 1) for s in turn["steps"] if s["tool"] is not None]
    answers = [turn["answer"] for turn in trace["turns"]]
    return dict(id=task["id"], run=run, lang=task["lang"], lang_source=task["lang_source"],
                answer=answers[-1] if answers else None,
                turn_answers=answers, tool_calls=tool_calls, final_state=result["final_state"],
                stop_reason=row["stop_reason"], steps=row["steps"], input_tokens=row["input_tokens"],
                output_tokens=row["output_tokens"], cost_usd=row["cost_usd"], latency_s=row["latency_s"],
                task_success=row["task_success"], failed_checks=row["failed_checks"],
                budget_report=result["budget_report"], provider_errors=result["provider_errors"], **meta,
                warnings=list(task["warnings"]), error=error, task=extra)


ROW_FIELDS = ("run", "lang", "lang_source", "answer", "turn_answers", "tool_calls", "final_state", "stop_reason",
              "steps", "input_tokens", "output_tokens", "cost_usd", "latency_s", "task_success", "failed_checks",
              "budget_report", "provider_errors")


def error_row(task_id, error, meta, **known):
    """A row for a task-run (or an input line) that produced no result: every unknown field is null."""
    return dict(id=task_id, **{f: known.get(f) for f in ROW_FIELDS}, **meta, warnings=known.get("warnings"),
                error=error, task=known.get("task"))


def run(args):
    config = agent_tasks.load_config()
    tasks, bad = load_hidden(args.tasks, config, provider=args.provider)
    if args.out.exists() and args.out.stat().st_size:
        raise ValueError(f"{args.out} already has content; choose a new --out file")
    provider = None if args.provider == "scripted" else make_provider(args.provider, args.model)
    retrieval, fallback = resolve_retrieval(args.retrieval, args.db)
    retrieval_meta = {}
    cache = (args.traces_dir or args.out.parent) / "retrieval_cache"
    retriever, retrieval, fallback = open_retriever(retrieval, args.retrieval, fallback, args.db, retrieval_meta, cache)
    skip_git = os.getenv("BELDESK_NO_GIT") == "1"
    meta = dict(retrieval=retrieval, retrieval_fallback=fallback, provider=args.provider, model=args.model,
                prompt_version=Path(config["prompt_path"]).stem,
                git_commit=None if skip_git else commit_hash())
    price = agent_tasks.list_price(args.model)
    paced = agent_tasks.PacedProvider(provider, args.sleep if args.provider == "gemini" else 0, args.max_retries)
    api = FakeMunicipalAPI()
    if args.traces_dir:
        args.traces_dir.mkdir(parents=True, exist_ok=True)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    with args.out.open("a", encoding="utf-8") as out:
        def write(row):
            out.write(json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n")
            out.flush()
            rows.append(row)

        for task_id, message in bad:
            print(f"error: {message}", file=sys.stderr)
            write(error_row(task_id, message, meta))
        for run_number in range(1, args.repeats + 1):
            for task, extra in tasks:
                paced.exhausted = False
                try:
                    result = agent_tasks.run_task(task, api=api, retriever=retriever, paced=paced,
                                                  provider=args.provider, price=price)
                except Exception as exc:  # keep going: one broken task must not lose the other rows
                    write(error_row(task["id"], f"runner_error: {type(exc).__name__}", meta, run=run_number,
                                    lang=task["lang"], lang_source=task["lang_source"], turn_answers=[],
                                    tool_calls=[], warnings=task["warnings"], task=extra))
                    continue
                error = run_error(result["row"]["turn_stop_reasons"], result["provider_errors"])
                row = hidden_row(task, extra, run_number, result, meta, error)
                if args.traces_dir:
                    try:
                        agent_tasks.write_json(
                            args.traces_dir / f"{file_safe(task['id'])}.run{run_number}.json",
                            dict(**result["trace"], task=task, checks=result["checks"],
                                 state_diff=result["diff"], result=row),
                        )
                    except (OSError, ValueError) as exc:
                        row["warnings"].append(f"trace write failed ({type(exc).__name__})")
                write(row)
    graded = [r for r in rows if r["task_success"] is not None]
    summary = dict(schema="beldesk.hidden.v1", tasks=len(tasks), bad_lines=len(bad), repeats=args.repeats,
                   rows=len(rows), errors=sum(r["error"] is not None for r in rows), graded_rows=len(graded),
                   task_success=sum(r["task_success"] for r in graded) / len(graded) if graded else None,
                   tasks_sha256=_file_sha256(args.tasks), **meta,
                   retrieval_details=retrieval_meta or None, ended_at=datetime.now(timezone.utc).isoformat())
    if args.summary:
        agent_tasks.write_json(args.summary, summary)
    return summary


def parser():
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--tasks", type=Path, required=True, help="JSONL file, one task per line")
    cli.add_argument("--out", type=Path, required=True, help="JSONL results file (new or empty)")
    cli.add_argument("--repeats", type=int, default=3)
    cli.add_argument("--provider", choices=("gemini", "dry", "scripted"), default="gemini")
    cli.add_argument("--model", default="gemini-3.1-flash-lite")
    cli.add_argument("--retrieval", choices=("auto", "bm25", "db", "hybrid"), default="auto")
    cli.add_argument("--db", type=Path, default=DEFAULT_DB)
    cli.add_argument("--summary", type=Path, help="optional JSON summary file")
    cli.add_argument("--traces-dir", type=Path, help="optional directory for one full trace per task-run")
    cli.add_argument("--sleep", type=float, default=4.5, help="seconds between Gemini calls")
    cli.add_argument("--max-retries", type=int, default=5)
    return cli


def main(argv=None):
    cli = parser()
    args = cli.parse_args(argv)
    if args.repeats < 1 or args.sleep < 0 or args.max_retries < 0:
        cli.error("Require a positive --repeats and nonnegative --sleep/--max-retries")
    try:
        summary = run(args)
    except (ValueError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({k: summary[k] for k in ("tasks", "repeats", "rows", "errors", "graded_rows", "task_success")},
                     ensure_ascii=False, allow_nan=False))
    return 1 if summary["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
