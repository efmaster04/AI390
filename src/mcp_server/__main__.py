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


class OfflineSqliteRetriever(SqliteRetriever):
    def search(self, query, *, role, k):
        return super().search(query, role=role, k=k, mode="bm25", rerank=False)


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version",
                        version=f"mcp {version('mcp')} (spec {types.LATEST_PROTOCOL_VERSION})")
    parser.add_argument("--db", type=Path)
    parser.add_argument("--audit-log", type=Path)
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
        api = FakeMunicipalAPI(clock=lambda: DEFAULT_TIME + timedelta(seconds=monotonic() - started))
        server = BeldeskServer(api, retriever, audit).server
        async with stdio_server() as streams:
            await server.run(*streams, server.create_initialization_options())
    finally:
        if audit is not None:
            with suppress(OSError):
                audit.close()


if __name__ == "__main__":
    anyio.run(main)
