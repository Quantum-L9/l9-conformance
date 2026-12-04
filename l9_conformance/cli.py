"""Installed entry point ``l9-conformance-run``: run a compiler closure in a work directory.

The work directory is the current working directory. No path is ever taken from argv;
inputs and output live under fixed names inside the work directory:

    closure/closure.json   the compiler's ``<out>/conformance/`` directory
                           (``l9.conformance-closure/v1``, l9-semantic-compiler
                           ``birth-closure``), copied or linked to ``closure``
    product/               the product checkout holding the conformance driver harness
                           (bound per ruling D5)
    receipt.json           written: the ``l9-conformance/conformance-receipt@1`` receipt

Any receipt left from an earlier run is removed first, so a refusal leaves none. The only
option is ``--timeout`` (seconds per case).

Exit codes: 0 receipt emitted with overall verdict pass; 1 receipt emitted with a
non-pass overall verdict; 2 refused (an input could not be verified; no receipt).
The birth gate is the receipt's ``observation_or_outcome.birth_gate.birth_passable``.

``scripts/run_conformance.py`` is the same run with ``<checkout>/work`` as the work
directory.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any, Final

from l9_conformance.runner import ClosureRunRequest, RunnerRefusal, run_closure

CLOSURE_FILE: Final = "closure/closure.json"
PRODUCT_DIR: Final = "product"
RECEIPT_FILE: Final = "receipt.json"
REPRODUCTION: Final = "l9-conformance-run  # in the work dir: closure/closure.json, product"
MAX_TIMEOUT_SECONDS: Final = 86400.0
DEFAULT_TIMEOUT_SECONDS: Final = 120.0


def timeout_seconds(value: str) -> float:
    """argparse type for ``--timeout``: a number in (0, MAX_TIMEOUT_SECONDS]."""
    try:
        seconds = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"{value!r} is not a number") from exc
    if not 0 < seconds <= MAX_TIMEOUT_SECONDS:
        raise argparse.ArgumentTypeError(f"timeout must be in (0, {MAX_TIMEOUT_SECONDS:g}]")
    return seconds


def parser(description: str | None) -> argparse.ArgumentParser:
    out = argparse.ArgumentParser(
        description=description, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    out.add_argument(
        "--timeout", type=timeout_seconds, default=DEFAULT_TIMEOUT_SECONDS, help="seconds per case"
    )
    return out


def run_work_dir(
    work: Path,
    timeout: float,
    reproduction: str,
    run: Callable[[ClosureRunRequest], dict[str, Any]] = run_closure,
) -> int:
    """Run ``<work>/closure/closure.json`` against ``<work>/product``; write the receipt.

    ``run`` is :func:`l9_conformance.runner.run_closure`; a caller passes its own binding
    so the run stays replaceable where it is looked up (``scripts/run_conformance.py``).
    """
    receipt_path = work / RECEIPT_FILE
    receipt_path.unlink(missing_ok=True)
    closure_path = work / CLOSURE_FILE
    if not closure_path.is_file():
        print(f"REFUSED: no closure at {closure_path}", file=sys.stderr)
        return 2
    try:
        receipt = run(
            ClosureRunRequest(
                closure_path=closure_path,
                product_root=work / PRODUCT_DIR,
                timeout_seconds=timeout,
                reproduction=reproduction,
            )
        )
    except RunnerRefusal as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    receipt_path.write_text(json.dumps(receipt, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    outcome = receipt["observation_or_outcome"]
    verdict = outcome["overall_verdict"]
    print(
        f"{receipt['receipt_identity']} overall_verdict={verdict} grade={receipt['evidence_grade']}"
        f" birth_passable={outcome['birth_gate']['birth_passable']}"
    )
    return 0 if verdict == "pass" else 1


def main(argv: list[str] | None = None) -> int:
    args = parser(__doc__).parse_args(argv)
    return run_work_dir(Path.cwd(), args.timeout, REPRODUCTION)


if __name__ == "__main__":
    raise SystemExit(main())
