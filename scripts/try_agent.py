"""Interactive multi-turn chat demo for the Week 4 Beldesk agent (tools + sandbox + memory).

Run from the repository root:
    python -m scripts.try_agent
"""
import argparse
import os
from pathlib import Path

from eval.agent_tasks import PacedProvider
from sandbox.fake_api import FakeMunicipalAPI
from src.agent.loop import AgentSession
from src.baseline.providers import make_provider
from src.tools.beldesk import build_registry
from src.tools.lexical_retriever import LexicalRetriever


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=("gemini", "dry", "ollama", "openai_compat"), default="gemini")
    parser.add_argument("--model", default="gemini-3.1-flash-lite")
    parser.add_argument("--lang", choices=("tr", "en"), default="tr")
    parser.add_argument("--db", type=Path, help="Optional SQLite index path (defaults to local BM25 over synthetic corpus)")
    parser.add_argument("--retries", type=int, default=4, help="Automatic retries on transient HTTP 503/429 errors")
    args = parser.parse_args(argv)

    if args.provider == "gemini" and not os.getenv("GEMINI_API_KEY"):
        parser.error("GEMINI_API_KEY is not set in your terminal environment.")

    if args.db:
        from src.rag.store import SqliteRetriever
        retriever = SqliteRetriever(args.db, caller="scripts.try_agent")
    else:
        retriever = LexicalRetriever()

    api = FakeMunicipalAPI()
    provider = PacedProvider(make_provider(args.provider, args.model), interval=0.0, retries=args.retries)
    session = AgentSession(provider, build_registry(api, retriever), language=args.lang)

    print(f"BELDESK WEEK 4 AGENT · {args.model} · multi-turn memory + 5 tools + local sandbox")
    print("Type your message in Turkish or English. Type 'reset' to clear memory, or empty line / Ctrl+C to exit.")

    try:
        while True:
            user = input("\nyou> ").strip()
            if not user:
                break
            if user.lower() == "reset":
                api.reset()
                session = AgentSession(provider, build_registry(api, retriever), language=args.lang)
                print("[session & sandbox reset]")
                continue
            turn = session.run_turn(user)
            last_trace = session.trace()["turns"][-1]
            step_list = last_trace.get("steps", [])
            tools = [s["tool"] for s in step_list if s.get("action") == "tool"]
            if tools:
                print(f"[tools] {' -> '.join(tools)}")
            print(f"\nbeldesk> {turn.get('answer', '')}")
            print(f"[stop={turn.get('stop_reason')} · steps={len(step_list)}]")
    except (EOFError, KeyboardInterrupt):
        print("\nChat stopped.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
