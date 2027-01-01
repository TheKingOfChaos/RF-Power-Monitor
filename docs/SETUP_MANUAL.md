# RF-Power-Monitor: setup manual

This manual takes a new RF-Power-Monitor from the box to a working mains alarm in LibreNMS. It is for the person who installs the device: you know your network (addresses, DHCP, switches), but you do not need to know the code. For daily use afterwards, see the [user manual](USER_MANUAL.md).

![System overview](diagrams/system-overview.svg)

## What you need

- The RF-Power-Monitor: a WIZnet **W5500-EVB-Pico-PoE** on the **RF-Power-Monitor carrier board** (rev 1.1: mains detector, temperature sensor, factory reset button). This manual is for that board. The [rev 2 board](../hardware/rf-power-monitor-rev2/README.md) is in bring-up (first board 2026-12-17); it works the same way, but its part references differ (mains terminal J4, LEDs D3/D4, factory reset SW3). **Do not connect a rev 2 board with a WIZPoE-P1 to a PoE port for now** ([why](../hardware/rf-power-monitor-rev2/README.md#bring-up)). [Rev 2.1](../hardware/rf-power-monitor-rev2.1/README.md) and [rev 3](../hardware/rf-power-monitor-rev3/README.md) are designed but not built.
- A **PoE switch port** (802.3af), or a USB power supply if you have no PoE.
- A **USB cable** (USB-C) and a PC with a terminal program such as PuTTY, for the first configuration.
- The **mains supply to watch**, wired to the carrier's screw terminal by a qualified electrician (see Safety).
- A **closed enclosure** for the board.
- **LibreNMS** (or another SNMP manager) on the network, if you want alerts.

## Safety first

The carrier board has a mains side: 230 V AC on the screw terminal J1, the fuse F1 and the optocoupler, inside the area marked "DANGER 230VAC" on the board.

- Mains wiring must be done by a **qualified person**, with the supply **switched off**.
- The board must sit in a **closed enclosure**; nobody may be able to touch the mains side.
- The supply to J1 must be **fused upstream**. F1 on the board (T 1 A) is for faults on the board, it does not replace the upstream fuse.
- Never work on the board while J1 is live. The low-voltage side (module, USB, Ethernet) is galvanically isolated from mains, but only while the board is undamaged and in its enclosure.

## 1. Assemble

1. **Mount the module** on the carrier, either soldered flat by its edges or plugged into two 1x20 female headers. The [carrier board README](../hardware/pico-poe-mains-carrier/README.md#mounting-the-module) shows both ways and which mounting holes to use.
2. **Mount the carrier** in the enclosure with M3 screws.
3. **Wire mains** to J1 (L and N; the wires enter from the same end as the USB port). The device only needs to see whether mains is there; it draws about 1 mA from it.
4. **Connect Ethernet** to the RJ45 on the module, from a PoE port. The board is powered over PoE. Without PoE, power it from the USB port.

Two LEDs on the carrier show mains directly, without the firmware: **green = mains on, red = mains off**. Check them once mains is connected.

A new rev 2 board is first set up at the bench with `tools/bench_provision.py` ([Bench setup of a new board](#bench-setup-of-a-new-board)): it gets its firmware, its label with hostname, MAC and web password, and the update site's URL and key. The steps below then take it to a working installation.

## 2. Power on and connect to the serial menu

1. Connect the USB cable to the PC. The module appears as a COM port (Windows Device Manager → Ports).
2. Open PuTTY: **Serial**, that COM port, **115200** baud. (PuTTY sets DTR, which the device needs before it prints.)
3. Press **Enter**, or `?` and Enter. The menu appears:

```
=== RF-Power-Monitor Menu ===
1. Show status
2. Use DHCP
3. Set static IP
4. SNMP settings
5. Access log
6. Web password
7. New default web password
8. Web interface on/off
9. Static IPv6
10. Update server
11. Time and syslog
?. Show this menu
>
```

4. Type `1` and Enter. The **status screen** shows everything the device knows. Look for:
   - `State: connected` and the `IP:` line: the address the device got from DHCP.
   - `Web login: user admin, default password "..."`: the password for the web page. **Write it down.**
   - `Mains power: present`.
   - `Switch: <name>, port <port>`: the switch port the device is plugged into, if the switch speaks LLDP.

The menu is available right after power-on, even before the network is up.

A new device comes with the module's own firmware or a development image. Install the release's `-usb.uf2` first (see [Installing or recovering over USB](#installing-or-recovering-over-usb)); later updates go over the network.

## 3. Network

The device uses **DHCP** by default and keeps retrying until it gets an address. If DHCP is what you want, you are done with this step. Tip: reserve the device's MAC address (status screen `MAC:`) in the DHCP server, so the address stays the same.

For a **static address**, use menu option `3`: it asks for the IP address, subnet mask and gateway, checks each one, and restarts the device after you answer `y`.

```
> 3
Press Enter to keep the value in brackets.
IP address [192.168.1.100]: 10.10.6.250
Subnet mask [255.255.255.0]: 255.255.0.0
Gateway [192.168.1.1]: 10.10.0.1

New mode: Static 10.10.6.250 / 255.255.0.0, gateway 10.10.0.1
Save and reboot? (y/n): y
```

IPv6 works by itself on a network with an IPv6 router (SLAAC, and DHCPv6 if the router asks for it). A fixed IPv6 address can be added with option `9`. See the reference's [IPv6 section](REFERENCE.md#ipv6).

## 4. Name, SNMP and traps

Menu option `4` asks for these in turn. Press Enter to keep the value in brackets, `-` to clear it.

| Setting | What to enter |
|---|---|
| Community | The SNMP "password" your manager uses. Change it from `public`. |
| Hostname | The device's name, for example `power-serverroom`. It is the SNMP sysName, the name in DHCP, and the mDNS name (`power-serverroom.local`). Letters, digits and `-`. |
| sysContact, sysLocation | Who to call and where the box is. Shown in LibreNMS. Also on the web page (Device name). |
| Trap destination | The address of the LibreNMS server (it receives traps on UDP 162), or `-` for no traps. |
| Trap version | `2c` (recommended). |

```
> 4
Press Enter to keep the value in brackets, '-' to clear it.
Community [public]: s3cret
Hostname (sysName) [RF-Power-4EA22C]: power-serverroom
sysContact []: ops@example.com
sysLocation []: Server room, rack 4
Trap destination IP or dhcp []: 10.10.6.65
Trap version (1/2c) [2c]:
Save? (y/n): y
SNMP settings saved and active
```

These take effect at once; no restart.

## 5. Web page and password

Open **http://&lt;device address&gt;/** (or **http://&lt;hostname&gt;.local/**) in a browser and log in as `admin` with the default password from the device label (or the status screen).

![The login page](images/web/web-login.png)

The page shows the status and lets you change the network, the static IPv6 address, the name, the community and the NTP and syslog servers, update the firmware (the **Firmware** page) and restart the device. (In the pictures in this manual, the addresses, MAC and community are example values.)

![The status and settings page](images/web/web-status.png)

Set your **own web password** with menu option `6` (8 to 32 characters). It can only be set from the serial menu, so someone who learns it cannot lock you out. The page uses plain HTTP: use it on a trusted management network.

If you don't want the web page at all, turn it off with menu option `8`.

## 6. LibreNMS

1. **Install the device definition** on the LibreNMS server (once per server): copy the two definition files, the MIB and the logos as described in [docs/LIBRENMS.md](LIBRENMS.md#install).
2. **Add the device**: Devices → Add Device, the device's address or hostname, SNMP v2c, your community.

   ![LibreNMS: Add Device](images/librenms/add-device.png)

   LibreNMS detects it as **RF-Power-Monitor** and creates its sensors: *Mains power*, *Mains lost over 60 s*, *CPU* and *Ambient* temperature, and *Mains power changes since boot*; with firmware 3.1.0 and later also the two processor cores, memory, the settings flash as storage, the addresses, the serial number and the location you set; with 3.3.0 and later the *Firmware* and *Firmware last update* sensors, and with 3.6.0 and later the two update site sensors (see [docs/LIBRENMS.md](LIBRENMS.md#what-you-get)). The device page then looks like this (contact replaced by a placeholder):

   ![LibreNMS: the device page with its sensors](images/librenms/device-overview.png)

3. **Traps**: set up snmptrapd on the LibreNMS server as described in the LibreNMS documentation; the device's traps then appear in its event log.
4. **Alert**: run `python librenms/alert_rules.py --url http://<librenms> --token-file <file>` once with an admin API token: every board then gets the RF-Power-Monitor alert rules (device down, mains lost over 60 s, firmware rolled back, temperature, update site check-in), also boards added later ([docs/LIBRENMS.md](LIBRENMS.md#alert-rules-for-the-boards)). Without it, the standard rule **"State Sensor Critical"** alerts when *Mains lost over 60 s* goes critical, which happens when mains has been gone for 60 s. A shorter outage only shows as a warning and does not alert. Check under Alerts → Alert Rules that the rule exists and is on (ON); add a transport (e-mail, Teams, ...) to it if you want to be notified, not only see the alert in LibreNMS.

   ![LibreNMS: alert rules, with "State Sensor Critical"](images/librenms/alert-rules.png)

5. **Neighbours**: if the switch speaks LLDP, the device's Neighbours tab shows the switch and port, and with the RF-Power-Monitor plugin installed (docs/LIBRENMS.md, Install) the Overview page shows them in a **Switch** box. LibreNMS may try to add the switch as a device by itself; to stop that, see [docs/LIBRENMS.md](LIBRENMS.md#switch-and-port-lldp).

   ![LibreNMS: the switch and port on the Neighbours tab](images/librenms/device-neighbours.png)

## 7. Prove it works

Do this once, with the electrician, before you rely on the box:

1. With mains on, the status screen (and the web page) shows `Mains power: present` and `Mains alarm: none`. In LibreNMS, *Mains power* is OK.
2. **Switch mains off** for about **30 seconds**, then on again. The red LED lights, the status screen shows `Mains power: LOST`, then `present` again. LibreNMS logs the traps and shows a warning, but **no alert**.
3. **Switch mains off for 90 seconds.** After 60 s the status screen shows `Mains alarm: lost over 60 s`, the trap *mainsPowerLostTooLong* arrives, and LibreNMS opens the alert within seconds.
4. **Switch mains on.** The alarm clears and the alert recovers.

If something does not behave this way, see Troubleshooting in the [user manual](USER_MANUAL.md#troubleshooting).

## 8. Update site (optional)

A board set up with the bench tool and `secret/bench.ini` already has the site's URL and key, kept through factory resets: check the status screen's `Update server:` line and skip step 4 below for it.

The update site lists every device and updates the ones you choose (user manual, [From the update site](USER_MANUAL.md#from-the-update-site)). It runs in Docker, for example on the PC that runs LibreNMS. Set it up once:

1. Set the admin password and start it (from the repository):
   ```sh
   cd update-server
   # compose.override.yml (gitignored):
   #   services:
   #     rfupdate:
   #       environment:
   #         RFUPDATE_ADMIN_PASSWORD: "a long password"
   docker compose up -d --build
   ```
   It listens on TCP **8071** and keeps its data in the Docker volume `rfupdate-data`.
2. Let the devices reach it: on Windows, allow inbound TCP 8071 in the Windows firewall, and with WSL in mirrored mode also in the Hyper-V firewall (as for LibreNMS on 8070), as administrator:
   ```powershell
   New-NetFirewallRule -DisplayName "RF-Power update site 8071" -Direction Inbound -Protocol TCP -LocalPort 8071 -Action Allow
   New-NetFirewallHyperVRule -Name RFPOWER-Update-8071 -DisplayName "RF-Power update site 8071" -Direction Inbound -Protocol TCP -LocalPorts 8071 -Action Allow
   ```
3. Open `http://<pc>:8071/admin`, log in and press **Generate new key**. Copy the 64 hex characters: the site shows them only once. For the bench tool, put them with the site's URL in `secret/bench.ini` (`[update]`, `url = ...`, `key = ...`; gitignored, never share it).
4. On each device: serial menu option `10` (or the web page's **Firmware** page, card *Update server*), URL `http://<pc>:8071` and the key:
   ```
   > 10
   Update server: off (option 10)
   Press Enter to keep the value in brackets.
   Update server URL (http://host[:port][/path]), dhcp or none [none]: http://10.132.0.45:8071
   Shared key (64 hex characters from the update site), Enter keeps, clear removes [not set]: ****************************************************************
   Update server settings saved
   ```
5. Within a minute the device is on the site's Devices page. The status screen shows `Update server: ..., last check-in ... s ago: ok`. `badauth` means the key differs from the site's; a connection error means the device cannot reach the site (firewall, address).

**The URL from DHCP.** Instead of typing the URL on every device, enter `dhcp` in step 4 (the key is still entered on each device; it never comes from DHCP) and let the DHCP server send option **225** as text, for example:

- Kea (`kea-dhcp4.conf`):
  ```json
  "option-def": [ { "name": "rfpower-update-url", "code": 225, "type": "string" } ],
  "option-data": [ { "name": "rfpower-update-url", "data": "http://10.132.0.45:8071" } ]
  ```
- ISC dhcpd: `option rfpower-update-url code 225 = text;` and `option rfpower-update-url "http://10.132.0.45:8071";`
- dnsmasq: `dhcp-option=225,"http://10.132.0.45:8071"`

The device asks for option 225 when it is set to `dhcp` and takes it only from a DHCP answer it accepted for its own lease. A value longer than 127 characters or with other than printable ASCII is ignored.

## 9. Time and syslog (optional)

The device can set its clock by NTP and send its events (mains, restarts, firmware updates, logins, rejected SNMP requests, settings changes, network and switch changes) to a syslog server, for example LibreNMS ([docs/LIBRENMS.md](LIBRENMS.md#syslog)). Both are `dhcp` from new: the device takes the NTP server from DHCP option 42 (or DHCPv6 option 31) and the syslog server from DHCP option 7. If your DHCP server sends neither, nothing happens: the device has no time and sends no syslog, and it never contacts the internet by itself.

**From DHCP.** Add the two options to your DHCP server, for example (syslog server 10.132.0.45, NTP server the router 10.132.0.1):

- ISC dhcpd: `option log-servers 10.132.0.45;` and `option ntp-servers 10.132.0.1;`
- dnsmasq: `dhcp-option=7,10.132.0.45` and `dhcp-option=42,10.132.0.1`

The device uses the first address in option 7, on UDP port 514. For another port, type the server instead.

**Typed.** Menu option `11` (or the web page's card *Time and syslog*):

```
> 11
Press Enter to keep the value in brackets.
NTP server: address, name, dhcp or none [dhcp]: pool.ntp.org
Syslog server: address[:port], dhcp or none [dhcp]: 10.132.0.45:5140
Time and syslog settings saved and active
```

The NTP server can be an address or a name; the syslog server an address with an optional port (514 unless given; IPv6 as `[address]:port`). `none` turns either off. Saved and active at once; no restart.

Check the status screen: `Time: 2026-11-07 19:42:10 CET (NTP pool.ntp.org, synced 3 min ago)` (within a minute) and `Syslog: 10.132.0.45:5140 (typed), 2 sent, 0 waiting`. The syslog server must accept UDP on that port through its firewall. Times on the device are Danish local time (CET/CEST); syslog messages carry UTC. Which events are sent, and how: [reference](REFERENCE.md#time-and-syslog).

## Bench setup of a new board

![Setting up a new board: signature check, flash over BOOTSEL, read benchinfo, lock the password, set the update server default, write the label](diagrams/bench-setup.svg)

`tools/bench_provision.py` sets up a new board in one run: it flashes the first firmware, reads the device, locks its default web password and makes its label. Install its Python packages once: `python -m pip install -r tools/requirements-bench.txt` (pyserial, Pillow, segno).

1. Build the release files with the field key: `python tools/fw_release.py --field` (see [Firmware signing key](#firmware-signing-key)).
2. Run `python tools/bench_provision.py`, then hold BOOTSEL and plug in the board. The script takes the newest `release/rf-power-monitor-<version>-usb.uf2` (or `--uf2 FILE`), refuses a `firmware.uf2` and anything signed with the development key, checks the file's signature with the boot program's own check, writes it with picotool, reads it back to verify, starts the board and waits for its serial port (one board at a time). picotool comes with PlatformIO (`tool-picotool-rp2040-earlephilhower`; one on `PATH` works too) and needs the WinUSB driver on the boot interface, once per PC ([docs/TESTING.md](TESTING.md#usb-driver-for-flashing)). A write that fails or does not read back stops the run with picotool's message: run it again, and if it fails again check the board's flash and 3.3 V. The script does not copy to the `RPI-RP2` drive: such a copy can end early without an error (Windows caches the writes), and the board then has the boot program but no firmware (LED 3 short, 1 long).
3. It reads the hostname (`RF-Power-<last 6 MAC digits>`), MAC, serial number, firmware version and default web password (hidden menu command `benchinfo`), checks them and locks the password (`pwlock`), so menu option 7 cannot make the label wrong.
4. With `secret/bench.ini` (gitignored; `--settings` names another file) it also sets the update site: menu option 10 gets the file's URL and key, and the hidden command `updatedefault` keeps them as the board's bench default, which a factory reset restores. The status screen then shows `Update server default: <url>, key set (a factory reset restores it)`. Without the file the update server is left off. The file:

   ```ini
   [update]
   url = http://10.132.0.45:8071
   key = <the site's 64 hex character shared key>
   ```

5. It writes, in `bench/` (gitignored): `<hostname>.png` to print, `<hostname>-preview.png`, and a row in `devices.csv` (with the update server URL, never the key). **`devices.csv` holds the default web passwords**: keep it safe. The script checks it can write `devices.csv` before it touches the board.
   The hidden command `snmpdefault` (firmware 3.9.0) does the same for the SNMP settings of menu option 4: community, sysContact, sysLocation, trap destination and version are kept as the board's SNMP default, which a factory reset restores instead of `public` (status screen `SNMP default: set (a factory reset restores it)`; `snmpdefault clear` removes it). `benchinfo` reports `snmpfp` and `snmpdefault`, fingerprints of the settings in use and of the default (never the community itself). The bench program sets these from a profile.
6. Print `<hostname>.png` from the NIIMBOT app on a 40 x 40 mm black label with white ribbon (NIIMBOT M2). The image is black on white because the printer puts ribbon wherever the image is dark; the preview shows the real look, white on black.

The label shows `RF Power Monitor`, the board revision (`--revision 1.1`, `2` or `3`, stored on the board with firmware 3.8.0 and later so SNMP reports it too; without it a revision already stored is kept, rev 1.1 is detected, and a rev 2 or rev 3 board is refused until `--revision` says which; a rev 2.1 board is set up as `2`), the hostname, MAC, user `admin`, the password, and the serial number, firmware version and date the board was set up, with a QR code (`RFPM;H=<hostname>;M=<MAC>;S=<serial>;FW=<version>`; no password). What each field means for the user: [user manual, The label](USER_MANUAL.md#the-label).

- `--no-flash [--port COMx]`: the same for a board that already runs firmware 3.5.0 or later, e.g. after `pwunlock` and option 7, or an older carrier board. A hostname set by hand is kept on the label. The new `devices.csv` row wins over older rows for that board.
- `--reprint <hostname|MAC|serial>`: the label again from the newest `devices.csv` row, without the device.
- `--dev`: accept development-signed firmware, only for testing the tool.

To change the default password of a labelled board: unlock it with the hidden command `pwunlock`, make a new one with menu option 7, then run `--no-flash` to lock it and print a new label.

## Bench program (RF Power Bench)

For production by someone who does not know the project, the same setup runs in a program with a window, for Windows and Linux: **RF Power Bench**. The person at the bench picks a profile and presses a button; you, the owner, prepare the profiles and releases. Their guide: [BENCH_WORKER_GUIDE.md](BENCH_WORKER_GUIDE.md). Design: [docs/superpowers/specs/2026-12-19-bench-gui-design.md](superpowers/specs/2026-12-19-bench-gui-design.md).

**Build it** (from the repository; the result is one file that needs nothing else installed):

- Windows: `python -m pip install -r tools/requirements-bench.txt -r tools/requirements-bench-build.txt`, then `python scripts/build_bench_app.py` → `dist/rf-power-bench.exe` (about 30 MB, with picotool and the signature checker).
- Linux: `wsl -d Ubuntu -- bash scripts/build_bench_app.sh` → `dist/rf-power-bench-linux`. Built on Ubuntu 24.04, it runs on Linux with glibc 2.39 or newer (Ubuntu 24.04+, Debian 13+). On the Linux bench PC: `sudo apt install picotool`, a udev rule for USB ID 2e8a and the `dialout` group; the program shows the exact commands when they are missing.
- From the repository without building: `python tools/rf_power_bench.py`. `--self-test` checks the PC and exits (also written to `logs/self-test.txt` in the data folder); `--dev` accepts development-signed releases (testing only).

**First start**: the program asks you for an **admin password** (at least 8 characters; the worker must not know it). Set it yourself before a worker starts the program: whoever starts it first is asked (cancelled, **Admin…** asks again). The password guards the admin window only, not the database file: someone with access to the data folder can read or change the file. The menu **Admin…** opens, with that password:

- **Profiles**: name, SNMP community, sysContact, sysLocation, trap destination (address, `dhcp` or empty) and version, update server URL and key (or none), optionally a board revision and a pinned release. The rules are the firmware's own, so a profile the program accepts works on every board. The key is write-only: after saving the form shows `key set`; an empty key field keeps it. A profile that has been used on a board cannot be changed (the database must say what each board got): **Copy** it, change the copy, **Retire** the old one.
- **Releases**: **Import release…** takes a release's `-usb.uf2` (field-signed, 3.9.0 or later) into the program's data folder. The worker gets the newest, or the profile's pinned version. A file that changes after import is refused until it is imported again.
- **Settings**: allow firmware downgrades (off by default), **Import devices.csv…** (boards set up with `tools/bench_provision.py`), **Back up database…**, change the admin password.

What a board gets: the release, the locked default web password, the board revision, the profile's SNMP settings kept as its SNMP default (`snmpdefault`, firmware 3.9.0) and the update server kept as its bench default (`updatedefault`) or removed. The program checks each value on the board afterwards (`benchinfo` fingerprints), then writes the label as PNG (for the NIIMBOT app), SVG and PDF (40 x 40 mm, vector) and adds a row to its database.

**Data folder**: `%APPDATA%\RF-Power-Bench` (Windows), `~/.local/share/rf-power-bench` (Linux), or `RF_POWER_BENCH_DATA`: `bench.sqlite3` (profiles, boards, history, releases), `labels/` (or the folder chosen in Admin, Settings, Labels folder), `releases/`, `logs/bench.log`. **The database holds the boards' default web passwords and the update server keys as plain text**: keep the PC and the backups safe; hidden in the program is not the same as encrypted.

## Firmware signing key

Devices accept a firmware update only when it is signed with **your** key (Ed25519). You create the key once, before the first field device is built. The person who builds releases needs a C++ compiler on the PC (g++ and gcc, as for the unit tests; the signing program is built from the same code the device verifies with) and Python 3.

1. **Generate the key, once:**

   ```powershell
   python tools/fw_keygen.py
   ```

   It writes the private key to `secret/fw_signing_key` (random, never printed, never overwritten: the tool refuses if the file exists) and the public key to `include/fw_public_key.h`, and prints the key's **fingerprint**, 16 hex digits. The status screen, the web page's Firmware page and `fw_update.py` show the same fingerprint, so you can see which key a device trusts.
2. **Commit `include/fw_public_key.h`.** It is public by design. The private key stays out of git (`secret/` is ignored).
3. **Back up `secret/fw_signing_key` now, outside this PC**: a password manager or an offline copy. Treat it like a root password.

What the key means:

- **Losing it**: no firmware the devices accept can be built again. Devices in the field keep running, but can only be changed over USB, with a new boot program and a new key. Back it up.
- **Leaking it**: anyone with the key and the device's web password (or access to the network path: the web page is plain HTTP) can install their own firmware. The devices cannot change their key over the network, so replacing a leaked key means a USB visit to every device.
- The web password alone installs nothing, and a file signed with another key is refused (`different key`) before it is written.

`tools/fw_keygen.py --force` replaces an existing key after you type `REPLACE`; it locks out every device built for the old key. Do not use it unless you mean to do USB visits.

### Field builds and development builds

- A normal build (`pio run -e pico`, `pio run -e pico -t upload`, the CI build and all tests) is a **development build**. It trusts the development key in `keys/dev`, whose private half is committed on purpose. **A device flashed with a development build accepts only development-signed files, and anybody who has this repository can sign for it.** Use development builds on the bench only.
- A **field build** trusts your key. Build the release files with:

  ```powershell
  python tools/fw_release.py --field
  ```

  It builds the firmware for both slots, signs both with `secret/fw_signing_key` (it stops if the key is missing, or does not match `include/fw_public_key.h`) and writes two files to `release/` (not in git):

  | File | Use |
  |---|---|
  | `rf-power-monitor-<version>.upd` | Network update: the web page's Firmware page and `tools/fw_update.py` |
  | `rf-power-monitor-<version>-usb.uf2` | USB install: boot program, the firmware in slot A, no firmware in slot B yet |

  Without `--field` the same command makes development-signed files.
- A field device never accepts a development-signed file, and a development device never accepts a field file. To move a device from one to the other, install the other kind's `-usb.uf2` over USB.

## Installing or recovering over USB

The first install of a device, a device with firmware older than 3.3.0 (its flash is laid out differently: the update needs the boot program), and a device that has no usable firmware slot (LED: 3 short blinks, 1 long, repeating) are installed over USB with the release's `-usb.uf2`:

1. Unplug USB, hold the **BOOTSEL** button on the module and plug USB in again. A drive called `RPI-RP2` appears.
2. Copy `rf-power-monitor-<version>-usb.uf2` to that drive. The device restarts after a few seconds. The settings in its LittleFS area are kept, since that area is not touched.
3. Check the serial status screen: `Firmware:` shows the version and slot A as *kept*, and `Firmware key:` the fingerprint from `fw_keygen.py` (a field build) or the development key's.

If the LED blinks 3 short, 1 long right after the copy, the copy ended before the whole file was written (Windows reports no error): the boot program is on the board, the firmware is not. Copy the file again, or write it with picotool, which reads it back: `picotool load -v rf-power-monitor-<version>-usb.uf2`, then `picotool reboot`.

**Use only the release's `-usb.uf2`.** PlatformIO also writes a plain `firmware.uf2`; it holds only the firmware image for slot A, **without the boot program**, so a device flashed with it does not start (the way back is to copy a `-usb.uf2` the same way). With PlatformIO, `pio run -e pico -t upload` sends the right full image over the cable, but it is a development build: for field devices always use the release's `-usb.uf2`.

After that, updates go over the network: see "Updating the firmware" in the [user manual](USER_MANUAL.md#updating-the-firmware).

## Checklist

- [ ] Mains wired by a qualified person, enclosure closed, supply fused upstream
- [ ] Green/red LEDs follow mains
- [ ] Device has an address (DHCP reservation or static)
- [ ] Community changed from `public`, hostname, contact and location set
- [ ] Trap destination set to the LibreNMS server
- [ ] Own web password set (or web page turned off)
- [ ] Device in LibreNMS as RF-Power-Monitor with its sensors
- [ ] 30 s outage: warning, no alert; 90 s outage: alert, then recovery
- [ ] Firmware key generated once, `secret/fw_signing_key` backed up outside the PC, `include/fw_public_key.h` committed
- [ ] Field devices installed from the release's `-usb.uf2` (not `firmware.uf2`); the status screen's `Firmware key:` matches the key's fingerprint
- [ ] Optional: update site running with an admin password, devices set to its URL and key, each on its Devices page
- [ ] Optional: NTP and syslog servers from DHCP or option 11; status screen `Time:` synced and `Syslog:` counting sent messages
- [ ] Board set up at the bench: label on the enclosure, status screen `Default web password: locked (on the label)`
