"""The first code of a process the service run starts. Standard library only.

    python -I -S -B launcher.py serve  <record> <module:factory> <port>
    python -I -S -B launcher.py routes <record> <module:factory> <output>
    python -I -S -B launcher.py script <record> <module:factory> <script> [<further port> ...]

It is copied into the run's own directory and executed in the environment of the service.
Before any code of the service runs it installs an audit hook, and only then adds the installed
packages, whose ``.pth`` files can hold code. It refuses and counts every connection, name lookup,
child process or further interpreter but a connection to the service's own port. So the
service reaches itself and nothing else. A run that started a server of its own for the service
names its port as a further one. An audit hook cannot be removed. It does not see what native code
does by itself, be it an installed module or a C library called through ctypes. The probe records
whether native code is installed, and not whether ctypes is used.

It also notes when the port of the service was held by somebody at the moment the service asked
for it, because it can be free again when the run looks.

The record holds one word per line and no address, name or value of the service. An exception is
named by the nearest built-in type, because a type of the service's own can carry any text.
Nothing is printed.
"""

from __future__ import annotations

import _posixsubprocess
import _socket
import builtins
import contextlib
import errno
import importlib
import json
import os
import runpy
import site
import sys
from typing import Any, NoReturn

LOOPBACK = ("127.0.0.1", "::1", "localhost")
# An empty host is the wildcard a server binds to.
OWN_NAMES = (*LOOPBACK, "0.0.0.0", "::", "", None)
# A family each: os.fork and os.forkpty, for example.
CHILDREN = ("subprocess.", "os.fork", "os.exec", "os.spawn", "os.posix_spawn", "os.system")
# An audit hook belongs to one interpreter. Another one of this process would have none.
INTERPRETER = "cpython.PyInterpreterState_New"
SENDING = ("socket.connect", "socket.sendto", "socket.sendmsg")
# They send nothing. Every other event of a socket is taken for a lookup, a new one as well.
LOCAL = (
    *("socket.__new__", "socket.bind", "socket.gethostname"),
    *("socket.getservbyname", "socket.getservbyport"),
)


def guard(record: int, port: int, further: tuple[int, ...] = ()) -> None:
    reached = tuple((host, p) for host in LOOPBACK for p in (port, *further))

    def refuse(what: str) -> NoReturn:
        os.write(record, f"{what}\n".encode())
        raise ConnectionRefusedError("the service run reaches only the service itself")

    def own(address: Any) -> bool:
        return isinstance(address, tuple) and address[:2] in reached

    def hook(event: str, args: tuple[Any, ...]) -> None:
        if event in SENDING:
            if args[1] is not None and not own(args[1]):
                refuse("connection")
        elif event.startswith("socket.") and event not in LOCAL:
            # a host, or for getnameinfo an address that begins with one
            host: Any = args[0]
            if isinstance(host, tuple):
                host = host[0]  # pyright: ignore[reportUnknownVariableType]
            if (host.decode("latin-1") if isinstance(host, bytes) else host) not in OWN_NAMES:
                refuse("name_lookup")
        elif event.startswith(CHILDREN) or event == INTERPRETER:
            refuse("child_process")

    def addressed(address: Any) -> None:
        """Python looks the host of an address up before it raises the audit event of the call."""
        host: Any = None
        if isinstance(address, tuple) and address:
            host = address[0]  # pyright: ignore[reportUnknownVariableType]
        if isinstance(host, (bytes, bytearray)):
            host = host.decode("latin-1")
        if isinstance(host, str) and host not in OWN_NAMES and not numeric(host):
            refuse("name_lookup")

    def asked_for(address: Any, exc: OSError) -> None:
        if exc.errno == errno.EADDRINUSE and isinstance(address, tuple) and port in address[1:2]:
            os.write(record, b"port_taken\n")

    class Socket(_socket.socket):
        """What ``socket.socket`` and every socket of the standard library is made of."""

        __slots__ = ()  # socket.socket adds __weakref__

        def bind(self, address: Any, /) -> None:
            addressed(address)
            try:
                super().bind(address)
            except OSError as exc:
                asked_for(address, exc)
                raise

        def listen(self, *backlog: Any) -> None:
            try:
                super().listen(*backlog)
            except OSError as exc:
                asked_for(super().getsockname(), exc)
                raise

        def connect(self, address: Any, /) -> None:
            addressed(address)
            super().connect(address)

        def connect_ex(self, address: Any, /) -> int:
            addressed(address)
            return super().connect_ex(address)

        def sendto(self, data: Any, *rest: Any) -> int:
            addressed(rest[-1] if rest else None)
            return super().sendto(data, *rest)

        def sendmsg(self, buffers: Any, *rest: Any) -> int:
            addressed(rest[2] if len(rest) > 2 else None)
            return super().sendmsg(buffers, *rest)

    look_up = _socket.gethostbyaddr

    def gethostbyaddr(host: Any, /) -> Any:
        """The machine's own name is answered as its hosts file would: ``getfqdn`` asks nobody."""
        own_name = _socket.gethostname()
        return (own_name, [], ["127.0.0.1"]) if host == own_name else look_up(host)

    def no_process(*_: Any, **__: Any) -> NoReturn:
        refuse("child_process")

    sys.addaudithook(hook)
    # multiprocessing starts its processes here, and Python raises no audit event for it.
    _posixsubprocess.fork_exec = no_process
    # Here it does raise one, but Python 3.12 crashes when a hook refuses it.
    for name in ("_interpreters", "_xxsubinterpreters"):
        with contextlib.suppress(ImportError):
            setattr(importlib.import_module(name), "create", no_process)  # noqa: B010
    # The module socket is not imported yet. It builds on these.
    _socket.socket = _socket.SocketType = Socket
    _socket.gethostbyaddr = gethostbyaddr


def numeric(host: str) -> bool:
    for family in (_socket.AF_INET, _socket.AF_INET6):
        try:
            _socket.inet_pton(family, host)
            return True
        except (OSError, ValueError):
            continue
    return False


def built_in(exc: BaseException) -> str:
    return next(c.__name__ for c in type(exc).__mro__ if getattr(builtins, c.__name__, None) is c)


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
    mode, record_path, target, last, *further = argv
    record = os.open(record_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    guard(record, int(last) if mode == "serve" else 0, tuple(int(p) for p in further))
    try:
        site.main()
        if mode == "routes":
            found = routes(target)
            with open(last, "w", encoding="utf-8") as out:
                json.dump(found, out)
            return
        if mode == "script":  # the run's own, in the environment of the service
            sys.argv = [last, target]
            runpy.run_path(last, run_name="__main__")
            return
        sys.argv = [
            *("uvicorn", "--factory", "--host", "127.0.0.1", "--port", last),
            *("--log-level", "critical", "--no-access-log", target),
        ]
        runpy.run_module("uvicorn", run_name="__main__", alter_sys=True)
    except Exception as exc:
        # The type alone: a message can hold an address or a value of the environment.
        os.write(record, f"exception {built_in(exc)}\n".encode())
        raise SystemExit(70) from None


if __name__ == "__main__":
    main(sys.argv[1:])
