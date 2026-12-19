# RF-Power-Monitor update site

A small website that every RF-Power-Monitor (firmware 3.4.0 or newer) checks in with
every 5 minutes (firmware before 3.7.0: every 30), and that installs a firmware
release on the devices you choose.

- **Devices** (`/`, no login): hostname, serial number, IPv4 address, board revision
  (Rev: `1.1`, `2`, `3`, or `2 or 3` when none is stored on the board), SNMP location,
  switch port (LLDP), web interface on/off, firmware version and slot, last check-in,
  online/offline (offline after 15 minutes without a check-in; firmware before 3.7.0:
  65 minutes) and the state of an update. Location, switch port and web come from
  firmware 3.7.0 and later, the revision from 3.10.0 and later.
- **Admin** (`/admin`, login with user name and password; user `admin` unless
  `RFUPDATE_ADMIN_USER` says otherwise): upload a signed release (`release/rf-power-monitor-<version>.upd`
  from `tools/fw_release.py`), tick devices and pick a release, switch a device's web
  interface on or off, and make the shared key.

The pages look like the device's own web page (the same Bootstrap stylesheet, served by
the site, so it works without internet).

Update the site before the devices: a site from before firmware 3.7.0 refuses a 3.7.0
check-in. This site still serves older firmware as before.

The site never holds the signing key: each device checks the release's Ed25519
signature itself, writes it to its other slot and starts it on trial (rollback if
it is not reachable). Each check-in and each reply is authenticated with the
shared key (keyed BLAKE2b), so only this site can tell a device to update.

![Check-ins and updates from the update site](../docs/diagrams/update-site-flow.svg)

Python 3.11+ standard library only; SQLite and the release files live in the data
directory.

## Run it in Docker (next to LibreNMS)

```sh
cd update-server
# once: the admin login, in compose.override.yml (gitignored)
cat > compose.override.yml <<'EOF'
services:
  rfupdate:
    environment:
      RFUPDATE_ADMIN_PASSWORD: "a long password"
      RFUPDATE_ADMIN_USER: "admin"   # optional, admin by default
EOF
docker compose up -d --build
```

The site listens on TCP **8071** (LibreNMS uses 8070). If 8071 is taken on the PC, set another host port in `update-server/.env` (gitignored), e.g. `RFUPDATE_PORT=8074`, and use that port in the devices' URL. Devices on the LAN need to
reach it: on Windows with WSL in mirrored mode, add the same kind of firewall rules
as for LibreNMS (a Hyper-V firewall rule and a Windows rule for TCP 8071).

Data is in the named volume `rfupdate-data` and survives `docker compose down` and
rebuilds (not `down -v`).

## First use

1. Log in at `http://<pc>:8071/admin` and press **Generate new key**. Copy the key: it is
   shown only once.
2. On each device, serial menu option 10 (or the device's Firmware page, card
   "Update server"): URL `http://<pc>:8071` and the key. Or set the URL by DHCP
   option 225 (text) and choose `dhcp`; the key is always entered on the device.
3. Within a minute the device appears on the Devices page.
4. Upload a release, tick devices, pick the release and press **Update ticked devices**.
   They download it at their next check-in (within 5 minutes; older firmware: 30).
5. To switch a device's web page on or off, use **Turn on** / **Turn off** in the Web
   interface box. The device does it at its next check-in, as serial menu option 8
   does, and the Devices page shows the new state a minute later. The site asks once:
   a later change at the device is left alone.

An update ends as **done** (the device runs it, kept), **rolled back** (the device
went back to its old firmware), **refused** (bad signature, wrong key, on trial...),
**failed** (three broken downloads) or **lost** (no report within 2 hours).

From firmware 3.6.0 a device also reports over SNMP whether it reaches the site (the
`updateSite` group, `63050.8`, see [docs/MIB.md](../docs/MIB.md)); LibreNMS warns after 15
minutes without a good check-in ([docs/LIBRENMS.md](../docs/LIBRENMS.md#update-site-check-ins-360)), and failing
and working-again check-ins go to its syslog server.

## Without Docker

```sh
RFUPDATE_ADMIN_PASSWORD=... [RFUPDATE_ADMIN_USER=admin] python -m rfupdate --port 8071 --data ./data
```

## Tests

```sh
python -m unittest discover -s update-server/tests -v
```

`tests/vectors.json` holds MAC test vectors shared with the firmware's
`test/native/test_update_protocol`.
