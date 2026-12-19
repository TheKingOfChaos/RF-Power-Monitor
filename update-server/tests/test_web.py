"""Tests for the site's web pages, login and HTTP routes (rfupdate.web), against a real
server on a free local port.
Run: python -m unittest discover -s update-server/tests -v
"""

import base64
import gzip
import hashlib
import http.client
import os
import re
import sys
import tempfile
import threading
import time
import unittest
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
from helpers import KEY, SERIAL, FakeDevice, fake_blob, fake_upd, reply_lines  # noqa: E402
from rfupdate import logo, upd, web  # noqa: E402
from rfupdate.store import Store  # noqa: E402
from rfupdate.web import make_server  # noqa: E402

PASSWORD = "correct horse"
CSS_PATH = "/static/bootstrap-5.3.3.min.css"  # versioned, as on the device
REPO = os.path.dirname(os.path.dirname(HERE))


def device_bootstrap_gz():
    """The gzip of Bootstrap the device serves (BOOTSTRAP_CSS_GZ in lib/web_ui/src/bootstrap_css.cpp)."""
    src = open(os.path.join(REPO, "lib", "web_ui", "src", "bootstrap_css.cpp"), encoding="utf-8").read()
    array = re.search(r"BOOTSTRAP_CSS_GZ\[\] = \{(.*?)\};", src, re.S).group(1)
    return bytes(int(h, 16) for h in re.findall(r"0x([0-9a-fA-F]{2})", array))


