"""Servidor HTTP local para probar descargas sin depender de internet."""

import gzip
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PRODUCT_HTML = b"""<!doctype html><html><head><title>Poleron gris</title>
<script type="application/ld+json">{"@type":"Product","name":"Poleron gris",
"offers":{"@type":"Offer","price":"19990","priceCurrency":"CLP"}}</script>
</head><body><h1>Poleron gris</h1></body></html>"""


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:  # silencio en los tests
        pass

    def _send(self, status: int, body: bytes = b"", headers: dict | None = None) -> None:
        self.send_response(status)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        html = {"Content-Type": "text/html; charset=utf-8"}
        if path.startswith("/ok"):
            self._send(200, PRODUCT_HTML, html)
        elif path == "/gzip":
            self._send(200, gzip.compress(PRODUCT_HTML), {**html, "Content-Encoding": "gzip"})
        elif path == "/redirect":
            self._send(301, headers={"Location": "/ok"})
        elif path == "/404":
            self._send(404, b"no existe", html)
        elif path == "/403":
            self._send(403, b"bloqueado", html)
        elif path == "/500":
            self._send(500, b"error", html)
        elif path == "/slow":
            time.sleep(1.5)
            self._send(200, PRODUCT_HTML, html)
        elif path == "/big":
            self._send(200, b"x" * 200_000, html)
        else:
            self._send(404)


@contextmanager
def serve() -> Iterator[str]:
    """Levanta el servidor en un puerto libre y entrega su URL base."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
