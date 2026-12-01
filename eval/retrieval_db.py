"""Measure a retrieval test set against a local SQLite index."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
from statistics import mean, median

from eval.retrieval_week3 import git_state, score_retrieval
from eval.stats import wilson_ci
from eval.week3_provenance import CASES, read_cases
from src.rag.corpus import digest
from src.rag.models import LocalModels
from src.rag.store import DEFAULT_DB, SqliteRetriever, utc_now

DEFAULT_MODES = ("bm25", "dense", "hybrid")
MODEL_ERRORS = (ImportError, OSError, RuntimeError)


def parse_modes(value):
    modes = tuple(dict.fromkeys(mode.strip() for mode in value.split(",")))
    if any(mode not in {*DEFAULT_MODES, "auto"} for mode in modes):
        raise argparse.ArgumentTypeError("choose comma-separated modes from bm25,dense,hybrid,auto")
    return modes


def configure_models(retriever, modes, rerank):
    dense_requested = any(mode != "bm25" for mode in modes)
    has_embeddings = dense_requested and retriever.has_embeddings
    dense_reason = None if has_embeddings else "No indexed embeddings for the configured model"
    if has_embeddings or rerank:
        try:
            retriever.models = LocalModels(retriever.config)
        except MODEL_ERRORS as exc:
            reason = f"Local embedding model unavailable: {exc}"
            return dense_reason or reason, reason if rerank else None
    if rerank:
        try:
            # Yeniden sıralayıcı ilk çağrıda yüklenir. Yükleme süresini ölçüme katma.
            retriever.models.rerank("su", ["su aboneliği"])
        except MODEL_ERRORS as exc:
            return dense_reason, f"Local reranker unavailable: {exc}"
    return dense_reason, None


def measure(retriever, cases, mode, k, rerank):
    rows, scores, latencies = [], [], []
    language_hits = defaultdict(list)
    case_type_hits = defaultdict(list)
    response = retriever.search("su aboneliği", role="public", k=k, mode=mode, rerank=rerank)
    for case in cases:
        response = retriever.search(case["text"], role="public", k=k, mode=mode, rerank=rerank)
        results = response["results"]
        first_rank = None
        if case["answerable"]:
            score = score_retrieval(results, case["gold"], gold_groups=case.get("gold_groups"))
            scores.append(score)
            first_rank = score["first_relevant_rank"]
            language = case.get("lang") or case.get("language")
            if language and k >= 5:
                language_hits[language].append(score["hit"]["5"])
            if k >= 5:
                case_type_hits[case.get("case_type", "unspecified")].append(score["hit"]["5"])
        latencies.append(response["timings_s"]["total"])
        rows.append({
            "case_id": case["id"],
            "answerable": case["answerable"],
            "results": [{key: result[key] for key in ("chunk_id", "doc_id", "passage_id")}
                        for result in results],
            "first_relevant_rank": first_rank,
        })

    n = len(scores)
    hits = {}
    for cutoff in (1, 3, 5, 10):
        if cutoff <= k:
            value, lower, upper = wilson_ci(sum(score["hit"][str(cutoff)] for score in scores), n)
            hits[str(cutoff)] = {"value": value, "n": n, "ci95": [lower, upper]}
    return rows, {
        "status": "ok",
        "mode_used": response["mode_used"],
        "rerank": response["rerank"],
        "hit_at_k": hits,
        "mrr": {"value": mean(score["reciprocal_rank"] for score in scores), "n": n},
        "mean_latency_s": mean(latencies),
        "latency_p50_s": median(latencies),
        **({"by_case_type": {kind: {"hit_at_5": mean(values), "n": len(values)}
                             for kind, values in sorted(case_type_hits.items())}} if case_type_hits else {}),
        **({"by_language": {lang: {"hit_at_5": mean(values), "n": len(values)}
                            for lang, values in sorted(language_hits.items())}} if language_hits else {}),
    }


def run(db_path, out_dir, *, modes=DEFAULT_MODES, rerank=True, k=10, cases_path=CASES, label=None):
    timestamp = utc_now()
    git = git_state()
    cases_path = Path(cases_path)
    cases_hash = digest(cases_path.read_bytes())
    cases = read_cases(cases_path)
    if digest(cases_path.read_bytes()) != cases_hash:
        raise ValueError("Test set changed while reading")
    n_answerable = sum(case["answerable"] for case in cases)
    if not n_answerable:
        raise ValueError("Need answerable questions to measure retrieval")

    retriever = SqliteRetriever(db_path, log=False, caller="eval.retrieval_db")
    if not 1 <= k <= retriever.config["candidate_k"]:
        raise ValueError("k must be between 1 and candidate_k")
    stats = retriever.stats()
    dense_reason, rerank_reason = configure_models(retriever, modes, rerank)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    summaries = {}
    for mode in modes:
        if mode in ("dense", "hybrid") and dense_reason:
            summaries[mode] = {"status": "skipped", "reason": dense_reason}
            continue
        rows, summary = measure(retriever, cases, mode, k, rerank and rerank_reason is None)
        (out / f"rankings_{mode}.jsonl").write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8"
        )
        summaries[mode] = summary

    state = {
        "script": "eval/retrieval_db.py",
        "timestamp_utc": timestamp,
        "git_commit": git["commit"],
        "git_dirty": git["dirty"],
        "cases_path": str(cases_path),
        "cases_sha256": cases_hash,
        "label": label if label is not None else cases_path.stem,
        "db_stats": stats,
        "k": k,
        "rerank_requested": rerank,
        "rerank_unavailable_reason": rerank_reason,
        "n_answerable": n_answerable,
        "n_unanswerable_controls": len(cases) - n_answerable,
        "metric_note": "Hit rates and MRR are computed on the saved top-k rankings.",
        "modes": summaries,
    }
    (out / "summary.json").write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n",
                                     encoding="utf-8")
    return state


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--db", type=Path, default=DEFAULT_DB)
    cli.add_argument("--out-dir", type=Path, required=True)
    cli.add_argument("--cases", type=Path, default=CASES, help="Retrieval cases in JSONL format")
    cli.add_argument("--label", help="Run label (defaults to the cases filename without extension)")
    cli.add_argument("--modes", type=parse_modes, default=DEFAULT_MODES)
    cli.add_argument("--rerank", action=argparse.BooleanOptionalAction, default=True)
    cli.add_argument("--k", type=int, default=10)
    args = cli.parse_args(argv)
    try:
        run(args.db, args.out_dir, modes=args.modes, rerank=args.rerank, k=args.k,
            cases_path=args.cases, label=args.label)
    except ValueError as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
