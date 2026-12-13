"""Gemini bağlantı ve düşünme ayarlarını aynı kısa istekle canlı karşılaştırır."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
from time import perf_counter

import requests


MODEL = "gemini-3.1-flash-lite"
URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
COUNTERS = ("promptTokenCount", "candidatesTokenCount", "thoughtsTokenCount",
            "cachedContentTokenCount", "totalTokenCount")


def probe(client, headers, budget):
    config = {"temperature": 0, "seed": 42, "maxOutputTokens": 64}
    if budget is not None:
        config["thinkingConfig"] = {"thinkingBudget": budget}
    body = {"contents": [{"role": "user", "parts": [{"text": "Sadece Tamam yaz."}]}],
            "generationConfig": config}
    started = perf_counter()
    status = error = None
    usage = {}
    try:
        with client.post(URL, headers=headers, json=body, timeout=120) as response:
            status = response.status_code
            if response.ok:
                usage = response.json().get("usageMetadata") or {}
            else:
                error = "http"
    except requests.Timeout:
        error = "timeout"
    except ValueError:
        error = "invalid_json"
    except requests.RequestException:
        error = "network"
    return {"elapsed_s": perf_counter() - started, "http_status": status, "error": error,
            "tokens": {key: usage.get(key) for key in COUNTERS}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-n", "--repetitions", type=int, default=8)
    parser.add_argument("--output", type=Path, default=Path("latency_probe.json"))
    args = parser.parse_args()
    if args.repetitions < 1:
        parser.error("Tekrar sayısı pozitif olmalı.")
    key = os.getenv("GEMINI_API_KEY")
    if not key:
        parser.error("GEMINI_API_KEY ortam değişkeni tanımlı değil.")
    rows = []
    with ExitStack() as stack:
        clients = {b: stack.enter_context(requests.Session()) for b in (None, 0)}
        for trial in range(1, args.repetitions + 1):
            for reuse, budget in ((False, None), (True, None), (False, 0), (True, 0)):
                client = clients[budget] if reuse else requests
                result = probe(client, {"x-goog-api-key": key}, budget)
                rows.append(dict(trial=trial, reuse_session=reuse, thinking_budget=budget, **result))
                args.output.write_text(json.dumps({"model": MODEL, "attempts": rows}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
