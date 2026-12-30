#!/usr/bin/env python3
"""Run a compiler conformance closure against its node artifact and emit a receipt.

The script takes no path arguments. Every input and the output live under one fixed work
directory, ``work/`` at the repository root (git-ignored), under fixed names:

    work/closure/closure.json   the compiler's ``<out>/conformance/`` directory
                                (``l9.conformance-closure/v1``, l9-semantic-compiler
                                ``birth-closure``), copied or linked to ``work/closure``
    work/product/               the product checkout holding the conformance driver
                                harness (bound per ruling D5; the driver module must match
                                the closure's ``driver_factory.digest``)
    work/receipt.json           written: the ``l9-conformance/conformance-receipt@1`` receipt

A dependency closure (``l9.conformance-closure/v2``, ADR-002) needs only ``work/closure/``:
its subject is the closure's own bound source, no ``work/product/`` is read, and the receipt is
``l9-conformance/conformance-receipt@3``.

Any receipt left from an earlier run is removed first, so a refusal leaves none. The only
option is ``--timeout`` (seconds per case). Other input forms (synthetic IR, a v1 IR with a
suite binding) are the Python API (:class:`l9_conformance.runner.RunRequest`) and
``scripts/rehearse.py``. The installed console entry ``l9-conformance-run`` is the same run
with the current working directory as the work directory (:func:`l9_conformance.runner.main`).

Exit codes: 0 receipt emitted with overall verdict pass; 1 receipt emitted with a
non-pass overall verdict; 2 refused (an input could not be verified; no receipt).
The birth gate is the receipt's ``observation_or_outcome.birth_gate.birth_passable``.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Final

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from l9_conformance.runner import run_closure, run_work_dir, work_dir_parser

WORK_DIR: Final = Path(__file__).resolve().parents[1] / "work"
REPRODUCTION: Final = (
    "python3 scripts/run_conformance.py  # work/closure/closure.json, work/product"
)


def main(argv: list[str] | None = None) -> int:
    args = work_dir_parser(__doc__).parse_args(argv)
    return run_work_dir(
        WORK_DIR, args.timeout, REPRODUCTION, run_closure, case_python=args.case_python
    )


if __name__ == "__main__":
    raise SystemExit(main())
