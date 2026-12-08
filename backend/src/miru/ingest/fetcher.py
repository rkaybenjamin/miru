"""Descarga de páginas.

Usa solo la librería estándar (urllib): una descarga a la vez por hilo, con
timeout, límite de tamaño y descompresión gzip/deflate. Nunca lanza
excepciones: todo resultado, incluso un error de red, se devuelve como
FetchResult para que quede registrado en la capa raw.
"""

import gzip
import ssl
import threading
import time
import zlib
from dataclasses import dataclass
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, Request, build_opener

DEFAULT_HEADERS = {
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "es-CL,es;q=0.9,en;q=0.7",
    "Accept-Encoding": "gzip, deflate",
    "Cache-Control": "no-cache",
}


@dataclass(frozen=True)
class FetchResult:
    requested_url: str
    final_url: str | None
    http_status: int | None
    elapsed_ms: int
    content_type: str | None
    body: bytes | None          # descomprimido
    error: str | None           # error de red / timeout / tamaño

    @property
    def ok(self) -> bool:
        return self.error is None and self.http_status is not None and 200 <= self.http_status < 300


class _LimitedRedirects(HTTPRedirectHandler):
    max_redirections = 5


class Fetcher:
    def __init__(
        self,
        *,
        user_agent: str,
        timeout_seconds: float = 20.0,
        max_bytes: int = 5_000_000,
        per_domain_delay_seconds: float = 2.0,
    ) -> None:
        self.user_agent = user_agent
        self.timeout = timeout_seconds
        self.max_bytes = max_bytes
        self.delay = per_domain_delay_seconds
        self._opener = build_opener(_LimitedRedirects())
        self._last_hit: dict[str, float] = {}
        self._lock = threading.Lock()

    # ── Pausa entre solicitudes al mismo dominio ──────────────────────
    def _wait_turn(self, domain: str) -> None:
        if self.delay <= 0:
            return
        with self._lock:
            now = time.monotonic()
            ready_at = self._last_hit.get(domain, 0.0) + self.delay
            wait = max(0.0, ready_at - now)
            self._last_hit[domain] = now + wait
        if wait:
            time.sleep(wait)

    # ── Descarga ──────────────────────────────────────────────────────
    def fetch(self, url: str, domain: str) -> FetchResult:
        self._wait_turn(domain)
        start = time.monotonic()
        request = Request(url, headers={**DEFAULT_HEADERS, "User-Agent": self.user_agent})

        def done(**kw) -> FetchResult:
            return FetchResult(requested_url=url, elapsed_ms=int((time.monotonic() - start) * 1000), **kw)

        try:
            with self._opener.open(request, timeout=self.timeout) as resp:
                raw = resp.read(self.max_bytes + 1)
                status, final_url = resp.status, resp.geturl()
                ctype, encoding = resp.headers.get("Content-Type"), resp.headers.get("Content-Encoding")
        except HTTPError as exc:
            # 4xx / 5xx: hay respuesta HTTP, no es error de red
            return done(final_url=exc.geturl(), http_status=exc.code,
                        content_type=exc.headers.get("Content-Type") if exc.headers else None,
                        body=None, error=None)
        except TimeoutError:
            return done(final_url=None, http_status=None, content_type=None, body=None,
                        error=f"Timeout después de {self.timeout:g} s")
        except URLError as exc:
            reason = exc.reason
            if isinstance(reason, TimeoutError):
                msg = f"Timeout después de {self.timeout:g} s"
            elif isinstance(reason, ssl.SSLError):
                msg = f"Error SSL: {reason}"
            else:
                msg = f"Error de conexión: {reason}"
            return done(final_url=None, http_status=None, content_type=None, body=None, error=msg)
        except Exception as exc:  # noqa: BLE001 — cualquier otra cosa queda registrada, no rompe la corrida
            return done(final_url=None, http_status=None, content_type=None, body=None,
                        error=f"{type(exc).__name__}: {exc}")

        if len(raw) > self.max_bytes:
            return done(final_url=final_url, http_status=status, content_type=ctype, body=None,
                        error=f"La página supera el límite de {self.max_bytes:,} bytes")
        try:
            body = _decompress(raw, encoding)
        except (OSError, zlib.error) as exc:
            return done(final_url=final_url, http_status=status, content_type=ctype, body=None,
                        error=f"No se pudo descomprimir ({encoding}): {exc}")
        if len(body) > self.max_bytes * 4:
            return done(final_url=final_url, http_status=status, content_type=ctype, body=None,
                        error="La página descomprimida es demasiado grande")

        return done(final_url=final_url, http_status=status, content_type=ctype, body=body, error=None)


def _decompress(data: bytes, encoding: str | None) -> bytes:
    enc = (encoding or "").lower().strip()
    if enc in ("", "identity"):
        return data
    if enc in ("gzip", "x-gzip"):
        return gzip.decompress(data)
    if enc == "deflate":
        try:
            return zlib.decompress(data)
        except zlib.error:
            return zlib.decompress(data, -zlib.MAX_WBITS)  # deflate "crudo"
    raise OSError(f"codificación no soportada: {enc}")
