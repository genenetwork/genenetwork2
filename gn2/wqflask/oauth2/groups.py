# Copyright (C) 2023 Arun Isaac
# Copyright (C) 2023-2026 Frederick Muriuki Muriithi
# Copyright (C) 2024 Bonface Munyoki

import uuid
import asyncio
import logging
import datetime
from functools import reduce, partial

from pymonad.promise import Promise
from flask import (flash,
                   jsonify,
                   request,
                   url_for,
                   redirect,
                   Response,
                   Blueprint,
                   current_app as app)

from gn_libs.debug import make_peeker

from .checks import require_oauth2
from .ui import render_ui as _render_ui
from .client import oauth2_get, oauth2_post, oauth2_delete
from .request_utils import (
    user_details, handle_error, process_error, handle_success,
    with_flash_error, with_flash_success)

from . import session

logger = logging.getLogger(__name__)
groups = Blueprint("group", __name__)
__pk__ = make_peeker(logger)


def render_ui(template, **kwargs):
    return _render_ui(template, **{"calling_page": "groups", **kwargs})


@groups.route("/", methods=["GET"])
def user_group():
    """Get the user's group."""
    def __render__(*args, **kwargs):
        return render_ui(
            "oauth2/group.html", *args, **{"calling_page": "group", **kwargs})

    def __get_join_requests__(group, users):
        return oauth2_get("auth/group/requests/join/list").either(
            lambda error: __render__(
                group=group, users=users,
                group_join_requests_error=__pk__(
                    "Group join request", process_error(error)),
                calling_page="group"),
            lambda gjr: __render__(
                group=group, users=users,
                group_join_requests=gjr,
                calling_page="group"))
    def __success__(group):
        return oauth2_get(f"auth/group/members/{group['group_id']}").either(
            lambda error: __render__(
                group=group,
                user_error=process_error(error),
                calling_page="group"),
            partial(__get_join_requests__, group))

    def __group_error__(err):
        return __render__(group_error=process_error(err),
                          calling_page="group")

    return oauth2_get("auth/user/group").either(
        __group_error__, __success__)

@groups.route("/list", methods=["GET"])
@require_oauth2
def list_groups():
    """List user groups on the system."""
    return render_ui("oauth2/list-groups.html")

@groups.route("/create", methods=["POST"])
@require_oauth2
def create_group():
    def __setup_group__(response):
        user_dets = session.session_info()["user"]
        group_dets = user_details(fetch_remote=True)
        session.set_user_details({**user_dets, "group": group_dets["group"]})

    resp = oauth2_post("auth/group/create", json=dict(request.form))
    return resp.either(
        handle_error("oauth2.group.join_or_create"),
        handle_success(
            "Created group", "oauth2.user.user_profile",
            response_handlers=[__setup_group__]))

@groups.route("/join-or-create", methods=["GET"])
@require_oauth2
def join_or_create():
    usr_dets = user_details()
    if bool(usr_dets.get("group")):
        flash("You are already a member of a group.", "alert-info")
        return redirect(url_for("oauth2.user.user_profile"))
    def __group_error__(err):
        return render_ui(
            "oauth2/group_join_or_create.html", groups=[],
            groups_error=process_error(err))
    def __group_success__(groups):
        return oauth2_get("auth/user/group/join-request").either(
            __gjr_error__, partial(__gjr_success__, groups=groups))
    def __gjr_error__(err):
        return render_ui(
            "oauth2/group_join_or_create.html", groups=[],
            gjr_error=process_error(err))
    def __gjr_success__(gjr, groups):
        return render_ui(
            "oauth2/group_join_or_create.html", groups=groups,
            group_join_request=gjr)
    return oauth2_get("auth/group/list").either(
        __group_error__, __group_success__)

