"""Run the Beldesk server over standard input and output."""

import argparse
import sys
from datetime import timedelta
from time import monotonic
from contextlib import suppress
from importlib.metadata import version
from pathlib import Path

import anyio
from mcp import stdio_server, types

from sandbox.fake_api import DEFAULT_TIME, FakeMunicipalAPI
from src.mcp_server import BeldeskServer
from src.rag.store import SqliteRetriever
from src.tools.lexical_retriever import LexicalRetriever


# Each stdio session is a new process; the lockout must not reset with it.
LOCK_DB = Path(__file__).resolve().parents[2] / "sandbox" / ".state" / "verification.sqlite"


class OfflineSqliteRetriever(SqliteRetriever):
    def search(self, query, *, role, k):
        return super().search(query, role=role, k=k, mode="bm25", rerank=False)


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version",
                        version=f"mcp {version('mcp')} (spec {types.LATEST_PROTOCOL_VERSION})")
    parser.add_argument("--db", type=Path)
    parser.add_argument("--audit-log", type=Path)
    parser.add_argument("--lock-db", type=Path, default=LOCK_DB,
                        help="File that keeps failed ticket checks across MCP sessions.")
    args = parser.parse_args()
    if args.db and not args.db.is_file():
        parser.error("--db must name an existing retrieval index")
    retriever = OfflineSqliteRetriever(args.db, log=False) if args.db else LexicalRetriever()
    audit = None
    if args.audit_log:
        try:
            audit = args.audit_log.open("a", encoding="utf-8")
        except OSError:
            print("Beldesk audit log could not be opened.", file=sys.stderr)
    try:
        # Seed data is dated around DEFAULT_TIME; the clock advances from there so drafts really expire.
        started = monotonic()
        args.lock_db.parent.mkdir(parents=True, exist_ok=True)
        api = FakeMunicipalAPI(clock=lambda: DEFAULT_TIME + timedelta(seconds=monotonic() - started),
                               lock_db_path=args.lock_db)
        server = BeldeskServer(api, retriever, audit).server
        async with stdio_server() as streams:
            await server.run(*streams, server.create_initialization_options())
    finally:
        if audit is not None:
            with suppress(OSError):
                audit.close()


if __name__ == "__main__":
    anyio.run(main)
