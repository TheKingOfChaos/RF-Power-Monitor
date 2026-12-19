"""The update site over HTTP: the device list (no login), the admin page (login),
release downloads and the device check-in API.

Routes:
  GET  /                      devices, online/offline and update status (no login)
  GET  /login, POST /login    user and password (RFUPDATE_ADMIN_USER, default admin; RFUPDATE_ADMIN_PASSWORD);
                              5 failures a minute lock logins
  POST /logout
  GET  /admin                 releases, upload, assign, shared key
  POST /admin/upload          multipart form, field "file" (a .upd)
  POST /admin/assign          fields "serial" (repeated) and "version"
  POST /admin/release/delete  field "version"
  POST /admin/key/new         a new shared key, shown once
  POST /admin/web             fields "serial" and "web" (on/off): switch at the next check-in
  GET  /releases/<v>.upd      a release file (no login: the device checks the signature)
  POST /api/checkin           device check-in (api.py)
Every admin POST needs the session cookie and the session's CSRF token.
"""

import gzip
import hmac
import html
import os
import secrets
import socket
import threading
import time
from email.parser import BytesParser
from email.policy import HTTP
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote

from . import api, logo, protocol, upd

SESSION_S = 12 * 3600
LOGIN_FAILURES_MAX = 5
LOGIN_WINDOW_S = 60
DEFAULT_ADMIN_USER = "admin"
FORM_MAX = 64 * 1024
UPLOAD_MAX = upd.MAX_UPLOAD + 64 * 1024  # the file plus the multipart framing

# Bootstrap 5.3.3, the same gzip the device serves (lib/web_ui/src/bootstrap_css.cpp, from
# scripts/embed_bootstrap.py); tests/test_web.py checks it against the device and this hash
BOOTSTRAP_VERSION = "5.3.3"
# Versioned as on the device (BOOTSTRAP_CSS_PATH), so the year-long immutable cache can
# never hold an old copy: a new version gets a new path
BOOTSTRAP_PATH = "/static/bootstrap-%s.min.css" % BOOTSTRAP_VERSION
BOOTSTRAP_SRI = "sha384-QWTKZyjpPEjISv5WaRU9OFeRpok6YctnYmDr5pNlyT2bRjXh0JMhjY6hW+ALEwIH"
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "bootstrap.min.css.gz"), "rb") as _f:
    BOOTSTRAP_GZ = _f.read()
BOOTSTRAP_CSS = gzip.decompress(BOOTSTRAP_GZ)

# The device's page frame (lib/web_ui/src/web_app.cpp pageStart): its one inline rule, with
# the site's wider container for the 9-column device list
STYLE = "body{background:#f3f5f8}.container{max-width:1200px}"


def accepts_gzip(header):
    """True when an Accept-Encoding header allows gzip: "gzip" or "*" with a q-value above 0
    (RFC 9110 12.5.3; an explicit gzip entry wins over "*")."""
    star = None
    for item in (header or "").split(","):
        coding, _, params = item.strip().partition(";")
        coding = coding.strip().lower()
        q = 1.0
        for param in params.split(";"):
            name, _, value = param.strip().partition("=")
            if name.strip().lower() == "q":
                try:
                    q = float(value)
                except ValueError:
                    q = 0.0
        if coding == "gzip":
            return q > 0
        if coding == "*":
            star = q > 0
    return bool(star)


def card(title, body, extra_class=""):
    """A card with a header, as the device's cardStart (title is trusted text)."""
    return ('<div class="card shadow-sm %s"><div class="card-header fw-semibold">%s</div>'
            '<div class="card-body">%s</div></div>' % (extra_class, title, body))


def alert(text, error):
    """A message box, as the device's message(): text is escaped."""
    return '<div class="alert alert-%s" role="alert">%s</div>' % ("danger" if error else "success", esc(text))


def badge(text, style):
    """A coloured badge (style: success, danger, secondary), as the device's badgeRow."""
    return '<span class="badge text-bg-%s">%s</span>' % (style, esc(text))


def table(head, rows):
    """A small table in a card, wide ones scroll on a phone; head and rows are markup."""
    return ('<div class="table-responsive"><table class="table table-sm align-middle mb-0"><thead><tr>%s</tr>'
            '</thead><tbody>%s</tbody></table></div>' % (head, rows))


