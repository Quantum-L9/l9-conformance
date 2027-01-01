"""The first code of a process the service run starts. Standard library only.

    python -I -B launcher.py serve  <record> <module:factory> <port>
    python -I -B launcher.py routes <record> <module:factory> <output>

It is copied into the run's own directory and executed in the environment of the service.
Before any code of the service runs it installs an audit hook. It refuses and counts every
connection, name lookup or child process but a connection to the service's own port. So the
service reaches itself and nothing else. An audit hook cannot be removed, and it does not see what
native code does by itself; the probe records whether native code is installed.

The record holds one word per line and no address, name or value. Nothing is printed.
"""

from __future__ import annotations

import importlib
import json
import os
import runpy
import sys
from typing import Any

LOOPBACK = ("127.0.0.1", "::1", "localhost")
# An empty host is the wildcard a server binds to.
OWN_NAMES = (*LOOPBACK, "0.0.0.0", "::", "", None)
CHILDREN = ("subprocess.Popen", "os.posix_spawn", "os.fork", "os.forkpty", "os.system", "os.exec")


def guard(record: int, port: int) -> None:
    def refuse(what: str) -> None:
        os.write(record, f"{what}\n".encode())
        raise ConnectionRefusedError("the service run reaches only the service itself")

    def own(address: Any) -> bool:
        return isinstance(address, tuple) and address[:2] in [(host, port) for host in LOOPBACK]

    def hook(event: str, args: tuple[Any, ...]) -> None:
        if event in ("socket.connect", "socket.sendto", "socket.sendmsg"):
            if args[1] is not None and not own(args[1]):
                refuse("connection")
        elif event in ("socket.getaddrinfo", "socket.gethostbyname"):
            host = args[0].decode("latin-1") if isinstance(args[0], bytes) else args[0]
            if host not in OWN_NAMES:
                refuse("name_lookup")
        elif event in CHILDREN:
            refuse("child_process")

    sys.addaudithook(hook)


def routes(target: str) -> Any:
    """The table of an application the target binding generates, or None for any other object."""
    module, _, factory = target.partition(":")
    app = getattr(importlib.import_module(module), factory)()
    runtime = sys.modules.get(type(app).__module__)
    surfaces = getattr(app, "_surfaces", None)
    paths = [getattr(runtime, name, None) for name in ("HEALTH_PATH", "READY_PATH")]
    if not isinstance(surfaces, dict) or not all(isinstance(p, str) for p in paths):
        return None
    return [
        *({"method": "POST", "path": f"/{surface}"} for surface in surfaces),  # pyright: ignore[reportUnknownVariableType]
        *({"method": "GET", "path": path} for path in paths),
    ]


def main(argv: list[str]) -> None:
    mode, record_path, target, last = argv
    record = os.open(record_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    guard(record, int(last) if mode == "serve" else 0)
    try:
        if mode == "routes":
            found = routes(target)
            with open(last, "w", encoding="utf-8") as out:
                json.dump(found, out)
            return
        sys.argv = [
            *("uvicorn", "--factory", "--host", "127.0.0.1", "--port", last),
            *("--log-level", "critical", "--no-access-log", target),
        ]
        runpy.run_module("uvicorn", run_name="__main__", alter_sys=True)
    except Exception as exc:
        # The type alone: a message can hold an address or a value of the environment.
        os.write(record, f"exception {type(exc).__name__}\n".encode())
        raise SystemExit(70) from None


if __name__ == "__main__":
    main(sys.argv[1:])
