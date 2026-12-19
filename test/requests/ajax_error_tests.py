"""Ajax failures must reach the person looking at the page.

The loading page submits a mapping with $.ajax and, on failure, used to show
only `xhr.statusText` -- the status phrase, "INTERNAL SERVER ERROR" -- throwing
away the explanation the server had sent.  Every mapping defect therefore looked
identical, and the better the server-side message, the less it mattered.

What this checks is the half a test can check: an ajax caller is answered with
JSON carrying the message, whatever the failure is, and a page caller still gets
the rendered page.  (The other half -- `gn2AjaxErrorMessage()` preferring
`responseJSON.error` over `statusText` -- is in
new/javascript/ajax_error.js.)

Run against the site you are deploying *and* against the live one:

    ./bin/test-website --ajax-errors http://127.0.0.1:4302
    ./bin/test-website --ajax-errors https://genenetwork.org

On a site that predates this change the check fails, and that is the finding:
the ajax caller there is given an HTML page and its status phrase is all the
person sees.
"""
import json

import requests

AJAX_HEADERS = {"X-Requested-With": "XMLHttpRequest"}

# A mapping request that cannot succeed: no sample values at all.  It must be
# answered, not executed, which makes it safe to send to the live site.
INCOMPLETE_MAPPING = {
    "trait_id": "1427571_at",
    "dataset": "HC_M2_0606_P",
    "group": "BXD",
    "species": "mouse",
    "method": "gemma",
    "tool_used": "Mapping",
    "form_url": "/run_mapping",
}


def _check_error_page(host, error_url, what):
    """The ajax answer must point at the regular GeneNetwork error page."""
    if not error_url:
        raise AssertionError(
            "%s answered JSON without error_url, so the page that made the call "
            "has no error page to show" % what)
    response = requests.get(host + error_url, timeout=120)
    print("  Error page: ", response.status_code, error_url)
    body = response.text
    if "This error is not what we wanted to see" not in body:
        raise AssertionError(
            "%s: %s is not the regular GN2 error page" % (what, error_url))
    return body


def _json_error(response, what):
    """Return the error text of a JSON error answer, or raise."""
    ctype = response.headers.get("Content-Type", "")
    if "application/json" not in ctype:
        raise AssertionError(
            "%s answered %s as %r: an ajax caller was given a page it cannot "
            "show, which is how 'INTERNAL SERVER ERROR' ended up on screen"
            % (what, response.status_code, ctype))
    try:
        payload = response.json()
    except ValueError as err:
        raise AssertionError(
            "%s answered JSON that does not parse: %s" % (what, err)) from err
    message = payload.get("error") or payload.get("message")
    if not message:
        raise AssertionError(
            "%s answered JSON without an error message: %r" % (what, payload))
    if message.strip() in ("INTERNAL SERVER ERROR", "Internal Server Error"):
        raise AssertionError(
            "%s answered with the bare status phrase %r" % (what, message))
    return message


def check_ajax_errors(args_obj, parser):
    """Check that ajax failures carry the server's own words."""
    print("")
    print("Checking ajax error responses.")
    host = args_obj.host

    print("  an ajax request to an endpoint that does not exist")
    response = requests.get(host + "/this-endpoint-does-not-exist",
                            headers=AJAX_HEADERS, timeout=60)
    print("  Status: ", response.status_code)
    message = _json_error(response, "unknown endpoint")
    print("  Message: ", message[:120])
    _check_error_page(host, response.json().get("error_url"), "unknown endpoint")

    print("  an ajax mapping request that cannot be run")
    response = requests.post(host + "/run_mapping",
                             headers=AJAX_HEADERS,
                             data=INCOMPLETE_MAPPING,
                             timeout=300)
    print("  Status: ", response.status_code)
    if response.status_code == 200:
        # A complete run would have answered with a redirect_url; this one has
        # no sample values, so a 200 means it was treated as a success.
        payload = response.json()
        raise AssertionError(
            "an incomplete mapping answered 200 instead of an error: %r"
            % json.dumps(payload)[:200])
    message = _json_error(response, "incomplete mapping")
    print("  Message: ", message[:120])
    _check_error_page(host, response.json().get("error_url"), "incomplete mapping")

    print("  the same request without the ajax header still gets a page")
    response = requests.post(host + "/run_mapping",
                             data=INCOMPLETE_MAPPING,
                             timeout=300)
    ctype = response.headers.get("Content-Type", "")
    print("  Status: ", response.status_code, "| Type:", ctype)
    if "text/html" not in ctype:
        raise AssertionError(
            "a page request was answered as %r, expected text/html" % ctype)
    if response.status_code < 400:
        raise AssertionError(
            "an incomplete mapping answered %s, expected an error status"
            % response.status_code)

    print("  the mapping progress page without a mapping form")
    response = requests.post(host + "/loading",
                             headers=AJAX_HEADERS, data={}, timeout=120)
    print("  Status: ", response.status_code)
    if response.status_code == 200:
        raise AssertionError(
            "the progress page answered 200 for an empty form; it cannot show "
            "progress it was not given")
    message = _json_error(response, "progress page without a form")
    print("  Message: ", message[:120])

    print("Ajax errors carry their message.")
