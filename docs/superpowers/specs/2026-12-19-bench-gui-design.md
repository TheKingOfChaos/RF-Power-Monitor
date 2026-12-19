# Bench program with a GUI: design

Date: 2026-12-19. Status: for approval (builder check done).

## Intent

Boards are set up at the bench today with `tools/bench_provision.py`, a command
line tool for someone who knows the project (repo, PlatformIO, `secret/bench.ini`).
Production will be done by **someone who does not know the project**. They need a
program with windows that they start, plug a board into, press a button, and get a
working, labelled board with the right settings for the batch, without seeing keys
or typing values.

The owner (the user) prepares **profiles** (one per customer/batch: SNMP settings,
update server URL and key). The worker picks one profile per batch.

## Goals

1. **New board:** flash the production firmware (BOOTSEL), read the board, lock its
   default web password, store the board revision, apply the batch profile (SNMP
   settings and update server), keep them as the board's bench defaults, make the
   label, record it in the database.
2. **Connected board (already flashed, still at the bench on USB):** update its
   firmware to the chosen release, and/or apply a profile (same or another), then
   record it and offer a new label.
3. **Labels** as SVG, PNG and PDF (the printer may change later; today the NIIMBOT M2
   through its app, not received yet, so the PNG that works today stays).
4. **A small database** (one PC) of boards and everything done to them: search by
   hostname, MAC or serial; reprint.
5. **Profiles** made by the owner in an admin view; the worker only sees names.
6. **Runs on Windows and Linux** as one program file per OS; the worker installs
   nothing except a one-time USB driver setup (explained by the program).
7. **Firmware:** a factory reset restores the profile's SNMP settings (today it sets
   community `public`), the same way the update server already returns to its bench
   default (`updatedefault`).

## Non-goals

- Several bench PCs or a shared/central database (one PC for now; the update site
  could hold the device list later).
