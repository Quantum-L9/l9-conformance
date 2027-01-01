"""The issuer the probe starts: an https server on this machine. Needs the extra ``sign-in``.

It serves its metadata and its keys, and counts what it answered. Its certificate is its own and
made for the run; the service is given it as the one it trusts.
"""

from __future__ import annotations

import datetime
import http.server
import ipaddress
import json
import ssl
import threading
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from types import TracebackType
from typing import Any, Final

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from l9_conformance.sign_in.forge import STRANGER_PATH, Forge

METADATA_PATH: Final = ".well-known/openid-configuration"
KEYS_PATH: Final = "keys"
HOST: Final = "localhost"
_POLL_SECONDS: Final = 0.02  # how soon a stop is noticed
_DAY: Final = datetime.timedelta(days=1)


def _certificate(directory: Path) -> tuple[Path, Path]:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "l9-conformance sign-in probe")])
    now = datetime.datetime.now(datetime.UTC)
    places = [x509.DNSName(HOST), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - _DAY)
        .not_valid_after(now + _DAY)
        .add_extension(x509.SubjectAlternativeName(places), critical=False)
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    public, private = directory / "issuer.pem", directory / "issuer.key"
    public.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    private.touch(mode=0o600)
    private.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return public, private


class _Server(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request: Any, client_address: Any) -> None:
        """Nothing: a caller that does not trust the certificate is no error of the probe."""


class Issuer:
    """Runs from entry to exit, or to :meth:`stop`. ``address`` is its issuer identifier."""

    def __init__(self, directory: Path) -> None:
        self.trusted, private = _certificate(directory)
        self.answered: Counter[str] = Counter()  # metadata, keys, stranger, other
        self._documents: dict[str, tuple[str, Mapping[str, Any]]] = {}
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                what, document = outer._documents.get(self.path, ("other", None))
                outer.answered[what] += 1
                body = json.dumps(document).encode()
                self.send_response(404 if document is None else 200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:
                """Nothing: a request line can hold an address."""

        self._server = _Server(("127.0.0.1", 0), Handler)
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.load_cert_chain(self.trusted, private)
        # The handshake waits for the handler's thread, so one that hangs holds up no other.
        self._server.socket = context.wrap_socket(
            self._server.socket, server_side=True, do_handshake_on_connect=False
        )
        self.port = int(self._server.server_address[1])
        self.address = f"https://{HOST}:{self.port}/"
        self._thread = threading.Thread(
            target=self._server.serve_forever, args=(_POLL_SECONDS,), daemon=True
        )
        self._running = False

    def publish(self, forge: Forge, *, names_another: bool = False) -> None:
        """Serve the forge's keys. ``names_another``: the metadata states another issuer."""
        stated = "https://another.invalid/" if names_another else self.address
        metadata = {"issuer": stated, "jwks_uri": f"{self.address}{KEYS_PATH}"}
        self._documents = {
            f"/{METADATA_PATH}": ("metadata", metadata),
            f"/{KEYS_PATH}": ("keys", forge.published()),
            f"/{STRANGER_PATH}": ("stranger", {"keys": [forge.stranger().jwk()]}),
        }

    def __enter__(self) -> Issuer:
        self._thread.start()
        self._running = True
        return self

    def stop(self) -> None:
        """Nobody answers at the address any more."""
        if self._running:
            self._server.shutdown()
            self._running = False
        self._server.server_close()

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        self.stop()
