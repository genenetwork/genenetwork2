# Copyright (C) 2012-2013 Sam Ockman
# Copyright (C) 2012, 2014, 2019-2021, 2024-2025 Zachary A. Sloan
# Copyright (C) 2015 Danny Arends
# Copyright (C) 2016, 2018 Pjotr Prins
# Copyright (C) 2020-2021, 2024 Alexander Kabui
# Copyright (C) 2020-2021, 2024-2025 Bonface Munyoki
# Copyright (C) 2021-2026 Frederick Muriuki Muriithi
# Copyright (C) 2023 Arun Isaac

"""Entry point for flask app"""
# pylint: disable=C0413,E0611
import os
import re
import sys
import time
import logging
import datetime
from typing import Tuple
from pathlib import Path
from urllib.parse import urljoin, urlparse

import redis
import jinja2
from flask_session import Session
from authlib.jose import JsonWebKey
from cachelib import FileSystemCache
from flask import (g, Flask, flash, session, Response, redirect, current_app, request,
                   abort, send_from_directory)


from gn2.utility import formatting

from gn2.wqflask.group_manager import group_management
from gn2.wqflask.resource_manager import resource_management
from gn2.wqflask.metadata_edits import metadata_edit
from gn2.wqflask.edit import metadata

from gn2.wqflask.api.markdown import glossary_blueprint
from gn2.wqflask.api.markdown import references_blueprint
from gn2.wqflask.api.markdown import links_blueprint
from gn2.wqflask.api.markdown import policies_blueprint
from gn2.wqflask.api.markdown import environments_blueprint
from gn2.wqflask.api.markdown import facilities_blueprint
from gn2.wqflask.api.markdown import blogs_blueprint
from gn2.wqflask.api.markdown import news_blueprint
from gn2.wqflask.api.markdown import xapian_syntax_blueprint
from gn2.wqflask.api.markdown import gn_docs_blueprint
from gn2.wqflask.api.jobs import jobs as jobs_bp
from gn2.wqflask.oauth2.routes import oauth2
from gn2.wqflask.oauth2.client import user_logged_in
from gn2.wqflask.oauth2.collections import num_collections
from gn2.wqflask.oauth2.request_utils import user_details, authserver_authorise_uri

from gn2.wqflask.jupyter_notebooks import jupyter_notebooks
from gn_libs.http_logging import SilentHTTPHandler
from gn_libs.logging import setup_logging, setup_modules_logging

from gn2.wqflask.startup import (
    StartupError,
    startup_errors,
    check_mandatory_configs)


def numcoll():
    """Handle possible errors."""
    try:
        return num_collections()
    except Exception as _exc:
        current_app.logger.error(
            "Error loading number of collections", exc_info=True)
        return "ERROR"


def setup_http_logger(appl: Flask) -> None:
    """Setup HTTP handler for logging."""
    node = "CD" if "auth-cd" in appl.config.get("AUTH_SERVER_URL", "") else "Production"
    sheepdog_port = appl.config.get("SHEEPDOG_PORT", 5050)
    http_handler = SilentHTTPHandler(
        endpoint = f"http://localhost:{sheepdog_port}/emit/{node}/genenetwork2"
    )
    appl.logger.addHandler(http_handler)


app = Flask(__name__)
## BEGIN: Setup configurations ##
# See http://flask.pocoo.org/docs/config/#configuring-from-files
# Note no longer use the badly named WQFLASK_OVERRIDES (nyi)
app.config.from_object('gn2.default_settings')
app.config.from_envvar('GN2_SETTINGS')
# BEGIN: SECRETS -- Should be the last of the settings to load
secrets_file = Path(app.config.get("GN2_SECRETS", "")).absolute()
if secrets_file.exists() and secrets_file.is_file():
    app.config.from_pyfile(str(secrets_file))
# END: SECRETS

app.config["SESSION_CACHELIB"] = FileSystemCache(
    cache_dir=Path(app.config["SESSION_FILESYSTEM_CACHE_PATH"]).absolute(),
    threshold=int(app.config["SESSION_FILESYSTEM_CACHE_THRESHOLD"]),
    default_timeout=int(app.config["SESSION_FILESYSTEM_CACHE_TIMEOUT"]))
app.config['TEMPLATES_AUTO_RELOAD'] = True
## END: Setup configurations ##
setup_logging(app)
setup_http_logger(app)
setup_modules_logging(
    app.logger, tuple(app.config.get("LOGGABLE_MODULES", tuple())))
### DO NOT USE logging BEFORE THIS POINT!!!! ###

app.jinja_env.globals.update(
    undefined=jinja2.StrictUndefined,
    numify=formatting.numify,
    logged_in=user_logged_in,
    authserver_authorise_uri=authserver_authorise_uri,
    user_details=user_details,
    num_collections=numcoll,
    is_test_feature_enabled=app.config.get("TEST_FEATURE_SWITCH", False),
    debug_banner=app.config.get("DEBUG_BANNER", False),
    datetime=datetime)


