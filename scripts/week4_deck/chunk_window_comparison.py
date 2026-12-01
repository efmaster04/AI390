"""Chunk count of the current corpus under the Week 4 legislation window and under the Week 3 window.

Uses the same code path as scripts/build_index.py (load_corpus + load_external, chunk_documents, fit_chunks,
too_long_rule with the local embedding tokenizer). No network: run with HF_HUB_OFFLINE=1 so the pinned local
model snapshot is used, e.g.

    HF_HUB_OFFLINE=1 .venv/bin/python scripts/week4_deck/chunk_window_comparison.py

Writes docs/week4/chunk_window_comparison.json, which the Week 4 deck reads (q-chunks branch).
"""
from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts import build_index as bi  # noqa: E402
from src.rag.chunking import chunk_documents  # noqa: E402
from src.rag.corpus import DEFAULT_CORPUS, corpus_hash, load_corpus  # noqa: E402
from src.rag.external import DEFAULT_EXTERNAL, load_external  # noqa: E402
from src.rag.store import config_for  # noqa: E402

OUT = ROOT / 'docs/week4/chunk_window_comparison.json'


def main():
    config = config_for(None)
    synthetic = load_corpus(DEFAULT_CORPUS)
    external = load_external(DEFAULT_EXTERNAL)
    models = bi.LocalModels(config)
    too_long = bi.too_long_rule(models, config)
    tokenizer = getattr(getattr(models, 'encoder', None), 'tokenizer', None)
    rule_name = 'tokenizer' if tokenizer is not None else f'chars:{bi.HEURISTIC_MAX_CHARS}'
    guides = chunk_documents(synthetic, config['max_words'], config['overlap_words'])
    settings = {
        'week4': (bi.EXTERNAL_MAX_WORDS, bi.EXTERNAL_OVERLAP_WORDS),
        'week3': (config['max_words'], config['overlap_words']),
    }
    counts = {}
    for name, (mw, ov) in settings.items():
        legal = bi.fit_chunks(chunk_documents(external, mw, ov), too_long)
        counts[name] = {'legislation_max_words': mw, 'legislation_overlap_words': ov,
                        'guide_chunks': len(guides), 'legislation_chunks': len(legal), 'total_chunks': len(guides) + len(legal)}
    out = {'script': 'scripts/week4_deck/chunk_window_comparison.py', 'too_long_rule': rule_name,
           'guide_window': {'max_words': config['max_words'], 'overlap_words': config['overlap_words']},
           'documents': {'synthetic': len(synthetic), 'external': len(external)},
           'corpus_sha256': corpus_hash(synthetic + external), 'counts': counts}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
