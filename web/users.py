"""Who the visitor is: the guest seat, the beta claim, and account settings.

_seat_guest must run after flask-oidc's before_request so its g.oidc_user wins;
create_app keeps that order by initing extensions before any blueprint.
"""
import hmac
import io
import json
import os
import re
import secrets
import zipfile
from html import escape
from uuid import uuid4

from urllib.parse import unquote, urlsplit

from flask import Blueprint, g, redirect, request, session, url_for

import util
from models import (MAX_SETTING_LEN, SITE_THEMES, URL_UNSAFE_NAME_CHARS, USER_SETTINGS,
                    AccountLink, SavedSeedParams, User)
from util import param_true, param_val
from web.plando import export_files_for
from web.presets import export_doc_for
from web.responses import json_resp, make_resp, text_resp, zip_download

bp = Blueprint("users", __name__)


class _GuestUser(object):
    """The shape User.get reads off g.oidc_user, for a visitor we invented."""
    logged_in = True

    def __init__(self, sub):
        self.unique_id = sub
        self.name = "Guest-%s" % sub[-6:]
        self.email = "%s@guests.invalid" % sub


@bp.before_app_request
def _seat_guest():
    # util.GUEST_USERS is read live: tests flip it per case
    if not util.guest_seats():
        return
    # a cross-site read never keeps our cookie, so its seat would be a new user every request
    origin = request.headers.get("Origin")
    if origin and urlsplit(origin).netloc != request.host:
        return
    sub = session.get("guest_sub")
    if not sub:
        sub = "guest-%s" % uuid4().hex[:12]
        session["guest_sub"] = sub
        session.permanent = True  # outlives the tab: rejoining keeps your games
    g.oidc_user = _GuestUser(sub)


@bp.route('/beta/claim/<secret>')
def beta_claim(secret):
    """Seat this browser on the shared testing account; same latches as the guest seat."""
    want = os.getenv("GUEST_CLAIM_SECRET")
    if not (want and util.guest_seats()):
        return text_resp("Nothing here", 404)
    if not hmac.compare_digest(secret, want):
        return text_resp("Nothing here", 404)
    session["guest_sub"] = os.getenv("OIDC_USER_ID", "123454321234543212345")
    session.permanent = True
    return redirect("/")


def _zip_safe(name):
    return re.sub(r"[^A-Za-z0-9._-]", "_", name or "") or "unnamed"


@bp.route('/user/export')
def user_export():
    """Everything this user made, in one zip: a guest account is only a cookie."""
    if not util.guest_seats():
        return text_resp("Nothing here", 404)
    user = User.get()
    if not user:
        return text_resp("log in to export your things", 401)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("presets.json", json.dumps(export_doc_for(user), indent=2))
        for name, files in export_files_for(user).items():
            for filename, body in files.items():
                zf.writestr("plandos/%s/%s" % (_zip_safe(name), filename), body)
    return zip_download(buf.getvalue(), "orirando-%s.zip" % _zip_safe(user.name))


# Anyone holding the link gets the account, so the page has to say so.
LINK_HTML = """<html><head><title>Account link</title></head><body>
<h5>Account link</h5>
<p>Open this on your other browser or device within %s minutes and it will be
signed in as <b>%s</b>. It works <b>once</b>, and whoever opens it first gets
in &mdash; send it to yourself, not to a channel.</p>
<textarea id="link" readonly rows="3" style="width:100%%;font-family:monospace">%s</textarea>
<p><button type="button" id="copyLink">Copy to clipboard</button></p>
<a href="/">Back to the generator</a>
<script>
document.getElementById("copyLink").onclick = function() {
    var box = document.getElementById("link");
    box.select();
    navigator.clipboard.writeText(box.value).then(
        function() { document.getElementById("copyLink").textContent = "Copied"; },
        function() { document.getElementById("copyLink").textContent = "Press ctrl+c"; });
};
</script></body></html>"""


