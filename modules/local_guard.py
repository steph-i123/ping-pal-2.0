"""
Local-server hardening for Pingpal.

Pingpal runs a web server on the user's own computer and can change that
computer (with approval). That makes the local server an attractive target for
*other websites open in the same browser*: a malicious page can try to send
requests to http://localhost:5000 (CSRF) or trick the browser into resolving
its own domain to 127.0.0.1 (DNS rebinding).

Defences here:
  1. Host check      - only localhost names are accepted (defeats DNS rebinding).
  2. Origin check    - state-changing requests and socket connections must come
                       from Pingpal's own origin (defeats cross-site requests).
  3. Fetch-metadata  - browsers that say "Sec-Fetch-Site: cross-site" are refused.
  4. Security headers (CSP, no framing, no sniffing, no referrer).
  5. Secret key      - a default/placeholder key is replaced by a random
                       per-launch key instead of being used.

Nothing here is a substitute for the approval tiers in the tool registry; it
stops outsiders from reaching them.
"""
from __future__ import annotations

import logging
import secrets
from typing import Iterable, List, Optional
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

LOCAL_HOSTNAMES = ("127.0.0.1", "localhost", "[::1]")
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
INSECURE_SECRET_KEYS = {
    "",
    "your-secret-key-change-this-in-production",
    "change-me",
    "changeme",
    "secret",
    "dev",
}


def allowed_hosts(port: int, extra: Iterable[str] = ()) -> List[str]:
    hosts = [f"{h}:{port}" for h in LOCAL_HOSTNAMES]
    hosts += [h for h in LOCAL_HOSTNAMES]  # in case a proxy strips the port
    hosts += [e.strip().lower() for e in extra if e and e.strip()]
    return hosts


def allowed_origins(port: int, extra: Iterable[str] = ()) -> List[str]:
    origins = [f"http://{h}:{port}" for h in LOCAL_HOSTNAMES]
    origins += [e.strip().lower().rstrip("/") for e in extra if e and e.strip()]
    return origins


def host_is_allowed(host_header: Optional[str], port: int, extra: Iterable[str] = ()) -> bool:
    if not host_header:
        return False
    return host_header.strip().lower() in allowed_hosts(port, extra)


def origin_is_allowed(origin: Optional[str], port: int, extra: Iterable[str] = ()) -> bool:
    if not origin:
        return False
    return origin.strip().lower().rstrip("/") in allowed_origins(port, extra)


def referer_origin(referer: Optional[str]) -> Optional[str]:
    if not referer:
        return None
    parsed = urlparse(referer)
    if not parsed.scheme or not parsed.netloc:
        return None
    return f"{parsed.scheme}://{parsed.netloc}".lower()


def resolve_secret_key(configured: Optional[str]) -> str:
    """Never run with a well-known key: use a random per-launch one instead."""
    key = (configured or "").strip()
    lowered = key.lower()
    if key in INSECURE_SECRET_KEYS or len(key) < 16 or "change" in lowered or "your-secret" in lowered:
        logger.warning(
            "SECRET_KEY is missing or a placeholder. Using a random key for this "
            "launch (sessions reset on restart). Set SECRET_KEY in .env to keep them."
        )
        return secrets.token_hex(32)
    return key


SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=()",
    # The existing templates use inline scripts/styles and CDN assets, so
    # script-src keeps 'unsafe-inline'. The valuable parts are the restrictions
    # on framing, form targets, plugins and where data can be sent.
    "Content-Security-Policy": (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; "
        "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com https://fonts.googleapis.com; "
        "font-src 'self' data: https://fonts.gstatic.com https://cdnjs.cloudflare.com; "
        "img-src 'self' data: blob:; "
        "connect-src 'self' ws://127.0.0.1:* ws://localhost:*; "
        "object-src 'none'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    ),
}


SECURITY_HEADERS_SCRIPT_SRC = "script-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; "


def _script_src() -> str:
    """The desktop window needs eval for its native-to-page calls; the browser build does not."""
    import os
    extra = " 'unsafe-eval'" if os.environ.get("PINGPAL_DESKTOP") == "1" else ""
    return f"script-src 'self' 'unsafe-inline'{extra} https://cdn.jsdelivr.net https://cdnjs.cloudflare.com; "


def install_security(app, port: int = 5000, extra_hosts: Iterable[str] = (), extra_origins: Iterable[str] = ()):
    """Attach request guards and headers to a Flask app."""
    from flask import jsonify, request

    extra_hosts = list(extra_hosts)
    extra_origins = list(extra_origins)

    @app.before_request
    def _pingpal_guard():
        if app.config.get("PINGPAL_SECURITY_DISABLED"):  # tests only
            return None
        if not host_is_allowed(request.host, port, extra_hosts):
            logger.warning("Blocked request with unexpected Host header: %r", request.host)
            return jsonify({"success": False, "error": "Forbidden host"}), 403

        if request.headers.get("Sec-Fetch-Site", "").lower() == "cross-site":
            logger.warning("Blocked cross-site request to %s", request.path)
            return jsonify({"success": False, "error": "Cross-site requests are not allowed"}), 403

        if request.method not in SAFE_METHODS:
            origin = request.headers.get("Origin") or referer_origin(request.headers.get("Referer"))
            # Non-browser clients (curl, tests, the desktop shell) send no Origin;
            # browsers always do for POST. If one is present it must be ours.
            if origin and not origin_is_allowed(origin, port, extra_origins):
                logger.warning("Blocked request from foreign origin %r to %s", origin, request.path)
                return jsonify({"success": False, "error": "Origin not allowed"}), 403
        return None

    @app.after_request
    def _pingpal_headers(response):
        for name, value in SECURITY_HEADERS.items():
            if name == "Content-Security-Policy":
                value = value.replace(SECURITY_HEADERS_SCRIPT_SRC, _script_src())
            response.headers.setdefault(name, value)
        if request.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    return app
