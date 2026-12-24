# Copyright (C) 2020-2021, 2024-2025 Alexander Kabui
# Copyright (C) 2020-2021, 2025 Bonface Munyoki
# Copyright (C) 2021, 2024 Zachary A. Sloan
# Copyright (C) 2023 Arun Isaac
# Copyright (C) 2024, 2026 Frederick Muriuki Muriithi
# Copyright (C) 2025 Pjotr Prins

"""Markdown routes

Render pages from github, or if they are unavailable, look for it else where
"""

import requests
import markdown
import os
import sys
import urllib.parse
from urllib.parse import urljoin
from pathlib import Path

from bs4 import BeautifulSoup  # type: ignore

from flask import Blueprint

from typing import Dict
from typing import List

from gn2.utility.responses import send_from_directory
from gn2.wqflask.flask_extensions import render_template



glossary_blueprint = Blueprint('glossary_blueprint', __name__)
references_blueprint = Blueprint("references_blueprint", __name__)
environments_blueprint = Blueprint("environments_blueprint", __name__)
links_blueprint = Blueprint("links_blueprint", __name__)
policies_blueprint = Blueprint("policies_blueprint", __name__)
facilities_blueprint = Blueprint("facilities_blueprint", __name__)
news_blueprint = Blueprint("news_blueprint", __name__)
xapian_syntax_blueprint = Blueprint("xapian_syntax_blueprint", __name__)

blogs_blueprint = Blueprint("blogs_blueprint", __name__)
gn_docs_blueprint = Blueprint("gn_docs_blueprint", __name__)


class DocumentationNotConfigured(RuntimeError):
    """A branded site has no documentation tree of its own.

    Not a 500: nothing is broken in the code.  The site is branded and its
    gn-docs checkout is missing or incomplete -- a configuration of this
    deployment -- and the page must say that rather than show another site's
    text.
    """


def _brand_name():
    """The brand this deployment serves, or "" if it serves the shipped one."""
    from flask import current_app
    return str(current_app.config.get("WEBSERVER_BRANDING") or "")


def fetch_raw_markdown(file_path):
    """Return a page from the gn-docs repository: {"content": ..., ...}.

    Three sources, in this order:

    1. ``GN_DOCS_DIR``, a local checkout if the deployment has one.  This is what
       a container uses: no network and no certificate bundle inside the image,
       and a site can bring a docs tree of its own.
    2. gn-guile's ``/edit``, which is how production serves these pages: it reads
       the working branch of the deployment's checkout.
    3. the raw file on GitHub, as a last resort.

    Each attempt that fails says which source it was, so a 500 names the reason
    instead of the bare traceback of whichever came last.

    A *branded* site stops after step 1.  Sources 2 and 3 read the upstream
    tree, and upstream's glossary, links and policies are not this site's: they
    name the other institution and describe its deployment.  Serving them under
    a brand misattributes the text silently, so a brand without its own docs
    tree gets a notice saying so (DocumentationNotConfigured) and only an
    unbranded deployment falls back.
    """
    from gn2.utility.tools import GN_GUILE_SERVER_URL, get_setting
    import os

    # get_setting, not os.environ: GN2 reads gn2.conf into app.config, it does
    # not export it, so an environment lookup finds nothing in a deployment that
    # sets GN_DOCS_DIR the way the others are set.
    local = get_setting("GN_DOCS_DIR")
    if local:
        path = os.path.join(local, file_path)
        try:
            with open(path, "r", encoding="utf-8") as handle:
                return {"content": handle.read(), "file_path": file_path}
        except OSError as exc:
            last = f"{path}: {exc}"
    else:
        last = "GN_DOCS_DIR is not set"

    brand = _brand_name()
    if brand:
        raise DocumentationNotConfigured(
            f"{file_path} is not in this site's documentation tree ({last}), "
            f"and the site is branded ({brand}) so the upstream text is not "
            f"served in its place")

    safe_query = urllib.parse.urlencode({"file_path": file_path})
    try:
        response = requests.get(
            urljoin(GN_GUILE_SERVER_URL, f"edit?{safe_query}"), timeout=10)
        response.raise_for_status()
        return response.json()
    except requests.RequestException as exc:
        last = f"gn-guile at {GN_GUILE_SERVER_URL} ({exc.__class__.__name__})"

    try:
        response = requests.get(
            "https://raw.githubusercontent.com/genenetwork/gn-docs/master/"
            + file_path, timeout=10)
        response.raise_for_status()
        return {"content": response.text, "file_path": file_path}
    except requests.RequestException as exc:
        last = f"{last}; GitHub raw ({exc.__class__.__name__})"

    raise RuntimeError(
        f"cannot read {file_path} from the gn-docs repository: tried {last}")


def render_markdown_as_html(content):
    """This method converts markdown to html for render"""
    return markdown.markdown(content, extensions=["tables"])



def render_markdown(file_name, is_remote_file=True):
    """Try to fetch the file name from Github and if that fails, try to
look for it inside the file system """
    github_url = ("https://raw.githubusercontent.com/"
                  "genenetwork/gn-docs/master/")

    if not is_remote_file:
        text = ""
        with open(file_name, "r", encoding="utf-8") as input_file:
            text = input_file.read()
        return markdown.markdown(text,
                                 extensions=['tables'])

    md_content = requests.get(f"{github_url}{file_name}")

    if md_content.status_code == 200:
        return markdown.markdown(md_content.content.decode("utf-8"),
                                 extensions=['tables'])

    return (f"\nContent for {file_name} not available. "
            "Please check "
            "(here to see where content exists)"
            "[https://github.com/genenetwork/gn-docs]. "
            "Please reach out to the gn2 team to have a look at this")


