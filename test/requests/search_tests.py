"""Search results page: the check that would have caught the sample-list crash.

The search results page builds a group's sample list (Redis, then
<group>.json, then the .geno file, then the database).  A deployment without
genotype files used to answer 500 with

    TypeError: unsupported operand type(s) for +: 'NoneType' and 'str'

because the missing file name went into get_samplelist_from_geno() as None.
Run this against the site you are deploying *and* against the live one:

    ./bin/test-website -a http://127.0.0.1:4302      # all checks
    ./bin/test-website --search http://127.0.0.1:4302
    ./bin/test-website --search https://genenetwork.org
"""
import requests

SEARCH_URL = ("/search?species=mouse&group=BXD&type=Hippocampus+mRNA"
              "&dataset=HC_M2_0606_P&search_terms_or=shh&search_terms_and="
              "&accession_id=None&FormID=searchResult")


def check_search(args_obj, parser):
    """Fetch the search results page and check it rendered results."""
    print("")
    print("Checking the search results page.")
    url = args_obj.host + SEARCH_URL
    print("URL: ", url)
    response = requests.get(url, timeout=300)
    print("Status: ", response.status_code)
    body = response.text
    # The *error* page titles itself "Search Results" too and answers 200, so a
    # status check alone passes on a broken deployment: the notice in the body
    # is what tells them apart.  (This is how "search does not work here"
    # looked like a working page.)
    if "incorrect search command" in body:
        raise AssertionError(
            "search page rendered the error notice instead of results")
    if "The search could not be run on this server" in body:
        raise AssertionError(
            "search backend unavailable (no Xapian index?): %s"
            % response.status_code)
    if "Traceback (most recent call last)" in body:
        raise AssertionError("search page rendered a traceback")
    if response.status_code != 200:
        raise AssertionError(
            "search page answered %s, expected 200" % response.status_code)
    # The page titles itself "Search Results" and names the group it searched.
    for expected in ("Search Results", "BXD"):
        if expected not in body:
            raise AssertionError(
                "search page rendered but does not contain %r" % expected)
    print("Search page rendered.")
