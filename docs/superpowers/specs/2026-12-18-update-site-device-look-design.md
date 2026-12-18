# Update site: the device's look, user name and password

Date: 2026-12-18. Status: implemented.

## Intent

The update site (`update-server/`) should look and feel like the device's own web
page, and its login should ask for a user name and a password as the device's
does. This prepares the site for a later "festival login", which is not defined
yet and is not part of this change.

## Goals

- Every page of the site (device list, login, admin, the messages) uses the
  device's look: Bootstrap 5.3.3, dark top bar with the RF logo, light grey
  background (`#f3f5f8`), cards with a header, small tables, coloured badges,
  alerts for messages, Bootstrap form fields and buttons.
- The login page matches the device's: centred card, large RF logo, "Log in",
  fields **User** and **Password**, full-width blue button.
- Logging in checks a user name and a password.

## Non-goals

- The festival login itself (SSO, user lists, roles). Not known yet.
- More than one user account.
- Changes to the check-in API, the store, release handling or the device firmware.

## Anti-goals

- The site must not need the internet: no CDN, no external fonts or scripts.
- No JavaScript (the site has none today).
- No weaker security: CSRF, session cookie, 5 failures a minute lock, CSP stay.

## Approaches

- **A. The same Bootstrap file, served by the site (chosen).** The site keeps its
  own copy of Bootstrap 5.3.3 `bootstrap.min.css`, byte-identical to the one the
  device embeds, checked against the official SRI hash by a test, served at
  `/bootstrap.min.css`. Exact same look, works offline; about 31 KB gzip in the
  repository.
- B. Bootstrap from jsdelivr: smallest change, but the pages break without
  internet and the CSP must allow another origin. Rejected.
- C. Own CSS tuned to look like the device: no new file, but only close, and it
  drifts. Rejected.

## Design

**Stylesheet.** `update-server/rfupdate/static/bootstrap.min.css.gz`: the gzip the
device embeds (`lib/web_ui/src/bootstrap_css.cpp`, from `scripts/embed_bootstrap.py`).
A test decompresses it and checks the official SRI hash of 5.3.3, and that it
equals the device's array, so the two cannot drift apart. Served at
`GET /bootstrap.min.css` with `Content-Type: text/css`, `Content-Encoding: gzip`
when the request accepts gzip (decompressed otherwise), and a long cache
(`public, max-age=31536000, immutable`; the file only changes with the path's
version, as on the device). The CSP becomes `style-src 'self' 'unsafe-inline'`
(the one inline rule below) and `img-src 'self' data:` (Bootstrap's checkbox tick and
select arrow are data: SVG images, as on the device); everything else stays.

**Page frame**, as the device's `pageStart`/`navEnd`:

```
┌───────────────────────────────────────────────────────────────┐
│ [RF] RF-Power-Monitor updates        [Devices] [Admin|Log out]│  navbar-dark bg-dark
└───────────────────────────────────────────────────────────────┘
  (alert-success / alert-danger message)
  ┌─ Devices ─────────────────────────────────────────────────┐   card shadow-sm,
  │ Hostname  Serial  IPv4 ... Last check-in      Update      │   card-header
  │ RF-Power… E665…   10.…     [online] 2 min ago 3.8.0: done │   table table-sm
  └───────────────────────────────────────────────────────────┘
  small text-secondary notes
```

- `<link rel="stylesheet" href="/bootstrap.min.css">` and the device's one inline
  rule `body{background:#f3f5f8}.container{max-width:…}`. The device uses 1000 px;
  the device list has 9 columns, so the site uses a wider container (1200 px, the
  site's width today) with `table-responsive` around wide tables. Builder's call.
- Top bar buttons are `btn btn-outline-light btn-sm`: "Admin" when logged out,
  "Devices" and "Log out" (a POST form with the CSRF field) when logged in.
- online/offline become badges (`text-bg-success` / `text-bg-danger`), as the
  device's mains badges.
- Each section of the admin page (Releases, Update devices, Web interface, Shared
  key) is a card with a header. Buttons: `btn btn-primary` for the main action of
  a card, `btn btn-outline-secondary btn-sm` in table rows, `btn btn-outline-danger
  btn-sm` for Delete. Inputs and selects: `form-control` / `form-select`.
- Messages: `alert alert-success` / `alert alert-danger`. The new shared key is
  shown in an `alert-warning` with the key in `<code>`.
- Texts, routes, form field names and behaviour stay as they are.

**Login page**, as the device's `loginPage`:

```
              ┌──────────────────────────┐
              │        [ RF logo ]       │
              │  Log in                  │
              │  (alert-danger message)  │
              │  User                    │
              │  [admin             ]    │
              │  Password                │
              │  [••••••••          ]    │
              │  [       Log in       ]  │
              └──────────────────────────┘
```

- Fields `user` (prefilled `admin`, `autocomplete="username"`) and `password`
  (`autofocus`, `autocomplete="current-password"`), as on the device.
- With logins off (no password set) the card shows the existing message as an
  `alert-danger`.

**User name.** One account. `RFUPDATE_ADMIN_USER` sets its name, default `admin`;
`RFUPDATE_ADMIN_PASSWORD` stays the password. `Site.password_ok` becomes a check of
both, each compared with `hmac.compare_digest`, both always compared (no early
return that tells a wrong user from a wrong password by timing). A wrong user name
or password counts as one failure for the lock; the message is "Wrong user name or
password." (the device's text). `make_server` takes the user name; `__main__`
reads it; `compose.yml` and the README document it.

## Tests

`update-server/tests/test_web.py` (unittest, stdlib):

- `/bootstrap.min.css`: 200, `text/css`, gzip when accepted, plain otherwise; the
  file's SRI hash; equal to the device's embedded array.
- Every page links `/bootstrap.min.css` and has the dark navbar; no external URL.
- Login: right user and password logs in; wrong user, wrong password, missing user
  are refused with 401 and counted for the lock; a custom `RFUPDATE_ADMIN_USER`
  works and `admin` then does not.
- online/offline badges; existing tests for routes, CSRF, uploads and messages
  keep passing with the new markup (assertions on text, not old CSS classes).
- HIL `test_update_server.py` does not log in to the site (it sets up the store
  directly), so it needs no change.

## Left to the builder

The container width for the wide tables, exact button styles inside tables, and
how the HTML is split into helpers in `web.py`.
