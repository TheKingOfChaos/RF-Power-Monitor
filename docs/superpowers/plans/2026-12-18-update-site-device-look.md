# Update site: device look, user name and password — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The update site serves the device's Bootstrap 5.3.3 stylesheet, renders every page with the device's markup, and logs in with a user name and a password.

**Architecture:** All in `update-server/rfupdate/web.py` (pages, routes, `Site`), plus a static gzip of Bootstrap next to it and the user name passed in from `__main__.py`. Python standard library only.

**Tech Stack:** Python 3.12 stdlib (`http.server`, `gzip`, `hashlib`, `hmac`), unittest, Docker.

**Spec:** `docs/superpowers/specs/2026-12-18-update-site-device-look-design.md`

## Global Constraints

- Bootstrap **5.3.3** `bootstrap.min.css`, SRI `sha384-QWTKZyjpPEjISv5WaRU9OFeRpok6YctnYmDr5pNlyT2bRjXh0JMhjY6hW+ALEwIH`, byte-identical gzip to the device's `BOOTSTRAP_CSS_GZ` in `lib/web_ui/src/bootstrap_css.cpp`.
- No internet at run time: no CDN, no external URL in any page. No JavaScript.
- CSRF, `sid` cookie (`HttpOnly; SameSite=Strict`), 5 failures a minute lock and the CSP stay; CSP gains only `style-src 'self' 'unsafe-inline'`.
- One account: `RFUPDATE_ADMIN_USER` (default `admin`) and `RFUPDATE_ADMIN_PASSWORD`. Wrong-login text: `Wrong user name or password.`
- Page background `#f3f5f8`, container max width 1200 px, `navbar navbar-dark bg-dark mb-4`, brand text `RF-Power-Monitor updates`.
- Routes, form field names, page texts and behaviour otherwise unchanged. Stdlib only; tests run with `python -m unittest discover -s update-server/tests -v`.
- Every commit ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

- A login with the right password but no `user` field (an old bookmark or script): refused (401) and counted, not logged in.
- `RFUPDATE_ADMIN_USER` set to an empty string: falls back to `admin`, does not make an empty user name valid.
- A browser that sends no `Accept-Encoding: gzip` (or a proxy): still gets readable CSS (decompressed), never gzip bytes as `text/css`.
- Device fields with HTML in them inside the new badge and card markup: still escaped.
- The `/bootstrap.min.css` route without a login and with `HEAD`: served (the login page needs it before anyone is logged in).

---

### Task 1: Serve the device's Bootstrap stylesheet