def get_file_from_python_search_path(pathname_suffix):
    cands = [os.path.join(d, pathname_suffix) for d in sys.path]
    try:
        return list(filter(os.path.exists, cands))[0]
    except IndexError:
        return None


def get_blogs(user: str = "genenetwork",
              repo_name: str = "gn-docs") -> dict:

    blogs: Dict[int, List] = {}
    github_url = f"https://api.github.com/repos/{user}/{repo_name}/git/trees/master?recursive=1"

    repo_tree = requests.get(github_url).json()["tree"]

    for data in repo_tree:
        path_name = data["path"]
        if path_name.startswith("blog") and path_name.endswith(".md"):
            split_path = path_name.split("/")[1:]
            try:
                year, title, file_name = split_path
            except Exception as e:
                year, file_name = split_path
                title = ""

            subtitle = os.path.splitext(file_name)[0]

            blog = {
                "title": title,
                "subtitle": subtitle,
                "full_path": path_name
            }

            if year in blogs:
                blogs[int(year)].append(blog)
            else:
                blogs[int(year)] = [blog]

    return dict(sorted(blogs.items(), key=lambda x: x[0], reverse=True))


@gn_docs_blueprint.route('/glossary')
def glossary():
    file_data = fetch_raw_markdown(file_path="general/glossary/glossary.md")
    return render_template(
        "generic_gn_docs.html",
        rendered_markdown=render_markdown_as_html(file_data["content"]),
        file_path=file_data["file_path"],
        file_title=Path(file_data["file_path"]).stem
    )


@gn_docs_blueprint.route('/references')
def references():

    file_data = fetch_raw_markdown(
        file_path="general/references/references.md")
    return render_template(
        "generic_gn_docs.html",
        rendered_markdown=render_markdown_as_html(file_data["content"]),
        file_path=file_data["file_path"],
        file_title=Path(file_data["file_path"]).stem
    )


@gn_docs_blueprint.route('/news')
def news():
    file_data = fetch_raw_markdown(file_path="general/news/news.md")
    return render_template(
        "generic_gn_docs.html",
        rendered_markdown=render_markdown_as_html(file_data["content"]),
        file_path=file_data["file_path"],
        file_title=Path(file_data["file_path"]).stem
    )


@gn_docs_blueprint.route('/xapian')
def xapian():
    file_data = fetch_raw_markdown(file_path="general/search/xapian_syntax.md")
    return render_template(
        "generic_gn_docs.html",
        rendered_markdown=render_markdown_as_html(file_data["content"]),
        file_path=file_data["file_path"],
        file_title=Path(file_data["file_path"]).stem
    )


@gn_docs_blueprint.route("/environments")
def environments():

    md_file = get_file_from_python_search_path("wqflask/DEPENDENCIES.md")
    svg_file = get_file_from_python_search_path(
        "wqflask/dependency-graph.html")
    svg_data = None
    if svg_file:
        with open(svg_file, 'r') as f:
            svg_data = "".join(
                BeautifulSoup(f.read(),
                              'lxml').body.script.contents)

    if md_file is not None:
        return (
            render_template("environment.html",
                            svg_data=svg_data,
                            rendered_markdown=render_markdown(
                                md_file,
                                is_remote_file=False)),
            200
        )
    # Fallback: Fetch file from server
    file_data = fetch_raw_markdown(
        file_path="general/environments/environments.md")
    return (render_template(
        "environment.html",
        svg_data=None,
        rendered_markdown=render_markdown_as_html(file_data["content"])))


@gn_docs_blueprint.route('/svg-dependency-graph')
def svg_graph():
    directory, file_name, _ = get_file_from_python_search_path(
        "wqflask/dependency-graph.svg").partition("dependency-graph.svg")
    return send_from_directory(directory, file_name)


@gn_docs_blueprint.route("/links")
def links():
    file_data = fetch_raw_markdown(file_path="general/links/links.md")
    return render_template(
        "generic_gn_docs.html",
        rendered_markdown=render_markdown_as_html(file_data["content"]),
        file_path=file_data["file_path"],
        file_title=Path(file_data["file_path"]).stem
    )


@gn_docs_blueprint.route("/policies")
def policies():
    file_data = fetch_raw_markdown(file_path="general/policies/policies.md")
    return render_template(
        "generic_gn_docs.html",
        rendered_markdown=render_markdown_as_html(file_data["content"]),
        file_path=file_data["file_path"],
        file_title=Path(file_data["file_path"]).stem
    )


@facilities_blueprint.route("/")
@gn_docs_blueprint.route("/facilities")
def facilities():
    file_data = fetch_raw_markdown(file_path="general/help/facilities.md")
    return render_template("generic_gn_docs.html",
                           rendered_markdown=render_markdown_as_html(
                               file_data["content"]),
                           file_path=file_data["file_path"],
                           file_title=Path(file_data["file_path"]).stem
                           )


@gn_docs_blueprint.route("/blogs/<path:blog_path>")
def display_blog(blog_path):
    return render_template("blogs.html", rendered_markdown=render_markdown(blog_path))


@gn_docs_blueprint.route("/blogs")
def blogs_list():
    blogs = get_blogs()
    return render_template("blogs_list.html", blogs=blogs)


@gn_docs_blueprint.errorhandler(requests.exceptions.HTTPError)
def request_exception_handler(error):
    """Handler for gn-docs blueprint http errors"""
    return render_template(
        "gn_docs_errors.html",
        error_reason=error.response.reason,
        error_msg=error.response.text,
        error_status_code=error.response.status_code,
    )