- Updating boards over the network (that is `tools/fw_update.py` and the update site).
- Driving the NIIMBOT printer directly; the worker prints the file from the app.
- Making or managing the firmware signing key, or building releases
  (`tools/fw_release.py --field` stays the owner's job).
- Replacing the update site's device list.

## Anti-goals (failure even if it "works")

- The worker sees, types or can copy the update server key in the program, or can
  change a profile. (Decided by the user: hidden in the program's windows is
  enough; the key is stored as plain text in the database file, like
  `secret/bench.ini` today, and someone who opens that file can read it.)
- A board leaves the bench with a label that does not match it (hostname, MAC,
  password, firmware), or with a mistyped community.
- A development-signed image or a plain `firmware.uf2` gets onto a board.
- A failed step is shown as success, or leaves the worker without a clear next step.
- Two operations run on the same board at once.

## Constraints

- Builds on the tested Python code in `tools/` (`bench_device.py`, `bench_label.py`,
  `bench_provision.py`'s flashing with picotool, signature checks, `fwtool.py`).
  `tools/bench_provision.py` keeps working for the owner.
- Project rules (`.clinerules`): every logic change has tests (lowest layer:
  `test/tools` unittest for Python, `test/native` for pure firmware code, HIL for
  serial/USB behaviour); parsers of flash input get truncated/corrupted tests and a
  fuzz harness; settings layout changes keep older files loadable; new firmware
  files are A/B copies.
- Secrets: the update key is never printed, logged, shown in the GUI after saving,
  written to the label or to exports (as `bench_provision.py` already does).
- Few dependencies (project rule); everything offline.

## Approaches considered

| | Approach | Trade-off |
|---|---|---|
| **A (picked)** | Python + **Tkinter** (stdlib), packaged with PyInstaller per OS | No new GUI dependency, small (≈15-25 MB), offline; plain look, enough for the few screens |
| B | Python + Qt (PySide6) | Modern look, richer widgets; large dependency, ≈80-120 MB, more packaging work on Linux |
| C | Local web page (Python server + browser), styled like the update site | Same look as the device and update site; two parts that can disagree (tab closed, second tab starting a second flash), browser quirks |

The user picked **A**: for a production worker clear screens and few failure points
matter more than looks.

## Decided with the user

- User: a production worker who does not know the project.
- Profiles prepared by the owner; the worker picks one per batch.
- A connected, already-flashed board can get both a firmware update and settings,
  while still at the bench on USB.
- Factory reset restores the profile's SNMP settings (firmware change, and the
  `.clinerules` factory reset rule changes accordingly).
- One PC: a local database.
- Labels in SVG, PNG and PDF; printer today NIIMBOT M2 through its app.
- Tkinter.
- The update key is hidden in the program's windows; no encryption of the database.
- Linux builds in WSL Ubuntu 24.04 (no Linux bench PC yet).

## Design

### Parts

1. **Core (no GUI), `tools/bench/` package** (proposal): operations as plain Python
   functions/classes that report progress through a callback, so they are unit
   tested with the existing fakes (`test/tools/bench_fakes.py`) and the GUI only
   shows them:
   - `new_board(profile, release, revision)`: today's `bench_provision` flash run
     plus the profile.
   - `update_board(port, release?, profile?)`: connected board.
   - database, profiles, label rendering, release discovery.
2. **GUI, Tkinter**: a worker view and an admin view (below). Long operations run in
   a worker thread; the GUI polls a queue. Only one operation at a time; the
   buttons are disabled while one runs.
3. **Firmware**: SNMP bench default (below).
4. **Packaging**: PyInstaller one-file builds for Windows and Linux, with picotool
   and the fonts bundled.

### Worker view

```
┌ Profile: [Customer X 2027 ▾]  Firmware: 3.9.0  Revision: [3 ▾] ──────┐
│ [ New board ]   [ Update connected board ]                          │
│ Step 3/7: locking web password ...                 ✓ ✓ ● ○ ○ ○ ○    │
│ RF-Power-1A2B3C  MAC ..  S/N ..  [Open label folder] [Print PNG]    │
├ Devices ─────────────────────────────────────────────────────────────┤
│ search [__________]   list: time, hostname, MAC, S/N, FW, profile   │
│                                              [Reprint] [History]    │
└──────────────────────────────────────────────────────────────────────┘
```

- Profile and revision are chosen once per batch and stay chosen between boards
  (remembered across restarts).
- Each run shows its steps with a tick or a cross; a failure shows one plain
  sentence of what to do ("Unplug the board, hold BOOTSEL, plug it in again") and
  keeps the technical message in a "details" fold and the log file.
- The default web password is shown only on the label, not in the list (it is in the
  database; the history view may show it to the admin).

### New board flow

As `bench_provision.py` today, in order: check the database is writable → check the
release (field key, signature, not `firmware.uf2`) → wait for a BOOTSEL board →
`picotool load -v` and read back → start, wait for the serial port → `benchinfo` and
checks → `pwlock` → `hwrev` → apply the profile (option 4 SNMP settings, option 10
update server) → `snmpdefault` and `updatedefault` → read `benchinfo` again and
check that every value took → label files → database row.

A board whose MAC is already in the database is set up again (new row wins, as
`--no-flash` today) after the worker confirms "this board was set up before on
<date>".

### Connected board flow

The worker plugs the board in (no BOOTSEL) and presses **Update connected board**.
The program finds the one Pico serial port (several: asks which), reads
`benchinfo` and shows the board, its database record (if any), its firmware and the
profile it got. The worker ticks what to do:

- **Firmware** to the release shown (refused if older than the board's, unless the
  admin allows downgrades): restart into BOOTSEL from software (the 1200 baud
  "touch" of the Arduino core; to be verified on the board, else the program asks
  for BOOTSEL), `picotool load -v`, restart. The settings area is not touched by the
  `-usb.uf2`, so settings stay.
- **Profile** (the batch's, or another chosen): same apply-and-check as a new board.

Then a database row and a new label (the label shows the firmware version, so it is
offered every time the firmware changed). A board with firmware older than 3.5.0
(no `benchinfo`) can only get the firmware step, after which the rest runs.

### Profiles

Fields: name; SNMP community (1-31 printable, as the firmware's rule); sysContact,
sysLocation (0-63 printable); trap destination (empty, an IPv4/IPv6 address, or
"from DHCP"); trap version (v1/v2c, with the firmware's IPv6-needs-v2c rule); update
server URL (`http://host[:port][/path]`, the firmware's rule) and key (64 hex), or
"no update server"; default board revision (optional). sysName is not in a profile:
it is per board (the hostname).

The admin view (behind an admin password, set at first start, stored as a salted
hash) creates, edits, copies and retires profiles; a profile that has been used is
never edited in place (copy and retire), so the database always says exactly what a
board got. The key is write-only in the GUI (shows "key set"). Validation uses the
same rules the firmware checks, with tests against the firmware's own limits.

### Database

One SQLite file in the program's data folder (Windows `%APPDATA%\RF-Power-Bench`,
Linux `~/.local/share/rf-power-bench`; configurable). Tables (proposal): `profiles`,
`boards` (one per MAC: hostname, serial, revision, password, first seen), `events`
(append-only: time, MAC, action new/update/reprint, firmware before/after, profile,
result, error text). Schema version table with migrations and tests. Import of the
existing `bench/devices.csv` once. Backup: the admin view copies the file to a chosen
place. The file holds default web passwords and update keys (as plain text, like
`devices.csv` and `bench.ini` today): the PC itself must be kept safe; the program
says so in the admin view.

### Labels

The same 40 x 40 mm design as `bench_label.py`, laid out once in millimetres and
rendered three ways:

- **PNG** 300 dpi, black on white for the NIIMBOT app, plus the white-on-black
  preview (as today).
- **SVG** at 40 x 40 mm, QR code as vector rectangles, DejaVu fonts embedded.
- **PDF** one 40 x 40 mm page, vector text with embedded DejaVu, vector QR.

Ink and preview versions for all three is left to the builder; at least the print
(ink) version of each. Files go to a labels folder (default inside the data folder,
configurable) named `<hostname>.<ext>`. The PNG must stay pixel-identical to today's
(existing tests).

### Firmware: SNMP bench default

Like `updatedefault`: a hidden menu command `snmpdefault` keeps the current SNMP
settings (community, sysContact, sysLocation, trap destination, trap-from-DHCP, trap
version; not sysName) as the board's bench default, in their own A/B files under
`data/` (validated, rejected rather than truncated, kept by a factory reset).
A factory reset then sets factory defaults and overlays the stored SNMP default;
without one it is `public` as today. `benchinfo` reports whether an SNMP default is
stored and the fingerprints of the live and stored SNMP settings (see My calls),
never the community itself, which is a credential. The
status screen shows "SNMP default: set (a factory reset restores it)".
`.clinerules` and the docs (SETUP_MANUAL, USER_MANUAL factory reset, TESTING) change
to say a factory reset restores the bench default when one is stored. Tests: native
codec tests (truncated/corrupt), a fuzz harness if a new parser is added, HIL in
`test/hil/test_bench.py` (set, factory reset, check). Minor version bump and
CHANGELOG.

### Packaging and setup

- PyInstaller one-file per OS, built on that OS. Windows on this PC; Linux in WSL
  `Ubuntu` (24.04, glibc 2.39, Python 3.12 with Tk; decided by the user). There is no
  Linux bench PC yet: the Linux build is built and smoke tested in WSL (starts, finds
  picotool, opens a serial port through usbipd if available), and runs on Linux with
  glibc 2.39 or newer (Ubuntu 24.04+, Debian 13+). Building in an older Ubuntu
  container for older distros is a later option. Bundled: picotool for that OS, the
  DejaVu fonts, the field public key.
- Releases: the admin view imports `-usb.uf2` files into the data folder; the worker
  sees the newest.
- First start checks: picotool runs; on Windows the WinUSB driver for the BOOTSEL
  interface (Zadig, as docs/TESTING.md), on Linux the udev rule for 2E8A and serial
  port access (`dialout`): the program detects a missing one when it cannot see or
  open a board and shows the fix in plain words.
- A short worker guide (one page, pictures) and an owner section in SETUP_MANUAL.

## Left to the builder

- Module layout inside `tools/bench/`, thread/queue design, Tkinter widgets.
- How the labels' three renderers share the layout; PDF and SVG libraries (fewest
  dependencies; reportlab or hand-written PDF are both acceptable).
- Exact schema and migrations, log file format and rotation.
- Whether the old `bench_provision.py` becomes a thin wrapper over the core.
- The firmware file names and codec details for the SNMP default, following the
  `update_settings_store` pattern.

## My calls (please check)

- **Firmware that cannot keep an SNMP default** (older than the version that adds
  `snmpdefault`): applying a profile first runs the firmware step; importing a
  release older than that version is refused.
- **Release per profile:** a profile may pin a release (for a customer that needs a
  specific version); without one the worker gets the newest imported release. A
  board newer than the pinned release is refused unless the admin allows the
  downgrade.
- **Checking the community took:** `benchinfo` reports a short fingerprint (keyed
  hash, e.g. BLAKE2b from the vendored Monocypher, truncated) of the live SNMP
  settings and of the stored SNMP default, never the community itself; the program
  computes the same over the profile's values and compares. Firmware native tests
  and a Python test share vectors.

- Profiles live in the SQLite file, not separate files.
- Used profiles are copied, not edited.
- Firmware downgrade refused by default.
- The worker never sees the password except on the label.
- The PNG stays until the printer has been tried with SVG/PDF.
