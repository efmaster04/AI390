# Week 6 sandbox reset

The sandbox is `sandbox/fake_api.py`: an in-process SQLite stand-in for the municipal API. It holds departments, neighborhoods, collection schedule, facilities, fees, tickets, ticket updates, ticket drafts and the audit log, loaded from `data/structured/schema.sql` and `data/structured/seed_sandbox.sql`.

`FakeMunicipalAPI.reset()` drops every table, recreates the schema and reloads the seed, so writes (drafts, confirmed tickets, audit rows) and the ID counters go back to their initial state.

Five failed last-four checks lock that ticket across sessions sharing the database for 15 minutes, in addition to the three-attempt session limit. A successful check before lockout clears the count, and reset clears the entire `verification_attempts` table, which the proof exercises with a failed lookup.

Proof command:

    python -m sandbox.reset_check [--json-out FILE]

It hashes all tables, writes through the public API (one confirmed draft, one pending draft), resets, and hashes again. The output is one JSON object: `seed_hash`, `after_write_hash`, `after_reset_hash`, `tables` (row count per table), `first_ticket_id`, `ticket_id_after_reset` and `reset_ok`. `reset_ok` is true when the seed and post-reset hashes match, the post-write hash differs, and a fresh write after reset produces the same ticket ID as the first one. Exit code is 1 when it is false.

The task runner calls `api.reset()` before every task in `eval/agent_tasks.py` (inside the loop over tasks), so no task sees state left by another.
