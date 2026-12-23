"""Authentication endpoints."""
import uuid
import logging
import datetime
from urllib.parse import urljoin, urlparse, urlunparse

from authlib.jose import jwt, KeySet
from flask import (flash,
                   request,
                   url_for,
                   jsonify,
                   redirect,
                   Blueprint,
                   render_template,
                   current_app as app)

from . import jwks
from . import session
from .checks import require_oauth2
from .request_utils import user_details, process_error
from .client import (SCOPE,
                     oauth2_get,
                     oauth2_post,
                     no_token_post,
                     user_logged_in,
                     authserver_uri,
                     oauth2_clientid)

toplevel = Blueprint("toplevel", __name__)
logger = logging.getLogger(__name__)

@toplevel.route("/register-client", methods=["GET", "POST"])
@require_oauth2
def register_client():
    """Register an OAuth2 client."""
    return "USER IS LOGGED IN AND SUCCESSFULLY ACCESSED THIS ENDPOINT!"


@toplevel.route("/code", methods=["GET"])
def authorisation_code():
    """Use authorisation code to get token."""
    code = request.args.get("code", "")
    if bool(code):
        base_url = urlparse(request.base_url, scheme=request.scheme)
        jwtkey = jwks.newest_jwk_with_rotation(
            jwks.jwks_directory(app, "GN2_SECRETS"),
            int(app.config["JWKS_ROTATION_AGE_DAYS"]))
        issued = datetime.datetime.now()
        request_data = {
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "code": code,
            "scope": SCOPE,
            "redirect_uri": urljoin(
                urlunparse(base_url),
                url_for("oauth2.toplevel.authorisation_code")),
            "assertion": jwt.encode(
                header={
                    "alg": "RS256",
                    "typ": "jwt",
                    "kid": jwtkey.as_dict()["kid"]},
                payload={
                    "iss": str(oauth2_clientid()),
                    "sub": request.args["user_id"],
                    "aud": urljoin(authserver_uri(), "auth/token"),
                    "exp": (issued + datetime.timedelta(minutes=5)).timestamp(),
                    "nbf": int(issued.timestamp()),
                    "iat": int(issued.timestamp()),
                    "jti": str(uuid.uuid4())},
                key=jwtkey).decode("utf8"),
            "client_id": app.config["OAUTH2_CLIENT_ID"]
        }

        def __error__(error):
            flash(f"{error['error']}: {error['error_description']}",
                  "alert-danger")
            logger.debug("Request error (%s) %s: %s",
                         error["status_code"], error["error_description"],
                         request_data)
            return redirect("/")

        def __success__(token):
            session.set_user_token(token)
            for attempt in range(3):
                try:
                    udets = user_details(True)
                    break
                except Exception:
                    if attempt == 2:
                        raise
                    time.sleep(0.05 * (attempt + 1))
            session.set_user_details({
                **udets,
                "user_id": uuid.UUID(udets["user_id"]),
                "token": session.user_token(),
                "logged_in": True
            })
            redirect_url = session.session_info().get("redirect_url", "/")
            session.clear_redirect_url()
            return redirect(redirect_url)

        return no_token_post("auth/token", json=request_data).either(
            lambda err: __error__(process_error(err)), __success__)
    flash("AuthorisationError: No code was provided.", "alert-danger")
    return redirect("/")


@toplevel.route("/public-jwks", methods=["GET"])
def public_jwks():
    """Provide endpoint that returns the public keys."""
    return jsonify({
        "documentation": "The keys are listed in order of creation.",
        "jwks": KeySet(jwks.list_jwks(
            jwks.jwks_directory(app, "GN2_SECRETS"))).as_dict().get("keys")
    })


@toplevel.route("/authserver-passthrough", methods=["GET", "POST"])
def passthrough():
    """Pass any requests on to the auth server.

    We do not provide the token to javascript, so we need a way to pass the
    requests from javascript to the auth server, attaching the token in the
    process."""
    if request.method == "GET":
        _data = dict(request.args)

    if request.method == "POST":
        match request.headers.get("Content-Type"):
            case "application/json":
                _data = request.json
            case "multipart/form-data":
                _data = dict(request.form)
            case _:
                return 400, {
                    "error": "invalid-request",
                    "description": (
                        "Expected the 'Content-Type' to be one of "
                        "'application/json' and 'multipart/form-data'.")
                }

    if not bool(_data.get("passthrough_endpoint", "").strip()):
        _resp = jsonify({
            "error": "mandatory-argument-missing",
            "description": (
                "The mandatory argument 'passthrough_endpoint' was not "
                "provided.")
        })
        _resp.status_code = 400
        return _resp

    return (oauth2_get if request.method == "GET" else oauth2_post)(
        _data["passthrough_endpoint"],
        json={
            key: value
        for key, value in _data.items()
        if key != "passthrough_endpoint"
        },
        headers={
            "Content-Type": "application/json"
        }).either(lambda _err: process_error(_err), lambda _res: _res)
