"""CONF-G5-DRYRUN: produce a PLACEHOLDER runtime-evidence@1 document with State's #35 witness.

PLACEHOLDER. NOT QUALIFICATION EVIDENCE. This is a local dry run that proves the G5 binding path accepts
the witness's document shape. It is never bound as evidence for STATE-BUDGET-002. Only a deployed
l9-state, through l9-state ``tests/test_state_budget_witness.py::test_deployed_state_budget_witness``
with the l9-deploy receipt bindings, produces qualification evidence.

What this driver does:

* It imports State's merged #35 witness module (l9-state ``06724437``,
  ``tests/test_state_budget_witness.py``) and its measurement code (``tests/test_mongodb_failover_load.py``)
  unchanged. It reuses the witness's own ``subject``, ``evidence_document``, ``BudgetMeter``, ``Worker``,
  listener and store instrumentation, with no fault injection.
* It runs against a LOCAL single-node replica set (``mongo:7.0 --replSet``). That is not a deployment, so
  the witness's deploy bindings are skipped: the l9-deploy receipt, the running image, and the installed
  bytes against the manifest. That is the reason the output is a placeholder.
* The subject is the last qualified State run's subject (B7 Run A: l9-state ``af7e1bd``, node artifact
  manifest ``sha256:29db3203...e2ea``). The ``src/l9_state`` bytes measured are that revision's (no diff to
  ``06724437``). ``producer.id`` labels the document PLACEHOLDER.

Usage (State's runtime dependencies and pytest installed; ``--state-tests`` is the witness commit's
``tests`` directory and ``--state-src`` a ``src`` directory holding ``l9_state``):

    python produce_placeholder_evidence.py --state-src <dir> --state-tests <dir> \
        --mongo-uri mongodb://127.0.0.1:27017/?replicaSet=rs0 --budget-ms 5000 --out <file>
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

SUBJECT_REVISION = "af7e1bd948aa12c048d16eb8f9e291a611c61dd3"
SUBJECT_MANIFEST = "sha256:29db32034deaa2a222c2e39dac25cf326b3c585e40f21a01eb81e9011ff3e2ea"
PLACEHOLDER_PRODUCER = (
    "PLACEHOLDER G5-DRYRUN NOT-QUALIFICATION-EVIDENCE: l9-conformance CONF-G5-DRYRUN local dry run, "
    "Quantum-L9/l9-state 06724437 tests/test_state_budget_witness.py on a local single-node replica "
    "set; no deployment, no l9-deploy receipt"
)
DATABASE = "l9_state_g5_dryrun"


async def run(args: argparse.Namespace) -> dict[str, object]:
    import test_state_budget_witness as witness
    from l9_state.adapters.mongodb import MongoStateStore
    from l9_state.adapters.mongodb_contract import COLLECTIONS
    from l9_state.cursor import CursorCodec
    from l9_state.service import StateService

    subject = witness.subject(SUBJECT_REVISION, SUBJECT_MANIFEST)
    witness._register_listener()
    store = MongoStateStore.from_uri(args.mongo_uri, DATABASE)
    witness._instrument_store(store)
    meter = witness.BudgetMeter()
    try:
        for name in COLLECTIONS.values():
            await store._db[name].drop()
        await store.ensure_indexes()
        service = StateService(store, witness._catalog(), cursor_codec=CursorCodec(b"x" * 32))
        log: list[object] = []
        stop = asyncio.Event()
        workers = [
            witness.Worker(i, service, log, args.budget_ms, meter) for i in range(witness.WORKERS)
        ]
        collected_from = datetime.now(UTC)
        tasks = [asyncio.create_task(w.run(stop)) for w in workers]
        deadline = time.monotonic() + witness.CASE_DEADLINE_S
        while sum(w.committed for w in workers) < witness.COMMITS_PER_CASE:
            if time.monotonic() > deadline:
                raise SystemExit("the dry run did not reach the witness's commit count")
            failed = [t.exception() for t in tasks if t.done() and t.exception()]
            if failed:
                raise SystemExit(f"a worker failed: {failed}")
            await asyncio.sleep(0.2)
        stop.set()
        await asyncio.gather(*tasks)
        collected_to = datetime.now(UTC)
    finally:
        await store.close()
    print(f"attempt kinds observed: {meter.counts()}", file=sys.stderr)
    print(f"overruns: {len(meter.overruns())}", file=sys.stderr)
    return witness.evidence_document(
        subject_=subject,
        producer=PLACEHOLDER_PRODUCER,
        meter=meter,
        collected_from=collected_from,
        collected_to=collected_to,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--state-src", type=Path, required=True)
    parser.add_argument("--state-tests", type=Path, required=True)
    parser.add_argument("--mongo-uri", required=True)
    parser.add_argument("--budget-ms", type=int, default=5000)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    sys.path[:0] = [str(args.state_src), str(args.state_tests)]
    document = asyncio.run(run(args))
    args.out.write_text(json.dumps(document, sort_keys=True, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