**Files:**
- Create: `update-server/rfupdate/static/bootstrap.min.css.gz` (bytes of the device's `BOOTSTRAP_CSS_GZ`, extracted once from `lib/web_ui/src/bootstrap_css.cpp`)
- Modify: `update-server/rfupdate/web.py` (`do_GET`, `send`, new constants)
- Test: `update-server/tests/test_web.py`

**Interfaces:**
- Produces: `BOOTSTRAP_PATH = "/bootstrap.min.css"` and `BOOTSTRAP_SRI` in `web.py`; route `GET/HEAD /bootstrap.min.css` (no login). `send()` grows a `cache` parameter (default `"no-store"`).

- [ ] **Step 1: Write the failing tests** (in `WebTest`; helper `device_bootstrap_gz()` parses the `0x..` bytes of `BOOTSTRAP_CSS_GZ` from `lib/web_ui/src/bootstrap_css.cpp`, as `test_logo_is_the_device_logo` reads `logo_svg.h`)

```python
def test_bootstrap_file_is_the_device_copy_and_official_5_3_3(self):
    gz = open(os.path.join(os.path.dirname(HERE), "rfupdate", "static", "bootstrap.min.css.gz"), "rb").read()
    self.assertEqual(device_bootstrap_gz(), gz)
    css = gzip.decompress(gz)
    self.assertEqual("sha384-" + base64.b64encode(hashlib.sha384(css).digest()).decode(), web.BOOTSTRAP_SRI)

def test_bootstrap_served_gzip_when_accepted(self):
    status, headers, data = self.request("GET", "/bootstrap.min.css", headers={"Accept-Encoding": "gzip, br"})
    self.assertEqual(200, status)
    self.assertEqual("text/css; charset=utf-8", headers["content-type"])
    self.assertEqual("gzip", headers["content-encoding"])
    self.assertIn("immutable", headers["cache-control"])
    self.assertTrue(gzip.decompress(data).startswith(b"@charset"))

def test_bootstrap_served_plain_without_gzip(self):
    status, headers, data = self.request("GET", "/bootstrap.min.css")
    self.assertEqual(200, status)
    self.assertNotIn("content-encoding", headers)
    self.assertTrue(data.startswith(b"@charset"))

def test_bootstrap_head_has_no_body(self):
    status, headers, data = self.request("HEAD", "/bootstrap.min.css")
    self.assertEqual((200, b""), (status, data))
```

Add `test_bootstrap_served_gzip_when_accepted` and `test_bootstrap_served_plain_without_gzip` to the names `NoPasswordTest` keeps (bottom of the file): the stylesheet needs no login.

- [ ] **Step 2: Run to verify they fail**

Run: `python -m unittest discover -s update-server/tests -p test_web.py -v -k bootstrap`
Expected: FAIL/ERROR (file missing, 404).

- [ ] **Step 3: Extract the file and add the route**

Write the `.gz` with a one-off Python snippet (not committed) that reads the hex bytes from `bootstrap_css.cpp`. In `web.py`: load the bytes once at import (`os.path.join(os.path.dirname(__file__), "static", "bootstrap.min.css.gz")`) and their decompressed form; `do_GET` serves `BOOTSTRAP_PATH` with `Content-Encoding: gzip` when `"gzip"` is in the request's `Accept-Encoding`, else the plain bytes; `Cache-Control: public, max-age=31536000, immutable`. Add `do_HEAD = do_GET` only if `send()` already skips the body for HEAD (it does: `self.command != "HEAD"`).

- [ ] **Step 4: Run to verify they pass**

Run: `python -m unittest discover -s update-server/tests -v`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add update-server/rfupdate/static/bootstrap.min.css.gz update-server/rfupdate/web.py update-server/tests/test_web.py
git commit -m "Update site: serve the device's Bootstrap 5.3.3 stylesheet"
```

### Task 2: User name and password

**Files:**
- Modify: `update-server/rfupdate/web.py` (`Site.__init__`, `Site.password_ok` → `credentials_ok`, `login`, `make_server`)
- Modify: `update-server/rfupdate/__main__.py`, `update-server/compose.yml`, `update-server/README.md`
- Test: `update-server/tests/test_web.py`

**Interfaces:**
- Produces: `DEFAULT_ADMIN_USER = "admin"`; `Site(store, admin_password, admin_user=DEFAULT_ADMIN_USER, clock=time.time)`; `Site.credentials_ok(ip: str, user: str, password: str) -> bool` (both compared with `hmac.compare_digest`, always both, failure counted once); `make_server(store, host, port, admin_password, clock=time.time, verbose=False, request_timeout=30, admin_user=DEFAULT_ADMIN_USER)`. An empty or `None` `admin_user` means `DEFAULT_ADMIN_USER`.

- [ ] **Step 1: Write the failing tests**

`WebTest.login()` posts `{"user": "admin", "password": self.password}`; `test_session_cookie_is_httponly_and_strict` and `test_login_rate_limited_after_5_failures` post the user too. New tests:

```python
def test_wrong_user_is_refused_and_counted(self):
    status, headers, page = self.form("/login", {"user": "root", "password": self.password})
    self.assertEqual(401, status)
    self.assertNotIn("set-cookie", headers)
    self.assertIn(b"Wrong user name or password.", page)

def test_login_without_user_field_is_refused(self):
    self.assertEqual(401, self.form("/login", {"password": self.password})[0])

def test_wrong_user_counts_toward_the_lock(self):
    for _ in range(5):
        self.form("/login", {"user": "root", "password": self.password})
    self.assertEqual(429, self.form("/login", {"user": "admin", "password": self.password})[0])

class CustomUserTest(WebTest):  # runs only its own test (same pattern as NoPasswordTest)
    admin_user = "ops"
    def test_custom_user_logs_in_and_admin_does_not(self): ...  # "ops" 303, "admin" 401

class EmptyUserTest(WebTest):
    admin_user = ""
    def test_empty_user_setting_means_admin(self): ...  # "admin" 303, "" 401
```

`setUp` passes `admin_user=getattr(self, "admin_user", "admin")` to `make_server`. `test_wrong_password_is_refused` asserts the new text.

- [ ] **Step 2: Run to verify they fail**

Run: `python -m unittest discover -s update-server/tests -p test_web.py -v`
Expected: the new tests FAIL (user ignored today); a user-less login still succeeds.

- [ ] **Step 3: Implement**

`credentials_ok` as in Interfaces; `login()` reads `user` and `password` from the form, message `Wrong user name or password.` (429 text: `Too many wrong logins. Wait a minute.`). `__main__.py` reads `RFUPDATE_ADMIN_USER` and its docstring names it. `compose.yml` comment and `README.md` (Admin section, the override example, the local run line) show `RFUPDATE_ADMIN_USER: "admin"` as optional.

- [ ] **Step 4: Run to verify they pass**

Run: `python -m unittest discover -s update-server/tests -v`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add update-server/rfupdate/web.py update-server/rfupdate/__main__.py update-server/compose.yml update-server/README.md update-server/tests/test_web.py
git commit -m "Update site: log in with user name and password (RFUPDATE_ADMIN_USER, default admin)"
```

### Task 3: Device markup on every page

**Files:**
- Modify: `update-server/rfupdate/web.py` (`STYLE` → the one inline rule, `page`, `devices_page`, `login_page`, `admin_page`, the `/admin/key/new` extra)
- Modify: `update-server/README.md` (one line: the site looks like the device's web page), `CHANGELOG.md` (Unreleased → Changed: the site's look and the user name; no firmware change), spec status → `implemented`
- Test: `update-server/tests/test_web.py`

**Interfaces:**
- Consumes: `BOOTSTRAP_PATH` (Task 1).
- Produces: helpers in `web.py`, builder's choice of names, e.g. `card(title, body) -> str`, `alert(text, error) -> str`, `badge(text, style) -> str`; `page()` keeps its signature.

- [ ] **Step 1: Write the failing tests**

```python
def test_pages_use_the_device_frame(self):
    sid, csrf = self.login()
    for path, cookie in (("/", None), ("/login", None), ("/admin", sid)):
        page = self.request("GET", path, cookie=cookie)[2]
        self.assertIn(b'<link rel="stylesheet" href="/bootstrap.min.css">', page, path)
        self.assertIn(b'navbar navbar-dark bg-dark', page, path)
        self.assertIn(b'background:#f3f5f8', page, path)
        self.assertIsNone(re.search(rb'(src|href)="(https?:)?//', page), path)

def test_csp_allows_own_stylesheet_only(self):
    csp = self.request("GET", "/")[1]["content-security-policy"]
    self.assertIn("style-src 'self' 'unsafe-inline'", csp)
    self.assertIn("default-src 'none'", csp)

def test_login_page_matches_the_device(self):
    page = self.request("GET", "/login")[2]
    self.assertIn(b'name="user" value="admin"', page)
    self.assertIn(b'autocomplete="current-password"', page)
    self.assertIn(b'btn btn-primary w-100', page)

def test_online_and_offline_are_badges(self):
    ...  # one device checked in now, one 20 min ago: "text-bg-success">online and "text-bg-danger">offline

def test_admin_sections_are_cards(self):
    page = self.request("GET", "/admin", cookie=self.login()[0])[2]
    for title in (b"Releases", b"Update devices", b"Web interface", b"Shared key"):
        self.assertRegex(page, rb'card-header[^>]*>' + title)

def test_messages_are_alerts(self):
    ...  # wrong login -> alert alert-danger; delete a release -> alert alert-success
```

Existing tests that assert old markup (`class="ok"`, `<h2>`, `msg err`) change to assert the text or the new class; keep every behaviour assertion.

- [ ] **Step 2: Run to verify they fail**

Run: `python -m unittest discover -s update-server/tests -p test_web.py -v`
Expected: the new tests FAIL.

- [ ] **Step 3: Implement**

Mirror `lib/web_ui/src/web_app.cpp` `pageStart`/`navEnd`/`loginPage`/`cardStart`/`message`: navbar with `logo.svg(44, 28)` and brand `RF-Power-Monitor updates`, nav buttons `btn btn-outline-light btn-sm`; `<main class="container pb-5">`; tables `table table-sm mb-0` inside `table-responsive` in a card; online/offline badges; Delete `btn btn-outline-danger btn-sm`, Turn on/off `btn btn-outline-secondary btn-sm`, card main actions `btn btn-primary`; `form-control`/`form-select`; notes `small text-secondary`; new key in `alert alert-warning` with `<code>`. Login card exactly as the device's (`col-sm-9 col-md-6 col-lg-4`, `logo.svg(160, 101, "RF logo")`, `h1 class="h4 mb-3"`), without the device's serial-menu hint. CSP in `send()`: add `style-src 'self' 'unsafe-inline'`.

- [ ] **Step 4: Run all site tests and look at the pages**

Run: `python -m unittest discover -s update-server/tests -v` — all pass.
Then run the site locally (`RFUPDATE_ADMIN_PASSWORD=x python -m rfupdate --port 8075 --data <tmp>` from `update-server/`) and take screenshots of `/`, `/login`, `/admin` (headless browser) next to the device's login page; fix anything that does not look like the device.

- [ ] **Step 5: Commit**

```bash
git add update-server/ CHANGELOG.md docs/superpowers/specs/2026-12-18-update-site-device-look-design.md
git commit -m "Update site: the device's look on every page"
```

### Task 4: Deploy to the running site

- [ ] **Step 1:** `docker compose up -d --build` in `update-server/` (container `rfupdate`, data volume kept; never `down -v`).
- [ ] **Step 2:** From WSL: `curl -s -o /dev/null -w '%{http_code}' http://10.132.0.135:8074/bootstrap.min.css` → `200`; `/login` contains `name="user"`.
- [ ] **Step 3:** The rev 2's next check-in still says `ok` (status screen, within 5 minutes).
