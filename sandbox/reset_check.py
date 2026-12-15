"""Prove that FakeMunicipalAPI.reset() restores the seed state.

Run with ``python -m sandbox.reset_check [--json-out FILE]``.
"""

import argparse
import hashlib
import json
import sys

from sandbox.fake_api import ApiError, FakeMunicipalAPI

DRAFT = {
    "category": "roads_sidewalks",
    "urgency": "P2",
    "urgency_reason": "The pothole has already caused a near miss.",
    "neighborhood": "çınarlık",
    "street": None,
    "description": "A deep pothole on the main road is narrowing the lane.",
    "contact_last4": "0381",
    "language": "en",
}


def state_hash(api):
    state = api.snapshot(all_tables=True)
    text = json.dumps(state, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest(), state


def write_ticket(api):
    draft = api.create_draft(dict(DRAFT))
    return api.confirm_draft(draft["draft_id"], True)["ticket_id"]


def run_check():
    api = FakeMunicipalAPI()
    h1, seed_state = state_hash(api)
    first_ticket = write_ticket(api)
    api.create_draft(dict(DRAFT))  # left pending on purpose
    try:
        api.get_ticket(first_ticket, "0000")
    except ApiError as exc:
        if exc.code != "ticket_not_found_or_not_authorized":
            raise
    h2, written = state_hash(api)
    api.reset()
    h3, _ = state_hash(api)
    ticket_after = write_ticket(api)
    return {
        "seed_hash": h1,
        "after_write_hash": h2,
        "after_reset_hash": h3,
        "tables": {name: len(rows) for name, rows in seed_state.items()},
        "first_ticket_id": first_ticket,
        "ticket_id_after_reset": ticket_after,
        "reset_ok": (h1 == h3 and h1 != h2 and first_ticket == ticket_after
                     and not seed_state["verification_attempts"]
                     and len(written["verification_attempts"]) == 1),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json-out", help="also write the result object to this file")
    args = parser.parse_args(argv)
    result = run_check()
    text = json.dumps(result, ensure_ascii=False)
    print(text)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as handle:
            handle.write(text + "\n")
    return 0 if result["reset_ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
