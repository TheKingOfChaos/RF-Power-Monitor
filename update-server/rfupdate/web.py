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
BOOTSTRAP_PATH = "/bootstrap.min.css"
BOOTSTRAP_SRI = "sha384-QWTKZyjpPEjISv5WaRU9OFeRpok6YctnYmDr5pNlyT2bRjXh0JMhjY6hW+ALEwIH"
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "static", "bootstrap.min.css.gz"), "rb") as _f:
    BOOTSTRAP_GZ = _f.read()
BOOTSTRAP_CSS = gzip.decompress(BOOTSTRAP_GZ)

STYLE = """
body{font-family:system-ui,sans-serif;margin:0;background:#f5f6f8;color:#1d2330}
header{background:#1d2330;color:#fff;padding:12px 20px;display:flex;gap:16px;align-items:center}
.brand{display:flex;gap:10px;align-items:center}.login-logo{text-align:center;margin:8px 0 4px}
header a,header button{color:#fff;margin-left:auto;background:none;border:1px solid #fff6;border-radius:4px;
padding:4px 10px;text-decoration:none;font-size:14px;cursor:pointer}
main{padding:20px;max-width:1200px;margin:auto}
table{border-collapse:collapse;width:100%;background:#fff;font-size:14px}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid #e3e6eb;vertical-align:top}
.ok{color:#18794e;font-weight:600}.off{color:#b42318;font-weight:600}
.box{background:#fff;padding:16px;margin:16px 0;border:1px solid #e3e6eb;border-radius:6px}
.msg{padding:10px;border-radius:4px;margin:12px 0}.err{background:#fde8e8}.good{background:#e6f4ea}
code{font-size:15px;word-break:break-all}input,select,button{font-size:14px;margin:4px 0}
"""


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
        self.admin_user = admin_user or DEFAULT_ADMIN_USER  # empty means the default, never an empty name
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
        if ctype.startswith("text/html"):
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; "
                                                        "img-src 'self'; form-action 'self'; frame-ancestors 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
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
        nav = ""
        if logged_in:
            nav = ('<a href="/">Devices</a><form method="post" action="/logout" style="margin:0">'
                   '<input type="hidden" name="csrf" value="%s"><button>Log out</button></form>' % esc(csrf))
        else:
            nav = '<a href="/admin">Admin</a>'
        body = ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" '
                'content="width=device-width,initial-scale=1"><title>%s</title>'
                '<link rel="icon" type="image/svg+xml" href="/favicon.svg"><style>%s</style></head><body>'
                '<header><span class="brand">%s<strong>RF-Power-Monitor updates</strong></span>%s</header>'
                '<main>%s</main></body></html>'
                % (esc(title), STYLE, logo.svg(44, 28), nav, content))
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

    def do_HEAD(self):
        """Headers only (send() leaves the body out for HEAD); only the stylesheet answers it."""
        if self.path.split("?", 1)[0] == BOOTSTRAP_PATH:
            return self.stylesheet()
        self.send(405, "", "text/plain")

    def stylesheet(self):
        """Bootstrap, gzip-compressed when the browser accepts it; it never changes at this path."""
        gz = "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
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
            state = '<span class="ok">online</span>' if d["online"] else '<span class="off">offline</span>'
            fw = "%s (slot %s%s)" % (esc(d["version"]), esc(d["slot"]), ", on trial" if d["trial"] else "")
            upd_text = ""
            if d["update_status"]:
                upd_text = "%s: %s" % (esc(d["update_version"]), esc(d["update_status"]))
                if d["update_detail"]:
                    upd_text += " (%s)" % esc(d["update_detail"])
            rows.append("<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td>"
                        "<td>%s<br>%s</td><td>%s</td></tr>"
                        % (esc(d["hostname"]), esc(d["serial"]), esc(d["ipv4"]), esc(d["location"]),
                           esc(d["lldp"]), web_text(d), fw, state, ago(now - d["last_seen"]), upd_text))
        table = ("<table><tr><th>Hostname</th><th>Serial</th><th>IPv4</th><th>Location</th><th>Switch port</th>"
                 "<th>Web</th><th>Firmware</th><th>Last check-in</th><th>Update</th></tr>%s</table>"
                 % "".join(rows)) if rows else "<p>No device has checked in yet.</p>"
        self.page("Devices", "<h2>Devices</h2>" + table +
                  '<p style="font-size:13px;color:#667">Devices check in every 5 minutes and are offline after 15 '
                  'minutes without one. Location, switch port and web come from firmware 3.7.0 and later; older '
                  'firmware checks in every 30 minutes (offline after 65).</p>')

    def login_page(self, message="", status=200):
        if not self.site.admin_password:
            content = ('<div class="msg err">Logins are off: set RFUPDATE_ADMIN_PASSWORD for the container '
                       '(compose.override.yml) and restart it.</div>')
        else:
            content = ('<div class="box"><form method="post" action="/login"><label>Admin password<br>'
                       '<input type="password" name="password" autofocus></label><br><button>Log in</button>'
                       '</form></div>')
        if message:
            content = '<div class="msg err">%s</div>' % esc(message) + content
        self.page("Log in", '<div class="login-logo">%s</div><h2>Log in</h2>' % logo.svg(160, 101, "RF logo")
                  + content, status)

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
            '<tr><td>%s</td><td>%d bytes</td><td>%s</td><td><form method="post" action="/admin/release/delete" '
            'style="margin:0"><input type="hidden" name="csrf" value="%s"><input type="hidden" name="version" '
            'value="%s"><button>Delete</button></form></td></tr>'
            % (esc(r["version"]), r["size"], ago(now - r["uploaded"]), esc(csrf), esc(r["version"]))
            for r in releases)
        options = "".join('<option value="%s">%s</option>' % (esc(r["version"]), esc(r["version"])) for r in releases)
        dev_rows = "".join(
            '<tr><td><input type="checkbox" name="serial" value="%s"></td><td>%s</td><td>%s</td><td>%s</td>'
            '<td>%s</td><td>%s</td></tr>'
            % (esc(d["serial"]), esc(d["hostname"]), esc(d["serial"]), esc(d["version"]),
               "online" if d["online"] else "offline",
               esc("%s: %s" % (d["update_version"], d["update_status"])) if d["update_status"] else "")
            for d in store.device_rows(now))
        web_rows = "".join(
            '<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>'
            % (esc(d["hostname"]), esc(d["serial"]), web_text(d) or "needs firmware 3.7.0",
               "" if d["web"] is None else
               '<form method="post" action="/admin/web" style="margin:0"><input type="hidden" name="csrf" '
               'value="%s"><input type="hidden" name="serial" value="%s"><button name="web" value="on">Turn on'
               '</button> <button name="web" value="off">Turn off</button></form>' % (esc(csrf), esc(d["serial"])))
            for d in store.device_rows(now))
        msg = ('<div class="msg %s">%s</div>' % ("err" if error else "good", esc(message))) if message else ""
        key_state = "set" if store.site_key() else "not set"
        content = (
            msg + extra +
            '<h2>Releases</h2><div class="box"><form method="post" action="/admin/upload" '
            'enctype="multipart/form-data"><input type="hidden" name="csrf" value="%s">'
            '<input type="file" name="file" accept=".upd"> <button>Upload</button></form>'
            '<p style="font-size:13px">A signed .upd from tools/fw_release.py, version %s or newer.</p>'
            '<table><tr><th>Version</th><th>Size</th><th>Uploaded</th><th></th></tr>%s</table></div>'
            '<h2>Update devices</h2><div class="box"><form method="post" action="/admin/assign">'
            '<input type="hidden" name="csrf" value="%s"><table><tr><th></th><th>Hostname</th><th>Serial</th>'
            '<th>Firmware</th><th>State</th><th>Update</th></tr>%s</table><p>Release <select name="version">%s'
            '</select> <button>Update ticked devices</button></p><p style="font-size:13px">Ticked devices '
            'download it at their next check-in (within 5 minutes; firmware before 3.7.0: 30 minutes).</p>'
            '</form></div>'
            '<h2>Web interface</h2><div class="box"><table><tr><th>Hostname</th><th>Serial</th><th>Web</th>'
            '<th></th></tr>%s</table><p style="font-size:13px">The device switches its web page on or off at its '
            'next check-in (within 5 minutes), as serial menu option 8 does. Someone at the device can still '
            'change it afterwards.</p></div>'
            '<h2>Shared key</h2><div class="box"><p>Shared key: %s</p><form method="post" action="/admin/key/new">'
            '<input type="hidden" name="csrf" value="%s"><button>Generate new key</button></form>'
            '<p style="font-size:13px">Every device needs the key (serial menu option 10 or its Firmware page). '
            'A new key stops check-ins from devices that still have the old one.</p></div>'
            % (esc(csrf), upd.MIN_VERSION, rel_rows, esc(csrf), dev_rows, options, web_rows, key_state, esc(csrf)))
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
            extra = ('<div class="box"><p>New shared key (shown only now; enter it on every device):</p>'
                     '<p><code>%s</code></p></div>' % key.hex())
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