@groups.route("/<uuid:group_id>/delete", methods=["POST"])
@require_oauth2
def delete_group(group_id):
    """Delete the user's group."""
    def __handle_success__(success):
        flash("Deleted the group successfully.", "alert-success")
        return redirect(url_for("oauth2.group.list_groups"))

    return oauth2_delete(
        f"auth/group/{group_id}/delete",
        json={}
    ).either(
        with_flash_error(redirect(url_for(
            "oauth2.group.view_group",
            group_id=group_id))),
        __handle_success__)

@groups.route("/edit/<uuid:group_id>", methods=["GET", "POST"])
@require_oauth2
def edit_group(group_id):
    """Edit the user's group."""
    return "WOULD EDIT GROUP."

@groups.route("/list-join-requests", methods=["GET"])
@require_oauth2
def list_join_requests() -> Response:
    def __ts_to_dt_str__(timestamp):
        return datetime.datetime.fromtimestamp(timestamp).isoformat()
    def __fail__(error):
        return render_ui(
            "oauth2/join-requests.html", error=process_error(error),
            requests=[])
    def __success__(requests):
        return render_ui(
            "oauth2/join-requests.html", error=False, requests=requests,
            datetime_string=__ts_to_dt_str__)
    return oauth2_get("auth/group/requests/join/list").either(
        __fail__, __success__)

@groups.route("/accept-join-requests", methods=["POST"])
@require_oauth2
def accept_join_request():
    def __fail__(error):
        err=process_error()
        flash("{}", "alert-danger")
        return redirect(url_for("oauth2.group.list_join_requests"))
    def __success__(requests):
        flash("Request was accepted successfully.", "alert-success")
        return redirect(url_for("oauth2.group.list_join_requests"))
    return oauth2_post(
        "auth/group/requests/join/accept",
        json=dict(request.form)).either(
            handle_error("oauth2.group.list_join_requests"),
            __success__)

@groups.route("/reject-join-requests", methods=["POST"])
@require_oauth2
def reject_join_request():
    def __fail__(error):
        err=process_error()
        flash(f"{err['error']}: {err['error_description']}", "alert-danger")
        return redirect(url_for("oauth2.group.list_join_requests"))
    def __success__(requests):
        flash("Request was rejected successfully.", "alert-success")
        return redirect(url_for("oauth2.group.list_join_requests"))
    return oauth2_post(
        "auth/group/requests/join/reject",
        json=dict(request.form)).either(
            handle_error("oauth2.group.list_join_requests"),
            __success__)


def add_delete_privilege_to_role(
        group_role_id: uuid.UUID, direction: str) -> Response:
    """Add/delete a privilege to/from a role depending on `direction`."""
    assert direction in ("ADD", "DELETE")
    def __render__():
        return redirect(url_for(
            "oauth2.group.group_role", group_role_id=group_role_id))

    def __error__(error):
        err = process_error(error)
        flash(f"{err['error']}: {err['error_description']}", "alert-danger")
        return __render__()

    def __success__(success):
        flash(success["description"], "alert-success")
        return __render__()
    try:
        form = request.form
        privilege_id = form.get("privilege_id")
        assert bool(privilege_id), "Privilege to add must be provided"
        uris = {
            "ADD": f"auth/group/role/{group_role_id}/privilege/add",
            "DELETE": f"auth/group/role/{group_role_id}/privilege/delete"
        }
        return oauth2_post(
            uris[direction],
            json={
                "group_role_id": group_role_id,
                "privilege_id": privilege_id
            }).either(__error__, __success__)
    except AssertionError as aerr:
        flash(aerr.args[0], "alert-danger")
        return redirect(url_for(
            "oauth2.group.group_role", group_role_id=group_role_id))

@groups.route("/role/<uuid:group_role_id>/privilege/add", methods=["POST"])
@require_oauth2
def add_privilege_to_role(group_role_id: uuid.UUID):
    """Add a privilege to a group role."""
    return add_delete_privilege_to_role(group_role_id, "ADD")