@bp.route('/user/link/new')
def user_link_new():
    """Mint a one-shot URL that seats another browser on this account."""
    if not util.guest_seats():
        return text_resp("Nothing here", 404)
    sub = session.get("guest_sub")
    if not sub:
        return text_resp("no guest session to share", 401)
    user = User.get()
    nonce = secrets.token_urlsafe(32)
    AccountLink.mint(sub, nonce)
    # request.host in dev, the canonical name in front of Cloudflare: _external
    # would read the scheme off a proxied request, where it is http
    host = util.CANONICAL_HOST or request.host
    scheme = "https" if util.CANONICAL_HOST else request.scheme
    url = "%s://%s%s" % (scheme, host, url_for("users.user_link_claim", nonce=nonce))
    minutes = int(AccountLink.TTL.total_seconds() // 60)
    return make_resp(LINK_HTML % (minutes, escape(user.name if user else "this account"),
                                  escape(url)))


@bp.route('/user/link/<nonce>')
def user_link_claim(nonce):
    """First browser through the door becomes the creator's account."""
    if not util.guest_seats():
        return text_resp("Nothing here", 404)
    sub = AccountLink.claim(nonce)
    if not sub:
        return text_resp("That link is spent, expired, or was never real.", 404)
    session["guest_sub"] = sub
    session.permanent = True
    return redirect("/")


@bp.route('/user/settings')
def user_get_settings():
    res = {"themes": list(SITE_THEMES), "badChars": URL_UNSAFE_NAME_CHARS}
    user = User.get()
    if user:
        res["name"] = user.name
        res["teamname"] = user.teamname or "%s's team" % user.name
        res["theme"] = user.site_theme()
        res["verbose"] = user.verbose
        # names only: the default-preset dropdown picks one, it does not load one
        res["presets"] = sorted((s.name or "" for s in
                                 SavedSeedParams.query(SavedSeedParams.owner_key == user.key)),
                                key=lambda n: n.lower())
        res.update({k: user.setting(k) for k in USER_SETTINGS})
    return json_resp(res)


@bp.route('/user/settings/name-free')
def user_name_free():
    name = param_val("name") or ""
    return json_resp({"name": name, "free": User.name_available(name, User.get())})


@bp.route('/user/settings/update', methods=['POST'])
def user_set_settings():
    user = User.get()
    if not user:
        return text_resp("You are not logged in!", 401)
    changed = []
    name = request.form.get("name")
    if name and name != user.name:
        if not user.rename(name):
            return text_resp("Name '%s' is taken or has a forbidden character" % name, 409)
        changed.append("display name")
    teamname = request.form.get("teamname")
    if teamname and teamname != user.teamname:
        user.teamname = teamname
        changed.append("team name")
    theme = request.form.get("theme")
    if theme is not None and theme != user.site_theme():
        user.set_theme(theme)
        changed.append("theme")
    if "verbose" in request.form:
        want = request.form["verbose"].strip().lower() not in ("0", "false", "no", "off", "")
        if want != user.verbose:
            user.verbose = want
            changed.append("spoiler detail")
    for key, spec in USER_SETTINGS.items():
        if key in request.form:
            raw = request.form[key].strip()
            # a setting's type is its default's type
            want = (raw.lower() not in ("0", "false", "no", "off", "")
                    if isinstance(spec["default"], bool) else raw[:MAX_SETTING_LEN])
            if want != user.setting(key):
                user.set_setting(key, want)
                changed.append(spec["label"])
    if changed:
        user.put()
    return json_resp({"changed": changed, "name": user.name, "theme": user.site_theme()})


def _same_site_path(target):
    """target when it is a path on this site, else "/"."""
    if (not target or not target.startswith("/") or target.startswith("//")
            or any(c == "\\" or c < " " for c in target)):
        return "/"
    return target


@bp.before_app_request
def _drop_offsite_next():
    if request.endpoint not in ("oidc_auth.login", "oidc_auth.logout"):
        return
    # flask-oidc takes //host and https:///host for paths on this site
    target = request.args.get("next")
    if target and not target.startswith(request.url_root) and _same_site_path(target) != target:
        return redirect(request.path)


@bp.route('/theme/toggle')
def user_toggle_darkmode():
    target_url = _same_site_path(unquote(param_val("redir") or ""))
    user = User.get()
    if user:
        # the page sends the state it's switching to: with nothing stored it
        # may be showing the browser's preference, which we can't see
        want = param_true("dark") if param_val("dark") is not None else user.site_theme() != "dark"
        user.set_theme("dark" if want else "light")
        user.put()
    return redirect(target_url)
