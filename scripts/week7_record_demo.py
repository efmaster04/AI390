"""Üç final vakasını demo sunucusuyla aynı ayarlarda kaydet."""
import argparse
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.demo import cases, server


def revision():
    # Normal dizin, bağlı worktree ve paketlenmiş referanslar.
    directory = ROOT / ".git"
    try:
        if directory.is_file():
            directory = ROOT / directory.read_text().split("gitdir: ", 1)[1].strip()
        value = (directory / "HEAD").read_text().strip()
        if value.startswith("ref: "):
            ref = value[5:]
            common = directory / "commondir"
            if common.exists():
                directory = directory / common.read_text().strip()
            if (directory / ref).exists():
                value = (directory / ref).read_text().strip()
            else:
                value = next(line.split()[0] for line in (directory / "packed-refs").read_text().splitlines()
                             if line.endswith(" " + ref))
        if re.fullmatch("[0-9a-f]{40,64}", value):
            return value
    except (OSError, IndexError, StopIteration):
        pass
    return "unknown"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("gemini", "scripted"), required=True)
    parser.add_argument("--model", default=server.MODEL)
    parser.add_argument("--retrieval", choices=("db", "bm25"), default="bm25")
    parser.add_argument("--out", type=Path, default=cases.RECORDINGS)
    args = parser.parse_args(argv)
    if args.provider == "scripted" and args.out.resolve() == cases.RECORDINGS.resolve():
        parser.error("Use a temporary --out directory for scripted fixtures.")
    if args.retrieval == "db" and not server.DEFAULT_DB.is_file():
        parser.error("Missing SQLite index. Select --retrieval bm25.")
    demo = server.Demo(args.provider, "auto" if args.retrieval == "db" else "bm25",
                       server.DEFAULT_DB, 500, args.model)
    try:
        commit = revision()
        results = []
        for task in demo.cases.values():
            result = demo.run_case(task)
            if result["error"]:
                raise SystemExit(f'{task["id"]}: {result["error"]}. No recordings replaced.')
            result.update(commit=commit, provider=args.provider)
            print(task["id"], "expected", task["expected_outcome"], "observed", result["verdict"])
            results.append(result)
        args.out.mkdir(parents=True, exist_ok=True)
        for result in results:
            path = args.out / (result["id"] + ".json")
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(path)
    finally:
        demo.close()


if __name__ == "__main__":
    main()
