"""Asks the operation of a sign-in port inside the composed service. Standard library only.

    python -I -S -B launcher.py script <record> <module:factory> asker.py [<further port> ...]

The sign-in probe copies it beside ``questions.json``, and the launcher of the service run executes
it in the environment of the service, after its guard. It builds the application with the generated
factory, starts it as a server would, calls the operation of the port the composition holds, and
writes ``answers.json``: one of three words for every question, and no text of the service.
"""

from __future__ import annotations

import asyncio
import importlib
import inspect
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any, cast

QUESTIONS = "questions.json"
ANSWERS = "answers.json"
ANSWER_SECONDS = 30.0


async def answer(operation: Any, arguments: Mapping[str, Any], asked: Mapping[str, Any]) -> str:
    """As the generated behavior reads it: a pair of a declared outcome and its fields."""
    try:
        async with asyncio.timeout(ANSWER_SECONDS):
            found = operation(**arguments)
            if inspect.isawaitable(found):
                found = await found
    except Exception:
        return "no_answer"
    if not isinstance(found, tuple) or len(found) != 2:  # pyright: ignore[reportUnknownArgumentType]
        return "no_answer"
    outcome: Any = found[0]  # pyright: ignore[reportUnknownVariableType]
    fields: Any = found[1]  # pyright: ignore[reportUnknownVariableType]
    if outcome not in asked["returned"] or not isinstance(fields, Mapping):
        return "no_answer"
    verdict = cast(Mapping[str, Any], fields).get(asked["field"])
    return "true" if outcome == asked["outcome"] and verdict is True else "not_true"


async def started(app: Any, asked: Mapping[str, Any]) -> dict[str, Any]:
    incoming: asyncio.Queue[Any] = asyncio.Queue()
    said: asyncio.Queue[Any] = asyncio.Queue()
    life = asyncio.ensure_future(app({"type": "lifespan"}, incoming.get, said.put))
    first = asyncio.ensure_future(said.get())
    await incoming.put({"type": "lifespan.startup"})
    await asyncio.wait({life, first}, return_when=asyncio.FIRST_COMPLETED)
    if not first.done() or first.result()["type"] != "lifespan.startup.complete":
        return {"outcome": "not_started", "answers": None}
    ports = getattr(app, "_ports", None)
    port = ports.get(asked["port_ref"]) if isinstance(ports, Mapping) else None  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    operation = getattr(port, asked["operation"], None)  # pyright: ignore[reportUnknownArgumentType]
    if not callable(operation):
        return {"outcome": "no_port", "answers": None}
    answers = {
        name: await answer(operation, {**asked["arguments"], asked["parameter"]: credential}, asked)
        for name, credential in asked["credentials"].items()
    }
    await incoming.put({"type": "lifespan.shutdown"})
    await asyncio.wait({life}, timeout=ANSWER_SECONDS)
    return {"outcome": "answered", "answers": answers}


def main(argv: list[str]) -> None:
    place, target = Path(argv[0]).parent, argv[1]
    asked = json.loads((place / QUESTIONS).read_text("utf-8"))
    module, _, factory = target.partition(":")
    app = getattr(importlib.import_module(module), factory)()
    found = asyncio.run(started(app, asked))
    (place / ANSWERS).write_text(json.dumps(found), "utf-8")


if __name__ == "__main__":
    main(sys.argv)