def __load_brand__():
    """Return the brand dictionary for this deployment.

    Starting point is BRAND in default_settings.py -- this repository's own
    branding -- and a selected brand (WEBSERVER_BRANDING, a name, looked up under
    WEBSERVER_BRANDING_DIR) overrides keys one by one.  Nothing here is a
    template edit: a brand is configuration plus, optionally, a stylesheet and a
    logo of its own.

    A brand directory that does not exist, or a brand.py that cannot be read, is
    a configuration error -- but one that must not take the site down: the
    brand is data an operator owns, and a brand directory that failed to mount
    (a container mount point, a typo in WEBSERVER_BRANDING_DIR) would otherwise
    kill every worker at import time.  It is logged as an error and the shipped
    BRAND is served instead, so the site stays up and the mistake is visible.
    """
    brand = dict(app.config.get("BRAND") or {})
    name = app.config.get("WEBSERVER_BRANDING")
    if not name:
        return brand
    if not re.fullmatch(r"[A-Za-z0-9_-]+", str(name)):
        app.logger.error("WEBSERVER_BRANDING=%r is not a plain name; "
                         "serving the shipped brand", name)
        return brand
    root = app.config.get("WEBSERVER_BRANDING_DIR")
    if not root:
        app.logger.error("WEBSERVER_BRANDING=%s is set but "
                         "WEBSERVER_BRANDING_DIR is not: the brand has nowhere "
                         "to be read from; serving the shipped brand", name)
        return brand
    source = Path(root) / str(name) / "brand.py"
    if not source.is_file():
        app.logger.error("no brand file at %s; serving the shipped brand "
                         "(is %s mounted?)", source, root)
        return brand
    namespace = {}
    try:
        exec(compile(source.read_text(), str(source), "exec"), namespace)
    except Exception:
        app.logger.exception("brand file %s cannot be read; serving the "
                             "shipped brand", source)
        return brand
    for key, value in namespace.items():
        # brand.py is written in the conventional UPPERCASE (TITLE, LOGO, ...);
        # the dictionary the templates read is lowercase.
        if key.isupper() and key.lower() in brand:
            brand[key.lower()] = value
    brand["name"] = str(name)
    return brand


def __merge_links__(brand, links_default, links_order):
    """Merge a brand's link groups over the shipped ones, per group.

    A brand says only what differs -- {"gn2": {...}} replaces that group and
    inherits the rest -- so a group added upstream still appears on a site that
    overrides some other group.  Groups the brand adds appear after the shipped
    ones, in the order they were written.
    """
    links = dict(links_default)
    order = list(links_order)
    for key, group in (brand.get("links") or {}).items():
        links[key] = group
        if key not in order:
            order.append(key)
    brand["links"] = links
    brand["links_order"] = order
    return brand


def __load_brand_templates__(brand):
    """Let a brand override a core template by name, without touching core.

    A brand's templates/ directory is searched first and everything else falls
    through to this repository's templates.  That is what makes the fragments a
    menu is made of brand-editable (a footer list with markup in it, say) while
    the other 200 templates stay shared -- and it is why the override list should
    stay small: an overridden template is a copy that can fall behind.
    """
    root = app.config.get("WEBSERVER_BRANDING_DIR")
    name = brand.get("name")
    if not (root and name):
        return
    directory = Path(root) / str(name) / "templates"
    if directory.is_dir():
        app.jinja_loader = jinja2.ChoiceLoader(
            [jinja2.FileSystemLoader(str(directory)), app.jinja_loader])


BRAND = __merge_links__(__load_brand__(),
                       app.config.get("LINKS_DEFAULT") or {},
                       app.config.get("LINKS_ORDER") or [])
app.config["BRAND"] = BRAND
__load_brand_templates__(BRAND)


@app.context_processor
def __inject_brand__():
    """Make {{ brand.* }} available to every template."""
    return {"brand": app.config["BRAND"]}


@app.route("/brand/<path:filename>")
def brand_static(filename):
    """Serve a selected brand's assets (logo, favicon, stylesheet).

    The brand directory lives outside the application tree -- it is mounted
    read-only in a container -- so url_for('static') cannot reach it, and that is
    the point: a brand is data an operator supplies, not files in the image.
    """
    name = app.config["BRAND"].get("name")
    root = app.config.get("WEBSERVER_BRANDING_DIR")
    if not (name and root):
        abort(404)
    return send_from_directory(str(Path(root) / str(name) / "static"), filename)


# Registering blueprints
app.register_blueprint(gn_docs_blueprint, url_prefix="/gn-docs")
app.register_blueprint(glossary_blueprint, url_prefix="/glossary")
app.register_blueprint(references_blueprint, url_prefix="/references")
app.register_blueprint(links_blueprint, url_prefix="/links")
app.register_blueprint(policies_blueprint, url_prefix="/policies")
app.register_blueprint(environments_blueprint, url_prefix="/environments")
app.register_blueprint(facilities_blueprint, url_prefix="/facilities")
app.register_blueprint(blogs_blueprint, url_prefix="/blogs")
app.register_blueprint(news_blueprint, url_prefix="/news")
app.register_blueprint(xapian_syntax_blueprint, url_prefix="/search-syntax")
app.register_blueprint(jupyter_notebooks, url_prefix="/jupyter_notebooks")

app.register_blueprint(resource_management, url_prefix="/resource-management")
app.register_blueprint(metadata_edit, url_prefix="/datasets/")
app.register_blueprint(metadata,
                       url_prefix="/metadata/")
app.register_blueprint(group_management, url_prefix="/group-management")
app.register_blueprint(jobs_bp, url_prefix="/jobs")
app.register_blueprint(oauth2, url_prefix="/oauth2")

from gn2.wqflask.app_errors import register_error_handlers
register_error_handlers(app)

try:
    check_mandatory_configs(app)
except StartupError as serr:
    app.startup_error = serr
    app.register_blueprint(startup_errors, url_prefix="/")

server_session = Session(app)

from gn2.utility.responses import enforce_utf8_charset

@app.before_request
def before_request():
    g.request_start_time = time.time()
    g.request_time = lambda: "%.5fs" % (time.time() - g.request_start_time)


@app.after_request
def after_request(response: Response) -> Response:
    """Act on the response before sending it back."""
    return enforce_utf8_charset(response)


@app.context_processor
def inject_banner_cookie():
    hide_test_banner = request.cookies.get('hide_test_banner') == 'true'
    return dict(hide_test_banner=hide_test_banner)
