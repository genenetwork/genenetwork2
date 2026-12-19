# Run with something like
#
#   env GN2_PROFILE=/home/wrk/opt/gn-latest ./bin/genenetwork2 ./gn2/default_settings.py -c ../test/requests/test-website.py http://localhost:5003
#
# Mostly to pick up the Guix GN2_PROFILE and python modules

import sys
import argparse
import link_checker
from link_checker import check_links
from user_tests import check_user_features
from mapping_tests import check_mapping
from navigation_tests import check_navigation
from link_checker import check_packaged_js_files
from main_web_functionality import check_main_web_functionality
from partial_correlations_tests import check_all_partial_correlations
from correlation_tests import check_correlations, check_correlations_correctness
from search_tests import check_search
from page_tests import check_page_assets
from ajax_error_tests import check_ajax_errors

# Imports for integration tests
from unittest import TestSuite, TextTestRunner, TestLoader

print("Mechanical Rob firing up...")

def _wait_for(url, timeout=120, interval=2):
    """Poll url until the upstream service is ready or timeout elapses.

    Retries on ConnectionError (process not yet bound) and on 502/503
    (Nginx upstream-not-ready).  Any other HTTP status is treated as ready.
    Raises RuntimeError on timeout.
    """
    import time
    import requests
    deadline = time.monotonic() + timeout
    last_exc = None
    while time.monotonic() < deadline:
        try:
            resp = requests.get(url, timeout=5, allow_redirects=True)
            if resp.status_code not in (502, 503):
                return
        except requests.exceptions.ConnectionError as exc:
            last_exc = exc
        time.sleep(interval)
    raise RuntimeError(
        f"Service at {url} did not become available within {timeout}s"
    ) from last_exc

def run_all(args_obj, parser):
    print("")
    print("Running all tests.")
    print(args_obj)
    _wait_for(args_obj.host)
    link_checker.DO_FAIL = args_obj.fail
    check_main_web_functionality(args_obj, parser)
    check_links(args_obj, parser)
    check_packaged_js_files(args_obj, parser)
    check_mapping(args_obj, parser)
    check_correlations(args_obj, parser)
    # check_correlations_correctness(args_obj, parser)
    check_user_features(args_obj, parser)
    check_all_partial_correlations(args_obj, parser)
    check_search(args_obj, parser)
    check_page_assets(args_obj, parser)
    check_ajax_errors(args_obj, parser)
    # TODO: Add other functions as they are created.


def print_help(args_obj, parser):
    print(parser.format_help())


def dummy(args_obj, parser):
    print("Not implemented yet.")


def initTest(klass, gn2_url, es_url):
    loader = TestLoader()
    methodNames = loader.getTestCaseNames(klass)
    return [klass(mname, gn2_url, es_url) for mname in methodNames]


desc = """
This is Mechanical-Rob - an automated web server tester for
                         Genenetwork.org
"""
parser = argparse.ArgumentParser(description=desc)

parser.add_argument("--fail", help="Fail and stop on any error", action="store_true")

parser.add_argument(
    "-d",
    "--database",
    metavar="DB",
    type=str,
    default="db_webqtl_s",
    help="Use database (default db_webqtl_s)",
)

parser.add_argument(
    "host",
    metavar="HOST",
    type=str,
    default="http://localhost:5003",
    help="The url to the web server",
)

parser.add_argument(
    "-a",
    "--all",
    dest="accumulate",
    action="store_const",
    const=run_all,
    default=print_help,
    help="Runs all tests.",
)

parser.add_argument(
    "--assets",
    dest="accumulate",
    action="store_const",
    const=check_page_assets,
    default=print_help,
    help="Checks that the home page's static assets load without redirects.",
)

parser.add_argument(
    "--search",
    dest="accumulate",
    action="store_const",
    const=check_search,
    default=print_help,
    help="Checks that the search results page renders (no sample list crash).",
)

parser.add_argument(
    "-l",
    "--link-checker",
    dest="accumulate",
    action="store_const",
    const=check_links,
    default=print_help,
    help="Checks for dead links.",
)

parser.add_argument(
    "-f",
    "--main-functionality",
    dest="accumulate",
    action="store_const",
    const=check_main_web_functionality,
    default=print_help,
    help="Checks for main web functionality.",
)

parser.add_argument(
    "-m",
    "--mapping",
    dest="accumulate",
    action="store_const",
    const=check_mapping,
    default=print_help,
    help="Checks for mapping.",
)

parser.add_argument(
    "-c",
    "--correlations",
    dest="accumulate",
    action="store_const",
    const=check_correlations,
    default=print_help,
    help="Checks that correlations run correctly.",
)

parser.add_argument(
    "-e",
    "--correlations-correctness",
    dest="accumulate",
    action="store_const",
    const=check_correlations_correctness,
    default=print_help,
    help="Check that the correlation results are correct"
)

parser.add_argument(
    "--ajax-errors",
    dest="accumulate",
    action="store_const",
    const=check_ajax_errors,
    default=print_help,
    help="Check that ajax failures carry the server's message, not just the status phrase"
)

parser.add_argument(
    "-u",
    "--user-features",
    dest="accumulate",
    action="store_const",
    const=check_user_features,
    default=print_help,
    help="Check for regressions in user-related features"
)

parser.add_argument(
    "-p",
    "--partial-correlations",
    dest="accumulate",
    action="store_const",
    const=check_all_partial_correlations,
    default=print_help,
    help="Check for regressions in partial correlations features"
)


args = parser.parse_args()


args.accumulate(args, parser)
