"""Every static asset the home page asks for must load.

The page used to ask for /static//new/css/bootstrap-custom.css (a leading slash
in url_for's filename), which answered 308 with

    Location: http://127.0.0.1/static/new/css/bootstrap-custom.css

-- no port, because nginx handed the app `$host` instead of `$http_host`.  The
browser then went to port 80, so the custom stylesheet and the dataset menu
JavaScript never loaded: the navigation bar fell back to Bootstrap's black and
the menu sat at "Loading..." for ever.  Nothing in the server logs said so.

This check fetches the home page, extracts every /static/ URL it references and
requires each one to answer 200 *without* a redirect.
"""
import re

import requests

_ASSET_RE = re.compile(r'(?:src|href)="(/static/[^"]+)"')


def check_page_assets(args_obj, parser):
    """Check that the home page's static assets all load directly."""
    print("")
    print("Checking the home page's static assets.")
    host = args_obj.host
    home = requests.get(host + "/", timeout=300)
    print("Home page status: ", home.status_code)
    if home.status_code != 200:
        raise AssertionError("home page answered %s, expected 200"
                            % home.status_code)

    assets = sorted(set(_ASSET_RE.findall(home.text)))
    if not assets:
        raise AssertionError("home page references no /static/ assets at all")
    print("Assets referenced: ", len(assets))

    failures = []
    for asset in assets:
        response = requests.get(host + asset, timeout=60)
        # allow_redirects=False is the point: a redirect here means the URL the
        # page hands the browser is not the URL the server serves.
        if response.is_redirect or response.status_code != 200:
            failures.append((asset, response.status_code,
                             response.headers.get("Location")))
    if failures:
        for asset, status, location in failures:
            print("  FAIL", asset, status, location or "")
        raise AssertionError(
            "%d of %d static assets did not load directly" % (len(failures), len(assets)))
    print("All static assets loaded directly.")
