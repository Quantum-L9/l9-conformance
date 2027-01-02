"""A small ASGI server for the synthetic service, packed into a wheel named ``uvicorn``.

It is not uvicorn and no test is about it. The service run starts the server the service locks; a
test cannot fetch the real one, so this one takes the same command line. Standard library only.
"""

from __future__ import annotations

import asyncio
import importlib
import signal
import sys
from typing import Any


async def _serve(app: Any, port: int) -> int:
    told = asyncio.Event()
    asyncio.get_running_loop().add_signal_handler(signal.SIGTERM, told.set)
    incoming: asyncio.Queue[Any] = asyncio.Queue()
    answers: asyncio.Queue[Any] = asyncio.Queue()
    life = asyncio.create_task(app({"type": "lifespan"}, incoming.get, answers.put))

    async def client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        head = (await reader.readuntil(b"\r\n\r\n")).decode("latin-1").split("\r\n")
        method, path, _ = head[0].split(" ")
        pairs = [line.split(": ", 1) for line in head[1:] if line]
        size = int({n.lower(): v for n, v in pairs}.get("content-length", "0"))
        body = await reader.readexactly(size)
        sent: list[Any] = []

        async def receive() -> Any:
            return {"type": "http.request", "body": body}

        async def send(message: Any) -> None:
            sent.append(message)

        await app({"type": "http", "method": method, "path": path}, receive, send)
        start = f"HTTP/1.1 {sent[0]['status']} x\r\nconnection: close\r\n\r\n"
        writer.write(start.encode() + sent[1]["body"])
        await writer.drain()
        writer.close()

    await incoming.put({"type": "lifespan.startup"})
    if (await answers.get())["type"] != "lifespan.startup.complete":
        return 3
    async with await asyncio.start_server(client, "127.0.0.1", port):
        await told.wait()
    await incoming.put({"type": "lifespan.shutdown"})
    await answers.get()
    await life
    return 0


def main() -> None:
    target, port = sys.argv[-1], int(sys.argv[sys.argv.index("--port") + 1])
    module, _, factory = target.partition(":")
    app = getattr(importlib.import_module(module), factory)()
    sys.exit(asyncio.run(_serve(app, port)))


if __name__ == "__main__":
    main()
