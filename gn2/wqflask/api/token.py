
"""GeneNetwork tokens for the JSON API.

The API under /api/v_pre1 answers questions about genotypes, phenotypes and
traits.  It used to answer them to anybody; it now wants a GeneNetwork token,
the same one gn-auth issues for the web UI, sent as

    Authorization: Bearer <token>

No token, an expired token or a token that cannot be verified all get the same
401 with an explanation -- an API client should be able to read the error and
know what to do next, not guess.

The token itself is checked by gn2/wqflask/oauth2/client.py, which is also what
the browser session uses: one idea of what a GeneNetwork token is (RS256, signed
by the auth server, claims validated against the auth server's public JWKS, with
one shared cache of those keys).  This module only turns "no token" and "bad
token" into the API's error shape.

Setting API_REQUIRES_GN_TOKEN to False turns the requirement off, for a
deployment that cannot reach an auth server at all.
"""
from flask import current_app, jsonify, request

from gn2.wqflask.external_errors import ExternalRequestError
from gn2.wqflask.oauth2.client import authserver_uri, verify_access_token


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
                        + authserver_uri() + " (gn-auth)."),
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
        verification = verify_access_token(token.strip())
    except ExternalRequestError:
        return token_required_error(
            "This server cannot reach the GeneNetwork auth server to check the"
            " token right now; try again shortly.", status=503)

    reason = verification.either(lambda why: why, lambda _claims: "")
    if reason:
        return token_required_error(
            "The GeneNetwork token sent could not be verified "
            f"({reason}): it is malformed, signed by another key, or expired.  "
            "Fetch a fresh one from " + authserver_uri() + ".")
    return None