def note(text):
    """Small grey explanation under a form or table (trusted text)."""
    return '<p class="small text-secondary mt-2 mb-0">%s</p>' % text


def csrf_field(csrf):
    return '<input type="hidden" name="csrf" value="%s">' % esc(csrf)


def esc(value):
    return html.escape("" if value is None else str(value), quote=True)


def web_text(d):
    """A device's web interface state for the pages, escaped: "on", "off", with a request
    still waiting for the next check-in, or "" from firmware that does not report it."""
    if d["web"] is None:
        return ""
    if d["web_wanted"] and d["web_wanted"] != d["web"]:
        return "%s (turning %s at the next check-in)" % (esc(d["web"]), esc(d["web_wanted"]))
    return esc(d["web"])


def rev_text(d):
    """A device's board revision for the pages, escaped: the code it reports ("1.1", "2", "3"),
    "2 or 3" for "2/3" (nothing stored, GP29 tells only that), or "" from firmware before 3.10.0."""
    if d["hwrev"] is None:
        return ""
    return "2 or 3" if d["hwrev"] == "2/3" else esc(d["hwrev"])


def ago(seconds):
    seconds = max(0, int(seconds))
    if seconds < 90:
        return "%d s ago" % seconds
    if seconds < 5400:
        return "%d min ago" % (seconds // 60)
    if seconds < 172800:
        return "%d h ago" % (seconds // 3600)
    return "%d days ago" % (seconds // 86400)


class Site:
    """State shared by the request handlers: store, sessions, login throttle."""

    def __init__(self, store, admin_password, admin_user=DEFAULT_ADMIN_USER, clock=time.time):
        self.store = store
        self.admin_password = admin_password
        # Spaces around it are dropped; empty or only spaces means the default, never an empty name
        self.admin_user = (admin_user or "").strip() or DEFAULT_ADMIN_USER
        self.clock = clock
        self.sessions = {}  # sid -> (csrf, expires)
        self.failures = {}  # client ip -> [failure times]
        self._lock = threading.Lock()  # requests run in threads

    def new_session(self):
        sid, csrf = secrets.token_hex(32), secrets.token_hex(32)
        with self._lock:
            self.sessions[sid] = (csrf, self.clock() + SESSION_S)
        return sid

    def session(self, sid):
        """The CSRF token of a live session, else None."""
        with self._lock:
            s = self.sessions.get(sid or "")
            if s is None or s[1] < self.clock():
                self.sessions.pop(sid or "", None)
                return None
            return s[0]

    def end_session(self, sid):
        with self._lock:
            self.sessions.pop(sid or "", None)

    def locked(self, ip):
        now = self.clock()
        with self._lock:
            recent = [t for t in self.failures.get(ip, []) if now - t < LOGIN_WINDOW_S]
            self.failures[ip] = recent
            return len(recent) >= LOGIN_FAILURES_MAX

    def credentials_ok(self, ip, user, password):
        """True for the admin user name and password; a wrong login counts once toward the lock.
        Both are always compared, so the time taken does not tell which one was wrong."""
        user_ok = hmac.compare_digest(user.encode(), self.admin_user.encode())
        password_ok = bool(self.admin_password) and hmac.compare_digest(password.encode(),
                                                                       (self.admin_password or "").encode())
        ok = user_ok and password_ok
        if not ok:
            with self._lock:
                self.failures.setdefault(ip, []).append(self.clock())
        return ok


class Handler(BaseHTTPRequestHandler):
    server_version = "rfupdate"
    protocol_version = "HTTP/1.1"

    def setup(self):
        # A client that stops sending (or never starts) is dropped instead of holding a thread
        self.timeout = self.server.request_timeout
        super().setup()

    @property
    def site(self) -> Site:
        return self.server.site

    def log_message(self, fmt, *args):  # quiet unless asked for (--verbose)
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    # --- helpers ---

    def send(self, status, body, ctype="text/html; charset=utf-8", headers=None, cache="no-store"):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        if ctype.startswith("text/html"):
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'self' 'unsafe-inline'; "
                                                        "img-src 'self' data:; form-action 'self'; frame-ancestors 'none'")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def redirect(self, location, headers=None):
        h = {"Location": location}
        h.update(headers or {})
        self.send(303, "", headers=h)

    def cookie_sid(self):
        for part in (self.headers.get("Cookie") or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == "sid":
                return value
        return None

    def read_body(self, limit):
        """The request body, or None (and an error sent) when it is too large."""
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > limit:
            self.send(413, "Too large")
            self.close_connection = True
            return None
        return self.rfile.read(length)

    def page(self, title, content, status=200, logged_in=False, csrf=None):
        """A page in the device's frame: dark top bar with the logo, light grey page, Bootstrap."""
        button = "btn btn-outline-light btn-sm"
        if logged_in:
            nav = ('<a class="%s" href="/">Devices</a><form method="post" action="/logout" class="m-0">%s'
                   '<button class="%s" type="submit">Log out</button></form>' % (button, csrf_field(csrf), button))
        else:
            nav = '<a class="%s" href="/admin">Admin</a>' % button
        body = ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
                'content="width=device-width,initial-scale=1"><title>%s</title>'
                '<link rel="icon" type="image/svg+xml" href="/favicon.svg">'
                '<link rel="stylesheet" href="%s"><style>%s</style></head><body>'
                '<nav class="navbar navbar-dark bg-dark mb-4"><div class="container">'
                '<span class="navbar-brand fw-semibold d-flex align-items-center">%s'
                '<span class="ms-2">RF-Power-Monitor updates</span></span>'
                '<div class="d-flex align-items-center gap-2">%s</div></div></nav>'
                '<main class="container pb-5">%s</main></body></html>'
                % (esc(title), BOOTSTRAP_PATH, STYLE, logo.svg(44, 28), nav, content))
        self.send(status, body)

    # --- routes ---

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/":
            return self.devices_page()
        if path == "/login":
            return self.login_page()
        if path == "/admin":
            return self.admin_page()
        if path == "/favicon.svg":
            return self.send(200, logo.favicon(), "image/svg+xml")
        if path == BOOTSTRAP_PATH:
            return self.stylesheet()
        if path.startswith("/releases/") and path.endswith(".upd"):
            return self.release_file(unquote(path[len("/releases/"):-4]))
        if path in ("/api/checkin", "/logout") or path.startswith("/admin/"):
            return self.send(405, "Use POST", "text/plain")
        self.send(404, "Not found", "text/plain")

    # HEAD answers as GET, headers only: send() leaves the body out
    do_HEAD = do_GET

    def stylesheet(self):
        """Bootstrap, gzip-compressed when the browser accepts it; it never changes at this path."""
        gz = accepts_gzip(self.headers.get("Accept-Encoding"))
        self.send(200, BOOTSTRAP_GZ if gz else BOOTSTRAP_CSS, "text/css; charset=utf-8",
                  {"Content-Encoding": "gzip", "Vary": "Accept-Encoding"} if gz else {"Vary": "Accept-Encoding"},
                  cache="public, max-age=31536000, immutable")

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/checkin":
            return self.checkin()
        if path == "/login":
            return self.login()
        if path == "/admin/upload":
            return self.upload()
        if path in ("/logout", "/admin/assign", "/admin/release/delete", "/admin/key/new", "/admin/web"):
            return self.admin_form(path)
        self.send(404, "Not found", "text/plain")

    def checkin(self):
        body = self.read_body(protocol.BODY_MAX * 4)
        if body is None:
            return
        if len(body) > protocol.BODY_MAX:
            return self.send(*api.BAD, ctype="text/plain")
        status, reply = api.handle_checkin(self.site.store, body, self.headers.get("X-RFPower-Auth"),
                                           self.site.clock())
        self.send(status, reply, "text/plain")

    def devices_page(self):
        now = self.site.clock()
        rows = []
        for d in self.site.store.device_rows(now):
            state = badge("online", "success") if d["online"] else badge("offline", "danger")
            fw = "%s (slot %s%s)" % (esc(d["version"]), esc(d["slot"]), ", on trial" if d["trial"] else "")
            upd_text = ""
            if d["update_status"]:
                upd_text = "%s: %s" % (esc(d["update_version"]), esc(d["update_status"]))
                if d["update_detail"]:
                    upd_text += " (%s)" % esc(d["update_detail"])
            rows.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
                        '<td>%s <span class="text-secondary">%s</span></td><td>%s</td></tr>'
                        % (esc(d["hostname"]), esc(d["serial"]), esc(d["ipv4"]), rev_text(d), esc(d["location"]),
                           esc(d["lldp"]), web_text(d), fw, state, ago(now - d["last_seen"]), upd_text))
        body = (table("<th>Hostname</th><th>Serial</th><th>IPv4</th><th>Rev</th><th>Location</th><th>Switch port</th>"
                      "<th>Web</th><th>Firmware</th><th>Last check-in</th><th>Update</th>", "".join(rows))
                if rows else '<p class="mb-0">No device has checked in yet.</p>')
        self.page("Devices", card("Devices", body) +
                  note("Devices check in every 5 minutes and are offline after 15 minutes without one. Location, "
                       "switch port and web come from firmware 3.7.0 and later, the board revision (Rev) from "
                       "3.10.0 and later; older firmware checks in every 30 minutes (offline after 65)."))

    def login_page(self, message="", status=200):
        """The device's login card: logo, Log in, User and Password."""
        default_user = self.site.admin_user == DEFAULT_ADMIN_USER
        if not self.site.admin_password:
            form = ('<div class="alert alert-danger mb-0" role="alert">Logins are off: set RFUPDATE_ADMIN_PASSWORD '
                    'for the container (compose.override.yml) and restart it.</div>')
        else:
            form = ('<form method="post" action="/login">'
                    '<div class="mb-3"><label class="form-label" for="f-user">User</label>'
                    '<input class="form-control" type="text" id="f-user" name="user" value="%s" maxlength="64" '
                    'autocomplete="username"%s></div>'
                    '<div class="mb-3"><label class="form-label" for="f-password">Password</label>'
                    '<input class="form-control" type="password" id="f-password" name="password" maxlength="256" '
                    '%sautocomplete="current-password"></div>'
                    '<button class="btn btn-primary w-100" type="submit">Log in</button></form>'
                    # The default user is filled in, as on the device; another name is not shown to
                    # whoever opens the page, so the user field gets the focus instead
                    % (("admin", "", "autofocus ") if default_user else ("", " autofocus", "")))
        content = ('<div class="row justify-content-center"><div class="col-sm-9 col-md-6 col-lg-4">'
                   '<div class="card shadow-sm"><div class="card-body p-4">'
                   '<div class="text-center mb-3">%s</div><h1 class="h4 mb-3">Log in</h1>%s%s'
                   '</div></div></div></div>'
                   % (logo.svg(160, 101, "RF logo"), alert(message, True) if message else "", form))
        self.page("Log in", content, status)

    def login(self):
        body = self.read_body(FORM_MAX)
        if body is None:
            return
        ip = self.client_address[0]
        if not self.site.admin_password:
            return self.login_page(status=403)
        if self.site.locked(ip):
            return self.login_page("Too many wrong logins. Wait a minute.", 429)
        fields = parse_qs(body.decode("utf-8", "replace"), keep_blank_values=True)
        user = fields.get("user", [""])[0]
        password = fields.get("password", [""])[0]
        if not self.site.credentials_ok(ip, user, password):
            return self.login_page("Wrong user name or password.", 401)
        sid = self.site.new_session()
        self.redirect("/admin", {"Set-Cookie": "sid=%s; Path=/; HttpOnly; SameSite=Strict" % sid})

    def admin_page(self, message="", error=False, status=200, extra=""):
        sid = self.cookie_sid()
        csrf = self.site.session(sid)
        if csrf is None:
            return self.redirect("/login")
        store = self.site.store
        now = self.site.clock()
        releases = store.releases()
        rel_rows = "".join(
            '<tr><td>%s</td><td>%d bytes</td><td>%s</td><td class="text-end"><form method="post" '
            'action="/admin/release/delete" class="m-0">%s<input type="hidden" name="version" value="%s">'
            '<button class="btn btn-outline-danger btn-sm" type="submit">Delete</button></form></td></tr>'
            % (esc(r["version"]), r["size"], ago(now - r["uploaded"]), csrf_field(csrf), esc(r["version"]))
            for r in releases)
        options = "".join('<option value="%s">%s</option>' % (esc(r["version"]), esc(r["version"])) for r in releases)
        devices = store.device_rows(now)
        dev_rows = "".join(
            '<tr><td><input class="form-check-input" type="checkbox" name="serial" value="%s" '
            'aria-label="Update %s"></td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
            % (esc(d["serial"]), esc(d["hostname"]), esc(d["hostname"]), esc(d["serial"]), esc(d["version"]),
               badge("online", "success") if d["online"] else badge("offline", "danger"),
               esc("%s: %s" % (d["update_version"], d["update_status"])) if d["update_status"] else "")
            for d in devices)
        web_rows = "".join(
            '<tr><td>%s</td><td>%s</td><td>%s</td><td class="text-end">%s</td></tr>'
            % (esc(d["hostname"]), esc(d["serial"]), web_text(d) or "needs firmware 3.7.0",
               "" if d["web"] is None else
               '<form method="post" action="/admin/web" class="m-0 d-inline-flex gap-1">%s<input type="hidden" '
               'name="serial" value="%s"><button class="btn btn-outline-secondary btn-sm" name="web" value="on">'
               'Turn on</button><button class="btn btn-outline-secondary btn-sm" name="web" value="off">Turn off'
               '</button></form>' % (csrf_field(csrf), esc(d["serial"])))
            for d in devices)
        key_state = "set" if store.site_key() else "not set"
        releases_card = card("Releases", (
            '<form method="post" action="/admin/upload" enctype="multipart/form-data" class="d-flex gap-2 mb-2">%s'
            '<input class="form-control" type="file" name="file" accept=".upd" aria-label="Release file">'
            '<button class="btn btn-primary" type="submit">Upload</button></form>'
            '%s' % (csrf_field(csrf), note("A signed .upd from tools/fw_release.py, version %s or newer."
                                         % esc(upd.MIN_VERSION)))
            + ('<div class="mt-3">%s</div>' % table("<th>Version</th><th>Size</th><th>Uploaded</th><th></th>",
                                                   rel_rows) if releases else "")), "mb-4")
        assign_card = card("Update devices", (
            '<form method="post" action="/admin/assign">%s%s<div class="d-flex gap-2 align-items-center mt-3">'
            '<label class="form-label mb-0" for="f-version">Release</label>'
            '<select class="form-select w-auto" id="f-version" name="version">%s</select>'
            '<button class="btn btn-primary" type="submit">Update ticked devices</button></div>%s</form>'
            % (csrf_field(csrf), table("<th></th><th>Hostname</th><th>Serial</th><th>Firmware</th><th>State</th>"
                                       "<th>Update</th>", dev_rows), options,
               note("Ticked devices download it at their next check-in (within 5 minutes; firmware before 3.7.0: "
                    "30 minutes)."))), "mb-4")
        web_card = card("Web interface", table("<th>Hostname</th><th>Serial</th><th>Web</th><th></th>", web_rows) +
                        note("The device switches its web page on or off at its next check-in (within 5 minutes), "
                             "as serial menu option 8 does. Someone at the device can still change it afterwards."),
                        "mb-4")
        key_card = card("Shared key", (
            '<p>Shared key: %s</p><form method="post" action="/admin/key/new" class="m-0">%s'
            '<button class="btn btn-outline-danger" type="submit">Generate new key</button></form>%s'
            % (key_state, csrf_field(csrf),
               note("Every device needs the key (serial menu option 10 or its Firmware page). A new key stops "
                    "check-ins from devices that still have the old one."))), "mb-4")
        content = ((alert(message, error) if message else "") + extra +
                   releases_card + assign_card + web_card + key_card)
        self.page("Admin", content, status, logged_in=True, csrf=csrf)

    def form_session(self, fields):
        """The CSRF token when the session cookie and the form's csrf field match, else None (403 sent)."""
        csrf = self.site.session(self.cookie_sid())
        sent = (fields.get("csrf") or [""])[0]
        if csrf is None or not hmac.compare_digest(sent.encode(), csrf.encode()):
            self.send(403, "Not logged in, or the form is out of date. Reload the page.", "text/plain")
            return None
        return csrf

    def admin_form(self, path):
        body = self.read_body(FORM_MAX)
        if body is None:
            return
        fields = parse_qs(body.decode("utf-8", "replace"))
        if self.form_session(fields) is None:
            return
        store, now = self.site.store, self.site.clock()
        if path == "/logout":
            self.site.end_session(self.cookie_sid())
            return self.redirect("/", {"Set-Cookie": "sid=; Path=/; Max-Age=0; HttpOnly; SameSite=Strict"})
        if path == "/admin/key/new":
            key = store.new_site_key()
            extra = ('<div class="alert alert-warning" role="alert"><p class="mb-1">New shared key (shown only '
                     'now; enter it on every device):</p><code class="fs-6 text-break">%s</code></div>' % key.hex())
            return self.admin_page("A new key was generated.", extra=extra)
        if path == "/admin/web":
            serial = (fields.get("serial") or [""])[0]
            web = (fields.get("web") or [""])[0]
            if web not in ("on", "off"):
                return self.admin_page("Choose on or off.", error=True, status=400)
            if store.set_web_wanted([serial], web == "on") == 0:
                return self.admin_page("That device does not report its web interface (firmware 3.7.0 or later "
                                       "does).", error=True, status=400)
            return self.admin_page("The web interface of %s is switched %s at its next check-in, if it is not "
                                   "already." % (serial, web))
        version = (fields.get("version") or [""])[0]
        try:
            if path == "/admin/assign":
                serials = fields.get("serial") or []
                if not serials:
                    raise ValueError("Tick at least one device.")
                count = store.assign(serials, version, now)
                return self.admin_page("%d device(s) get %s at their next check-in." % (count, version))
            store.delete_release(version)
            return self.admin_page("Release %s deleted." % version)
        except ValueError as e:
            return self.admin_page(str(e), error=True, status=400)

    def upload(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if length < 0 or length > UPLOAD_MAX:
            self.close_connection = True
            return self.send(413, "The file is larger than a release can be.", "text/plain")
        if self.site.session(self.cookie_sid()) is None:
            self.close_connection = True
            return self.send(403, "Not logged in.", "text/plain")
        body = self.rfile.read(length)
        ctype = self.headers.get("Content-Type") or ""
        msg = BytesParser(policy=HTTP).parsebytes(b"Content-Type: " + ctype.encode("latin-1") + b"\r\n\r\n" + body)
        fields, data = {}, None
        if msg.is_multipart():
            for part in msg.iter_parts():
                name = part.get_param("name", header="content-disposition")
                if name == "file":
                    data = part.get_payload(decode=True)
                elif name:
                    fields[name] = [part.get_content().strip()]
        if self.form_session(fields) is None:
            return
        if not data:
            return self.admin_page("Choose a .upd file.", error=True, status=400)
        try:
            version = self.site.store.add_release(data, self.site.clock())
        except ValueError as e:
            return self.admin_page(str(e), error=True, status=400)
        self.admin_page("Release %s uploaded." % version)

    def release_file(self, version):
        path = self.site.store.release_path(version)
        if path is None:
            return self.send(404, "Not found", "text/plain")
        with open(path, "rb") as f:
            data = f.read()
        self.send(200, data, "application/octet-stream")


class SiteServer(ThreadingHTTPServer):
    """The port is ours alone: on Windows SO_REUSEADDR (http.server's default) would let a
    second process, e.g. an old copy with another key, bind it too and answer check-ins."""

    allow_reuse_address = os.name != "nt"

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def make_server(store, host, port, admin_password, clock=time.time, verbose=False, request_timeout=30,
                admin_user=DEFAULT_ADMIN_USER):
    """A threading HTTP server for the site (call serve_forever()).
    request_timeout: seconds a connection may wait for the client's next bytes.
    admin_user: the login's user name (empty or None: DEFAULT_ADMIN_USER)."""
    server = SiteServer((host, port), Handler)
    server.daemon_threads = True
    server.request_timeout = request_timeout
    server.site = Site(store, admin_password, admin_user, clock)
    server.verbose = verbose
    return server