class WebTest(unittest.TestCase):
    password = PASSWORD
    admin_user = "admin"

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        self.store.set_site_key(KEY)
        self.server = make_server(self.store, "127.0.0.1", 0, self.password, admin_user=self.admin_user)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.store.close()
        self.tmp.cleanup()

    def request(self, method, path, body=None, headers=None, cookie=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = dict(headers or {})
        if cookie:
            h["Cookie"] = "sid=" + cookie
        conn.request(method, path, body=body, headers=h)
        r = conn.getresponse()
        data = r.read()
        result = (r.status, dict((k.lower(), v) for k, v in r.getheaders()), data)
        conn.close()
        return result

    def form(self, path, fields, cookie=None):
        from urllib.parse import urlencode
        return self.request("POST", path, urlencode(fields, doseq=True).encode(),
                            {"Content-Type": "application/x-www-form-urlencoded"}, cookie)

    def login(self):
        status, headers, _ = self.form("/login", {"user": self.admin_user or "admin", "password": self.password})
        self.assertEqual(303, status)
        sid = re.search(r"sid=([^;]+)", headers["set-cookie"]).group(1)
        _, _, page = self.request("GET", "/admin", cookie=sid)
        csrf = re.search(rb'name="csrf" value="([^"]+)"', page).group(1).decode()
        return sid, csrf

    def upload(self, data, sid, csrf, filename="fw.upd"):
        boundary = uuid.uuid4().hex
        body = (("--%s\r\nContent-Disposition: form-data; name=\"csrf\"\r\n\r\n%s\r\n" % (boundary, csrf)).encode()
                + ("--%s\r\nContent-Disposition: form-data; name=\"file\"; filename=\"%s\"\r\n"
                   "Content-Type: application/octet-stream\r\n\r\n" % (boundary, filename)).encode()
                + data + ("\r\n--%s--\r\n" % boundary).encode())
        return self.request("POST", "/admin/upload", body,
                            {"Content-Type": "multipart/form-data; boundary=" + boundary}, sid)

    def checkin(self, dev):
        body, auth, nonce = dev.signed()
        status, _, reply = self.request("POST", "/api/checkin", body,
                                        {"Content-Type": "text/plain", "X-RFPower-Auth": auth})
        return status, reply, nonce

    # --- access ---

    def test_device_list_needs_no_login(self):
        self.checkin(FakeDevice())
        status, _, page = self.request("GET", "/")
        self.assertEqual(200, status)
        self.assertIn(SERIAL.encode(), page)
        self.assertIn(b"10.132.0.58", page)
        self.assertIn(b"online", page)
        self.assertNotIn(b"/admin/upload", page)

    def test_device_list_shows_location_switch_port_and_web_not_ipv6(self):
        dev = FakeDevice().newer(location="Rack 3", lldp="r169, port ge-0/0/9", web="off")
        self.checkin(dev)
        _, _, page = self.request("GET", "/")
        self.assertIn(b"<th>Location</th>", page)
        self.assertIn(b"<th>Switch port</th>", page)
        self.assertIn(b"<td>Rack 3</td>", page)
        self.assertIn(b"<td>r169, port ge-0/0/9</td>", page)
        self.assertIn(b"<td>off</td>", page)
        self.assertNotIn(b"IPv6", page)
        self.assertNotIn(b"2001:db8::5", page)

    def test_device_list_shows_board_revision(self):
        self.checkin(FakeDevice().with_hwrev("1.1"))
        _, _, page = self.request("GET", "/")
        self.assertIn(b"<th>Rev</th>", page)
        self.assertIn(b"<td>1.1</td>", page)

    def test_device_list_shows_detected_rev_2_or_3_in_words(self):
        self.checkin(FakeDevice().with_hwrev("2/3"))
        _, _, page = self.request("GET", "/")
        self.assertIn(b"<td>2 or 3</td>", page)
        self.assertNotIn(b"2/3", page)

    def test_device_list_rev_empty_for_older_firmware(self):
        self.checkin(FakeDevice().newer())
        _, _, page = self.request("GET", "/")
        self.assertIn(b"<th>Rev</th>", page)
        self.assertIn(b"</td><td></td><td>Rack 3</td>", page)  # Rev, between IPv4 and Location

    def test_device_list_escapes_location_and_lldp(self):
        self.checkin(FakeDevice().newer(location="<b>x</b>", lldp="<script>y</script>"))
        _, _, page = self.request("GET", "/")
        self.assertNotIn(b"<b>x</b>", page)
        self.assertNotIn(b"<script>y", page)
        self.assertIn(b"&lt;b&gt;x&lt;/b&gt;", page)

    def test_admin_web_switch_needs_login_and_csrf(self):
        self.checkin(FakeDevice().newer(web="off"))
        status, _, _ = self.form("/admin/web", {"serial": SERIAL, "web": "on"})
        self.assertEqual(403, status)
        sid, _ = self.login()
        status, _, _ = self.form("/admin/web", {"serial": SERIAL, "web": "on", "csrf": "wrong"}, sid)
        self.assertEqual(403, status)
        self.assertIsNone(self.store.web_request(SERIAL))

    def test_admin_web_switch_asks_and_list_shows_it_waiting(self):
        dev = FakeDevice().newer(web="off")
        self.checkin(dev)
        sid, csrf = self.login()
        status, _, page = self.form("/admin/web", {"serial": SERIAL, "web": "on", "csrf": csrf}, sid)
        self.assertEqual(200, status)
        self.assertIn(b"switched on at its next check-in", page)
        _, _, page = self.request("GET", "/")
        self.assertIn(b"off (turning on at the next check-in)", page)
        status, reply, nonce = self.checkin(dev)
        self.assertEqual(["status=ok", "web=on"], reply_lines(reply, nonce=nonce))

    def test_admin_web_switch_refuses_older_firmware_and_bad_value(self):
        self.checkin(FakeDevice())  # 3.4.0: no web field
        sid, csrf = self.login()
        _, _, page = self.request("GET", "/admin", cookie=sid)
        self.assertIn(b"needs firmware 3.7.0", page)
        status, _, page = self.form("/admin/web", {"serial": SERIAL, "web": "on", "csrf": csrf}, sid)
        self.assertEqual(400, status)
        self.assertIn(b"firmware 3.7.0 or later", page)
        status, _, _ = self.form("/admin/web", {"serial": SERIAL, "web": "maybe", "csrf": csrf}, sid)
        self.assertEqual(400, status)

    def test_device_list_escapes_device_fields(self):
        dev = FakeDevice()
        dev.hostname = "<script>alert(1)</script>"
        dev.fail = "3.4.1 refused <b>x</b>"
        self.checkin(dev)
        _, _, page = self.request("GET", "/")
        self.assertNotIn(b"<script>alert", page)
        self.assertIn(b"&lt;script&gt;", page)

    def test_admin_needs_login(self):
        status, headers, _ = self.request("GET", "/admin")
        self.assertEqual(303, status)
        self.assertEqual("/login", headers["location"])
        status, _, _ = self.request("GET", "/admin", cookie="forged")
        self.assertEqual(303, status)

    def test_wrong_password_is_refused(self):
        status, headers, page = self.form("/login", {"user": "admin", "password": "wrong"})
        self.assertEqual(401, status)
        self.assertNotIn("set-cookie", headers)
        self.assertIn(b"Wrong user name or password.", page)

    def test_wrong_user_is_refused(self):
        status, headers, page = self.form("/login", {"user": "root", "password": self.password})
        self.assertEqual(401, status)
        self.assertNotIn("set-cookie", headers)
        self.assertIn(b"Wrong user name or password.", page)

    def test_login_without_user_field_is_refused(self):
        status, headers, _ = self.form("/login", {"password": self.password})
        self.assertEqual(401, status)
        self.assertNotIn("set-cookie", headers)

    def test_wrong_user_counts_toward_the_lock(self):
        for _ in range(5):
            self.assertEqual(401, self.form("/login", {"user": "root", "password": self.password})[0])
        self.assertEqual(429, self.form("/login", {"user": "admin", "password": self.password})[0])

    def test_logout_ends_session(self):
        sid, csrf = self.login()
        self.assertEqual(303, self.form("/logout", {"csrf": csrf}, sid)[0])
        self.assertEqual(303, self.request("GET", "/admin", cookie=sid)[0])

    def test_session_cookie_is_httponly_and_strict(self):
        _, headers, _ = self.form("/login", {"user": "admin", "password": self.password})
        self.assertIn("HttpOnly", headers["set-cookie"])
        self.assertIn("SameSite=Strict", headers["set-cookie"])

    def test_upload_needs_login_and_csrf(self):
        data = fake_upd("3.4.1")
        self.assertEqual(403, self.upload(data, None, "x")[0])
        sid, csrf = self.login()
        self.assertEqual(403, self.upload(data, sid, "wrong")[0])
        self.assertEqual([], self.store.releases())
        self.assertEqual(200, self.upload(data, sid, csrf)[0])
        self.assertEqual(["3.4.1"], [r["version"] for r in self.store.releases()])

    def test_assign_needs_login_and_csrf(self):
        self.checkin(FakeDevice())
        self.store.add_release(fake_upd("3.4.1"), now=0)
        self.assertEqual(403, self.form("/admin/assign", {"serial": SERIAL, "version": "3.4.1", "csrf": "x"})[0])
        sid, csrf = self.login()
        self.assertEqual(403, self.form("/admin/assign", {"serial": SERIAL, "version": "3.4.1", "csrf": "no"}, sid)[0])
        self.assertIsNone(self.store.device_rows(1e12)[0]["update_status"])
        self.assertEqual(200, self.form("/admin/assign", {"serial": SERIAL, "version": "3.4.1", "csrf": csrf}, sid)[0])
        self.assertEqual("waiting", self.store.device_rows(1e10)[0]["update_status"])

    def test_login_rate_limited_after_5_failures(self):
        for _ in range(5):
            self.assertEqual(401, self.form("/login", {"user": "admin", "password": "wrong"})[0])
        status, headers, _ = self.form("/login", {"user": "admin", "password": self.password})
        self.assertEqual(429, status)
        self.assertNotIn("set-cookie", headers)

    def test_upload_errors_are_shown(self):
        sid, csrf = self.login()
        status, _, page = self.upload(fake_upd("3.3.0"), sid, csrf)
        self.assertEqual(400, status)
        self.assertIn(b"older than 3.4.0", page)
        status, _, page = self.upload(b"not a release" * 10, sid, csrf)
        self.assertEqual(400, status)
        self.assertIn(b"not a .upd file", page)

    def test_upload_then_assign_then_checkin_gets_update(self):
        dev = FakeDevice()
        self.checkin(dev)
        sid, csrf = self.login()
        self.assertEqual(200, self.upload(fake_upd("3.4.1"), sid, csrf)[0])
        _, _, admin = self.request("GET", "/admin", cookie=sid)
        self.assertIn(('name="serial" value="%s"' % SERIAL).encode(), admin)
        self.assertIn(b'<option value="3.4.1">', admin)
        self.form("/admin/assign", {"serial": SERIAL, "version": "3.4.1", "csrf": csrf}, sid)
        status, reply, nonce = self.checkin(dev)
        self.assertEqual(200, status)
        self.assertEqual(["status=update", "version=3.4.1", "path=/releases/3.4.1.upd"],
                         reply_lines(reply, nonce=nonce))
        _, _, page = self.request("GET", "/")
        self.assertIn(b"told", page)

    def test_checkin_errors_over_http(self):
        dev = FakeDevice()
        body, auth, _ = dev.signed()
        status, _, reply = self.request("POST", "/api/checkin", body, {"X-RFPower-Auth": "0" * 64})
        self.assertEqual((401, b"status=badauth\n"), (status, reply))
        status, _, _ = self.request("POST", "/api/checkin", b"x" * 2000, {"X-RFPower-Auth": auth})
        self.assertEqual(400, status)
        self.assertEqual(405, self.request("GET", "/api/checkin")[0])

    def test_release_download_serves_exact_bytes(self):
        data = fake_upd("3.4.1", blob_a=fake_blob("3.4.1", 256) + bytes(range(256)) * 10)
        self.store.add_release(data, now=0)
        status, headers, got = self.request("GET", "/releases/3.4.1.upd")
        self.assertEqual(200, status)
        self.assertEqual(data, got)
        self.assertEqual(str(len(data)), headers["content-length"])
        self.assertEqual(404, self.request("GET", "/releases/3.4.9.upd")[0])
        self.assertEqual(404, self.request("GET", "/releases/..%2Frfupdate.db")[0])
        self.assertEqual(404, self.request("GET", "/releases/../rfupdate.db")[0])

    def test_upload_over_max_is_413(self):
        sid, csrf = self.login()
        status, _, _ = self.request("POST", "/admin/upload", b"",
                                    {"Content-Type": "multipart/form-data; boundary=x",
                                     "Content-Length": str(upd.MAX_UPLOAD + 70000)}, sid)
        self.assertEqual(413, status)

    def test_key_page_shows_new_key_once(self):
        self.store.set_site_key(None)
        sid, csrf = self.login()
        _, _, admin = self.request("GET", "/admin", cookie=sid)
        self.assertIn(b"Shared key: not set", admin)
        status, _, page = self.form("/admin/key/new", {"csrf": csrf}, sid)
        self.assertEqual(200, status)
        key = self.store.site_key().hex().encode()
        self.assertIn(key, page)
        _, _, admin = self.request("GET", "/admin", cookie=sid)
        self.assertNotIn(key, admin)
        self.assertIn(b"Shared key: set", admin)
        self.assertEqual(403, self.form("/admin/key/new", {"csrf": "x"}, sid)[0])

    def test_second_server_on_same_port_fails_to_start(self):
        # On Windows SO_REUSEADDR would let a second process (an old copy with another key)
        # bind the same port and answer some of the devices' check-ins
        with self.assertRaises(OSError):
            other = make_server(self.store, "127.0.0.1", self.port, self.password)
            other.server_close()

    def test_assign_message_counts_only_known_devices(self):
        self.checkin(FakeDevice())
        self.store.add_release(fake_upd("3.4.1"), now=0)
        sid, csrf = self.login()
        status, _, page = self.form("/admin/assign", {"serial": [SERIAL, "UNKNOWN0000000000"], "version": "3.4.1",
                                                      "csrf": csrf}, sid)
        self.assertEqual(200, status)
        self.assertIn(b"1 device(s) get 3.4.1", page)

    def test_silent_client_is_disconnected(self):
        # A client that connects and sends nothing must not hold a thread for ever
        quick = make_server(self.store, "127.0.0.1", 0, self.password, request_timeout=1)
        t = threading.Thread(target=quick.serve_forever, daemon=True)
        t.start()
        try:
            import socket
            s = socket.create_connection(("127.0.0.1", quick.server_address[1]), timeout=5)
            start = time.time()
            self.assertEqual(b"", s.recv(100))  # closed by the server
            self.assertLess(time.time() - start, 4)
            s.close()
        finally:
            quick.shutdown()
            quick.server_close()

    def test_header_shows_the_logo(self):
        for path in ("/", "/login"):
            _, _, page = self.request("GET", path)
            self.assertIn(b"<svg", page, path)
            self.assertIn(logo.PATH[:30].encode(), page, path)
            self.assertIn(b'<link rel="icon" type="image/svg+xml" href="/favicon.svg">', page, path)

    def test_favicon_is_served_without_login(self):
        status, headers, data = self.request("GET", "/favicon.svg")
        self.assertEqual(200, status)
        self.assertEqual("image/svg+xml", headers["content-type"])
        self.assertIn(logo.PATH.encode(), data)
        self.assertIn(b"img-src 'self'", self.request("GET", "/")[1]["content-security-policy"].encode())

    def test_logo_is_the_device_logo(self):
        # The site's copy must stay the firmware's logo (lib/web_ui/include/logo_svg.h)
        header = open(os.path.join(os.path.dirname(os.path.dirname(HERE)), "lib", "web_ui", "include",
                                   "logo_svg.h"), encoding="utf-8").read()
        path_block = re.search(r"#define LOGO_PATH(.*?)\n\n", header.replace("\r\n", "\n"), re.S).group(1)
        self.assertEqual("".join(re.findall(r'"([^"]*)"', path_block)), logo.PATH)
        self.assertEqual(re.search(r'#define LOGO_COLOR "([^"]+)"', header).group(1), logo.COLOR)
        self.assertEqual(re.search(r'#define LOGO_VIEWBOX "([^"]+)"', header).group(1), logo.VIEWBOX)

    def test_bootstrap_file_is_the_device_copy_and_official_5_3_3(self):
        gz = open(os.path.join(os.path.dirname(HERE), "rfupdate", "static", "bootstrap.min.css.gz"), "rb").read()
        self.assertEqual(device_bootstrap_gz(), gz)
        css = gzip.decompress(gz)
        self.assertEqual("sha384-" + base64.b64encode(hashlib.sha384(css).digest()).decode(), web.BOOTSTRAP_SRI)

    def test_bootstrap_served_gzip_when_accepted(self):
        status, headers, data = self.request("GET", CSS_PATH, headers={"Accept-Encoding": "gzip, br"})
        self.assertEqual(200, status)
        self.assertEqual("text/css; charset=utf-8", headers["content-type"])
        self.assertEqual("gzip", headers["content-encoding"])
        self.assertIn("immutable", headers["cache-control"])
        self.assertTrue(gzip.decompress(data).startswith(b"@charset"))

    def test_bootstrap_served_plain_without_gzip(self):
        status, headers, data = self.request("GET", CSS_PATH)
        self.assertEqual(200, status)
        self.assertNotIn("content-encoding", headers)
        self.assertTrue(data.startswith(b"@charset"))

    def test_bootstrap_head_has_no_body(self):
        status, headers, data = self.request("HEAD", CSS_PATH)
        self.assertEqual((200, b""), (status, data))
        self.assertEqual("text/css; charset=utf-8", headers["content-type"])

    # --- the device's look ---

    def test_pages_use_the_device_frame(self):
        sid, _ = self.login()
        for path, cookie in (("/", None), ("/login", None), ("/admin", sid)):
            page = self.request("GET", path, cookie=cookie)[2]
            self.assertIn(b'<link rel="stylesheet" href="/static/bootstrap-5.3.3.min.css">', page, path)
            self.assertIn(b"navbar navbar-dark bg-dark", page, path)
            self.assertIn(b"background:#f3f5f8", page, path)
            self.assertIn(b"RF-Power-Monitor updates", page, path)
            self.assertIsNone(re.search(rb'(src|href|action)="(https?:)?//', page), path)
            self.assertNotIn(b"<script", page, path)

    def test_csp_allows_own_stylesheet_only(self):
        csp = self.request("GET", "/")[1]["content-security-policy"]
        self.assertIn("style-src 'self' 'unsafe-inline'", csp)
        self.assertIn("default-src 'none'", csp)

    def test_csp_allows_bootstraps_data_images(self):
        # Bootstrap draws the checkbox tick and the select arrow as data: SVG images (as on the device)
        csp = self.request("GET", "/")[1]["content-security-policy"]
        self.assertIn("img-src 'self' data:", csp)

    def test_login_page_matches_the_device(self):
        page = self.request("GET", "/login")[2]
        self.assertIn(b'name="user" value="admin"', page)
        self.assertIn(b'autocomplete="username"', page)
        self.assertIn(b'autocomplete="current-password"', page)
        self.assertIn(b"btn btn-primary w-100", page)
        self.assertIn(b"card shadow-sm", page)

    def test_online_and_offline_are_badges(self):
        self.checkin(FakeDevice())
        page = self.request("GET", "/")[2]
        self.assertIn(b'<span class="badge text-bg-success">online</span>', page)
        self.store._db.execute("UPDATE devices SET last_seen = last_seen - 7200")
        self.store._db.commit()
        page = self.request("GET", "/")[2]
        self.assertIn(b'<span class="badge text-bg-danger">offline</span>', page)

    def test_admin_sections_are_cards(self):
        page = self.request("GET", "/admin", cookie=self.login()[0])[2]
        for title in (b"Releases", b"Update devices", b"Web interface", b"Shared key"):
            self.assertRegex(page, rb'card-header[^>]*>' + title)

    def test_messages_are_alerts(self):
        page = self.form("/login", {"user": "admin", "password": "wrong"})[2]
        self.assertRegex(page, rb'class="alert alert-danger"[^>]*>Wrong user name or password\.')
        self.store.add_release(fake_upd("3.4.1"), now=0)
        sid, csrf = self.login()
        page = self.form("/admin/release/delete", {"version": "3.4.1", "csrf": csrf}, sid)[2]
        self.assertRegex(page, rb'class="alert alert-success"[^>]*>Release 3\.4\.1 deleted\.')

    def test_device_fields_are_escaped_in_badges_and_cards(self):
        self.checkin(FakeDevice().newer(location="<b>x</b>", lldp="<i>y</i>"))
        sid, _ = self.login()
        for path, cookie in (("/", None), ("/admin", sid)):
            page = self.request("GET", path, cookie=cookie)[2]
            self.assertNotIn(b"<b>x</b>", page, path)
            self.assertNotIn(b"<i>y</i>", page, path)

    def test_bootstrap_path_is_the_devices_versioned_path(self):
        header = open(os.path.join(REPO, "lib", "web_ui", "include", "bootstrap_css.h"), encoding="utf-8").read()
        version = re.search(r'#define BOOTSTRAP_VERSION "([^"]+)"', header).group(1)
        self.assertEqual("/static/bootstrap-%s.min.css" % version, web.BOOTSTRAP_PATH)
        self.assertEqual(404, self.request("GET", "/bootstrap.min.css")[0])

    def test_bootstrap_not_gzip_when_gzip_refused(self):
        for accept in ("gzip;q=0", "gzip; q=0.0, identity", "br, deflate", "*;q=0", "x-gzip-not"):
            status, headers, data = self.request("GET", CSS_PATH, headers={"Accept-Encoding": accept})
            self.assertNotIn("content-encoding", headers, accept)
            self.assertTrue(data.startswith(b"@charset"), accept)

    def test_bootstrap_gzip_for_wildcard_and_q_weights(self):
        for accept in ("*", "gzip;q=0.5", "deflate, GZIP;q=1.0"):
            _, headers, _ = self.request("GET", CSS_PATH, headers={"Accept-Encoding": accept})
            self.assertEqual("gzip", headers.get("content-encoding"), accept)

    def test_bootstrap_has_nosniff(self):
        self.assertEqual("nosniff", self.request("GET", CSS_PATH)[1]["x-content-type-options"])

    def test_head_works_wherever_get_does(self):
        for path in ("/", "/login", "/favicon.svg"):
            status, headers, data = self.request("HEAD", path)
            self.assertEqual((200, b""), (status, data), path)
        status, headers, _ = self.request("HEAD", "/")
        self.assertIn("default-src 'none'", headers["content-security-policy"])
        self.assertEqual("/login", self.request("HEAD", "/admin")[1]["location"])  # still needs a login
        self.assertEqual(404, self.request("HEAD", "/nothing")[0])

    def test_hostname_and_quotes_escaped_in_attributes(self):
        dev = FakeDevice().newer(location='x" onmouseover="alert(1)', lldp="<i>y</i>")
        dev.hostname = 'h"><b>z'
        self.checkin(dev)
        sid, _ = self.login()
        for path, cookie in (("/", None), ("/admin", sid)):
            page = self.request("GET", path, cookie=cookie)[2]
            self.assertNotIn(b'h"><b>z', page, path)
            self.assertNotIn(b'" onmouseover="', page, path)
        page = self.request("GET", "/admin", cookie=sid)[2]
        self.assertIn(b'aria-label="Update h&quot;&gt;&lt;b&gt;z"', page)

    def test_delete_release(self):
        self.store.add_release(fake_upd("3.4.1"), now=0)
        sid, csrf = self.login()
        self.assertEqual(200, self.form("/admin/release/delete", {"version": "3.4.1", "csrf": csrf}, sid)[0])
        self.assertEqual([], self.store.releases())


class NoPasswordTest(WebTest):
    """Without RFUPDATE_ADMIN_PASSWORD nobody can log in; the device list still works."""
    password = None

    def test_no_login_without_admin_password_env(self):
        status, headers, page = self.form("/login", {"password": ""})
        self.assertEqual(403, status)
        self.assertNotIn("set-cookie", headers)
        self.assertIn(b"RFUPDATE_ADMIN_PASSWORD", self.request("GET", "/login")[2])
        self.assertEqual(200, self.request("GET", "/")[0])


class CustomUserTest(WebTest):
    """RFUPDATE_ADMIN_USER sets the user name; admin is then not accepted."""
    admin_user = "ops"

    def test_custom_user_logs_in_and_admin_does_not(self):
        self.assertEqual(401, self.form("/login", {"user": "admin", "password": self.password})[0])
        self.assertEqual(303, self.form("/login", {"user": "ops", "password": self.password})[0])


    def test_login_page_does_not_prefill_or_reveal_a_custom_user(self):
        page = self.request("GET", "/login")[2]
        self.assertIn(b'name="user" value=""', page)
        self.assertNotIn(b"ops", page)


class EmptyUserTest(WebTest):
    """An empty RFUPDATE_ADMIN_USER means admin, never an empty user name."""
    admin_user = ""

    def test_empty_user_setting_means_admin(self):
        self.assertEqual(401, self.form("/login", {"user": "", "password": self.password})[0])
        self.assertEqual(303, self.form("/login", {"user": "admin", "password": self.password})[0])


class BlankUserTest(WebTest):
    """A user setting of only spaces means admin too; spaces around a name are dropped."""
    admin_user = "   "

    def test_blank_user_setting_means_admin(self):
        self.assertEqual(401, self.form("/login", {"user": "   ", "password": self.password})[0])
        self.assertEqual(303, self.form("/login", {"user": "admin", "password": self.password})[0])


class PaddedUserTest(WebTest):
    admin_user = " ops "

    def test_spaces_around_the_user_setting_are_dropped(self):
        self.assertEqual(303, self.form("/login", {"user": "ops", "password": self.password})[0])


# The inherited tests need a login; NoPasswordTest runs only its own
for _name in [n for n in dir(WebTest) if n.startswith("test_")]:
    if _name not in ("test_device_list_needs_no_login", "test_device_list_escapes_device_fields",
                     "test_admin_needs_login", "test_checkin_errors_over_http",
                     "test_bootstrap_served_gzip_when_accepted", "test_bootstrap_served_plain_without_gzip"):
        setattr(NoPasswordTest, _name, None)
    setattr(CustomUserTest, _name, None)
    setattr(EmptyUserTest, _name, None)
    setattr(BlankUserTest, _name, None)
    setattr(PaddedUserTest, _name, None)


if __name__ == "__main__":
    unittest.main()
