"""GeneNetwork tokens for the JSON API.

The API under /api/v_pre1 answers questions about genotypes, phenotypes and
traits.  It used to answer them to anybody; it now wants a GeneNetwork token,
the same one gn-auth issues for the web UI, sent as

    Authorization: Bearer <token>

No token, an expired token or a token this server cannot verify all get the
same 401 with an explanation -- an API client should be able to read the error
and know what to do next, not guess.

Tokens are verified against the auth server's public JWKS
(AUTH_SERVER_URL + "auth/public-jwks", the same source genenetwork2 uses for
browser sessions).  The keys are cached in-process for an hour so a burst of
API calls does not fetch them per request.

Setting API_REQUIRES_GN_TOKEN to False turns the requirement off, for a
deployment that cannot reach an auth server at all.
"""
import time
from urllib.parse import urljoin

import requests
from authlib.jose import JsonWebKey, JsonWebToken
from authlib.jose.errors import BadSignatureError, JoseError
from flask import current_app, jsonify, request

#: One hour, in seconds.
JWKS_CACHE_SECONDS = 3600

_JWKS_CACHE = {"fetched_at": 0.0, "keys": None, "source": None}


def _auth_server() -> str:
    return current_app.config["AUTH_SERVER_URL"]


def _jwks():
    """Return the auth server's public keys, cached for an hour."""
    now = time.time()
    source = _auth_server()
    cached = _JWKS_CACHE
    if (cached["keys"] and cached["source"] == source
            and (now - cached["fetched_at"]) < JWKS_CACHE_SECONDS):
        return cached["keys"]

    uri = urljoin(source, "auth/public-jwks")
    response = requests.get(uri, timeout=10)
    response.raise_for_status()
    keys = [JsonWebKey.import_key(key) for key in response.json()["jwks"]]
    _JWKS_CACHE.update({"fetched_at": now, "keys": keys, "source": source})
    return keys


def _decode(token: str):
    """Decode and verify TOKEN, or raise."""
    jwt = JsonWebToken(["RS256"])
    for key in _jwks():
        try:
            return jwt.decode(token, key)
        except BadSignatureError:
            continue
    raise JoseError("no key from the auth server verifies this token")


def token_required_error(detail: str, status: int = 401):
    """The one error shape the API returns when a token is missing or bad."""
    return jsonify({
        "errors": [{
            "status": status,
            "title": "GeneNetwork token required",
            "detail": detail,
            "meta": {
                "how": ("Send your token as 'Authorization: Bearer <token>'. "
                        "Tokens are issued by the GeneNetwork auth server at "
                        + _auth_server() + " (gn-auth)."),
                "docs": "/api/v_pre1/",
            },
        }]}), status


def require_gn_token():
    """Answer 401 unless the request carries a valid GeneNetwork token.

    Meant for `app.before_request`; returns None when the request may proceed.
    """
    if not current_app.config.get("API_REQUIRES_GN_TOKEN", True):
        return None

    header = request.headers.get("Authorization", "")
    scheme, _sep, token = header.partition(" ")
    if not header or scheme.lower() != "bearer" or not token.strip():
        return token_required_error(
            "This endpoint needs a GeneNetwork token and none was sent.")
    try:
        _decode(token.strip())
    except JoseError:
        return token_required_error(
            "The GeneNetwork token sent could not be verified: it is malformed,"
            " signed by another key, or expired.  Fetch a fresh one from "
            + _auth_server() + ".")
    except requests.RequestException:
        return token_required_error(
            "This server cannot reach the GeneNetwork auth server to check the"
            " token right now; try again shortly.", status=503)
    return None