@groups.route("/role/<uuid:group_role_id>/privilege/delete", methods=["POST"])
@require_oauth2
def delete_privilege_from_role(group_role_id: uuid.UUID):
    """Delete a privilege from a group role."""
    return add_delete_privilege_to_role(group_role_id, "DELETE")


@groups.route("/fetch", methods=["GET", "POST"])
@require_oauth2
def fetch_groups():
    draw = request.args["draw"]
    search = request.args.get("search[value]")
    return jsonify(oauth2_get(
        "auth/group/list",
        json={
            "search": search,
            "start": request.args.get("start") or "0",
            "length": request.args.get("length") or "0"
        }
    ).either(
        lambda err: {
            "draw": draw,
            **process_error(err)
        },
        lambda results: {
            "draw": draw,
            "groups": results["groups"],
            "recordsTotal": results["total-groups"],
            "recordsFiltered": results["total-filtered"]
        }))


def make_unwrapper(key: str):
    """KLUDGE: Unwaps `Either` objects within `Promise` objects.

    The reason this is considered a kludge is the fact that it bridges the
    divide between the way I (frederick) had written the code for sending
    requests to remote services, and the way the `Promise` monad seems to
    work. It is entirely possible that I am missing something, hence the
    kludge."""
    def __unwrap__(eith):
        return eith.either(
            lambda err: {f"{key}_error": process_error(err)},
            lambda res: {key: res})

    return __unwrap__


async def async_fetch_group(group_id: uuid.UUID) -> dict:
    """Fetch a group's details."""

    return await Promise.insert(
        oauth2_get(f"auth/group/{group_id}", json={})
    ).then(
        make_unwrapper("group")
    )


async def async_fetch_group_members(group_id: uuid.UUID) -> dict:
    """Fetch a group's member users from the auth server."""
    return await Promise.insert(
        oauth2_get(f"auth/group/members/{group_id}", json={})
    ).then(
        make_unwrapper("members")
    )


async def async_fetch_group_leaders(group_id: uuid.UUID) -> dict:
    """Fetch a group's leader(s)."""
    return await Promise.insert(
        oauth2_get(f"auth/group/{group_id}/leaders", json={})
    ).then(
        make_unwrapper("group_leaders")
    )


async def async_fetch_group_resources(group_id: uuid.UUID) -> dict:
    return await Promise.insert(
        oauth2_get(f"auth/group/{group_id}/data-resources", json={})
    ).then(
        make_unwrapper("resources")
    )


async def async_fetch_group_details(group_id: uuid.UUID):
    return await asyncio.gather(
        async_fetch_group(group_id),
        async_fetch_group_members(group_id),
        async_fetch_group_leaders(group_id),
        async_fetch_group_resources(group_id))


@groups.route("/view/<uuid:group_id>", methods=["GET"])
@groups.route("/<uuid:group_id>/view", methods=["GET"])
def view_group(group_id: uuid.UUID):
    """View a specific group's details."""
    results = asyncio.run(async_fetch_group_details(group_id))
    group_details = reduce(lambda acc, curr: {**acc, **curr},
                           results,
                           {})
    return render_ui("oauth2/view-group.html", **{
        **group_details,
        "session_user_id": str(session.session_info().get(
            "user", {}).get("user_id", uuid.uuid4())),
        "session_users_group": session.session_info().get(
            "user", {}).get("group", {}) or {},

        # Handle redirections below
        "return_to": "oauth2.group.view_group",
        "group_id": group_id
    })


@groups.route("/<uuid:group_id>/remove-member", methods=["POST"])
def remove_group_member(group_id: uuid.UUID):
    """Remove a group's member."""
    form = request.form
    grp_page = redirect(url_for("oauth2.group.view_group", group_id=group_id))

    return oauth2_post(
        f"auth/group/{group_id}/remove-member",
        json=dict(form)
    ).either(with_flash_error(grp_page), with_flash_success(grp_page))
