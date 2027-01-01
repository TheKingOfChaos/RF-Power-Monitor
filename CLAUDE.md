# RF-Power-Monitor

Raspberry Pi Pico (RP2040) with a W5500 Ethernet module: a mains power monitor read over SNMP v1/v2c (traps, IF-MIB counters, CPU and ambient temperature; LibreNMS definitions in `librenms/`), configured over a USB serial menu. The version is in `include/version.h`; record changes in `CHANGELOG.md`.

The project rules are in `.clinerules` and apply to all work here, including its testing rules:

@.clinerules

## Commands

`pio` is not on PATH: use `%USERPROFILE%\.platformio\penv\Scripts\pio.exe`.

| Task | Command |
|---|---|
| Build firmware | `pio run -e pico` |
| Flash firmware | `pio run -e pico -t upload` (sends `firmware_full.uf2`: boot program + slot A) |
| Release files | `python tools/fw_release.py [--field]` (both slots, signed: `release/*.upd` and `*-usb.uf2`) |
| Update a device | `python tools/fw_update.py <file.upd> <host>...` (password from `RFPOWER_WEB_PASSWORD`) |
| Bench program (GUI) | `python tools/rf_power_bench.py` (`--self-test`, `--dev`); build `python scripts/build_bench_app.py` (Windows) / `wsl -d Ubuntu-24.04 -- bash scripts/build_bench_app.sh` (Linux) → `dist/`; docs/SETUP_MANUAL.md "Bench program" |
| Set up a new board | `python tools/bench_provision.py` (BOOTSEL; `--no-flash`, `--reprint`; update site URL and key from `secret/bench.ini`, never print it; docs/SETUP_MANUAL.md "Bench setup of a new board"; output in gitignored `bench/`) |
| Firmware tests | `RFPOWER_FW_UPDATE_TEST=1` and the HIL `test_fw_update.py` (docs/TESTING.md), tool tests `python -m unittest discover -s test/tools` |
| Unit tests (PC) | `pio test -e native` |
| On-device tests | `pio test -e pico` (replaces the firmware, reflash afterwards) |
| HIL tests | `%USERPROFILE%\.platformio\penv\Scripts\python.exe -m unittest discover -s test/hil -v` |
| Sanitizers | `wsl -d Ubuntu-24.04 -- bash scripts/sanitize.sh` (after `pio test -e native`) |
| Fuzzing | `wsl -d Ubuntu-24.04 -- bash scripts/fuzz.sh [seconds] [harness...]` (clang; harnesses in `test/fuzz`, failing inputs in `.pio/fuzz/crashes`) |
| SNMP vs net-snmp, no hardware | `wsl -d Ubuntu-24.04 -- bash scripts/host_agent_check.sh` |
| SNMP HIL only | `... python.exe -m unittest discover -s test/hil -p "test_snmp.py" -v` |
| Update site | tests `python -m unittest discover -s update-server/tests`; run `docker compose up -d --build` in `update-server/` (port 8071); HIL `RFPOWER_UPDATE_SERVER_TEST=1` `test_update_server.py` |

Details and setup are in `docs/TESTING.md`.

`platformio.ini` has `default_envs = pico`. **Never put `firmware.uf2` on a BOOTSEL drive** (it has no boot program and the device will not start): use `firmware_full.uf2` or a release `-usb.uf2`. `pio test -e pico` replaces the firmware: reflash with `pio run -e pico -t upload` afterwards, so the device runs from slot A behind the boot program, kept.

## Build notes

- lwIP is compiled from source with the core's `lwipopts.h` plus our `build_flags`, so lwIP options can be set in `platformio.ini`; options the core's file sets without `#ifndef` (`LWIP_STATS`, for the MIB-II counters) are overridden in `include/lwipopts.h`, which `#include_next`s the core's (IPv6, `MEMP_NUM_SYS_TIMEOUT`, `LWIP_IPV6_FRAG=0`, `LWIP_IPV6_NUM_ADDRESSES=4`, `SO_REUSE=1` and the hook file `include/lwip_hooks.h` are; the comments there say why).
- Each core has its own 8 KB stack (`core1_separate_stack` in `src/main.cpp`); the status screen and a HIL test watch core 0's headroom.
- A firmware hang takes USB serial with it: use the `RFPOWER_DIAG` build (docs/TESTING.md) before asking the user for BOOTSEL.

## Working with the hardware

- Pico on `COM16`, 115200 baud. The firmware waits up to 3 s for a terminal, and needs DTR set to print.
- If upload or tests fail with "Access denied" on COM16, PuTTY is probably open. Ask the user to close it; do not kill it.
- snmpwalk/snmpget are in WSL: `wsl -d Ubuntu-24.04 -- snmpwalk -v1 -c public <ip>`.

## Layout

- `src/`: firmware entry (`main.cpp`), serial menu (`cli.cpp`), factory reset
- `lib/cli_input` (pure): the serial menu's line editor (printable only, CR LF, backspace, overflow refuses the line, `*` echo) and each prompt's input rule with its message; `src/cli.cpp` keeps the state machine and the serial port
- `include/pins.h`: all GPIO assignments
- `lib/netconfig`, `lib/settings_codec`: pure C++, host tested
- `lib/settings`: LittleFS A/B storage on top of `settings_codec`
- `lib/snmp_ber`: BER codec and OIDs (pure, host tested, sanitizer checked)
- `lib/snmp_agent`: SNMP v1/v2c messages, MIB table, request handling, traps (pure); `src/snmp_service.cpp` runs it on UDP 161. MIB docs in `docs/MIB.md`
- `lib/cpu_load` (pure): one-minute processor load per core (hrProcessorLoad); `src/host_stats.cpp` measures both cores, RAM, LittleFS and the serial number for HOST-RESOURCES-MIB and ENTITY-MIB
- `lib/if_stats` (pure): frame counting and PHY decoding; `src/net_stats.cpp` hooks the lwIP netif and reads the W5500 PHY; `src/cpu_temp.cpp` reads the RP2040 temperature; `lib/tmp1075` (pure) and `src/ambient_temp.cpp` read the carrier's TMP1075 on I2C0
- `lib/power_monitor` (pure: mains debouncer, 60 s mains alarm, reset button) and `lib/mains_input` (GPIO27 on core 1, `setup1()`/`loop1()` in `main.cpp`); `src/factory_reset.cpp` samples GPIO22 on core 1
- `lib/dhcp6_client` (pure): stateful DHCPv6 (one IA_NA, RFC 8415): messages, frames, router-advertisement flags, client state machine; `src/dhcp6_service.cpp` runs it, sending and receiving frames around lwIP (whose stateless DHCPv6 owns UDP 546) via the `src/net_stats.cpp` hooks. HIL test network in `test/hil/dhcp6/` (unicast RA + Kea in WSL as root, opt-in `RFPOWER_DHCP6_TEST=1`)
- `lib/watchdog_logic` (pure): core 1 heartbeat check and restart count; `src/watchdog.cpp` runs the hardware watchdog (8 s, fed by core 0 only while core 1 is alive; hidden menu commands `stall0`/`stall1` for its HIL test)
- `lib/access_control` (pure): SNMP rate limiter and access log, keyed by `SourceKey` (full IPv4 or IPv6 address, 128 bits; `src/source_key.h`)
- `lib/dhcp_option` (pure): asks for and reads DHCP option 224 (trap destination) by editing/reading frames in `src/net_stats.cpp`
- `lib/lldp` (pure): LLDP frames built and parsed, the one neighbour (TTL), send timing; `src/lldp_service.cpp` reads the switch's frames in the `src/net_stats.cpp` input hook, sends with `netStatsSendFrame()`, feeds the status screen, web page and LLDP-MIB (`lldpServiceSnmpState`) (hidden menu command `lldpdump`). HIL `test/hil/test_lldp.py` reads the switch's neighbour list over its serial console (`test/hil/switch_console.py`)
- `lib/web_ui` (pure): web page HTTP parser, login/sessions, pages; `src/web_service.cpp` serves it on TCP 80 (non-blocking); `src/stack_watch.cpp` core 0 stack high-water mark; `src/hostname.cpp` hostname (= sysName) for DHCP and mDNS; `src/ipv6_static.cpp` static IPv6 address and gateway (lwIP `LWIP_HOOK_ND6_GET_GW`)
- `hardware/pico-poe-mains-carrier/`: carrier PCB (KiCad 10) for the W5500-EVB-Pico-PoE; generated by its `tools/generate.py` (hand edits in KiCad are overwritten), its own README documents circuit and isolation
- `hardware/rf-power-monitor-rev2/`: rev 2 single board (RP2040 + W5500 on the board, WIZPoE-P1 plug-in PoE module; designed with Adom AI Flow, ordered 2026-11-07; first board brought up 2026-12-17, runs 3.8.0, Ethernet and mains sense work; two boards with a WIZPoE-P1 died when Ethernet was plugged in, cause unknown, README "Bring-up"). Same pin map, firmware unchanged. Schematic generated from `design/netlist.json` by `kicad/tools/gen_sch.py`; the routed board is edited in KiCad, then `kicad/tools/fab.sh`. AI Flow's `aiflow-run/` stays out of git
- `hardware/rf-power-monitor-rev2.1/`: rev 2 plus overvoltage protection on VSYS (U9 TPS25200, D107) and load resistor R46 for the WIZPoE-P1; designed 2027-01-01, not built; stored as `hwrev 2`. `hardware/rf-power-monitor-rev3/`: PoE power stage on the board, 4 layers, same protection; not built. `hardware/tools/board_drawings.py [2|2.1|3]` draws the board maps in each `docs/img/`
- CI: `.github/workflows/tests.yml` runs native tests, sanitizers, net-snmp check and the firmware build
- `boot/`: our boot program (flash start, own build by `scripts/build_boot.py`): verifies a slot's Ed25519 signature, picks the slot from the boot record, falls back after 3 crashes. `lib/fw_image` (slot header, verification), `lib/fw_update` (boot record, boot decision, update receiver, trial monitor; all pure), `lib/monocypher` (vendored), `src/fw_update_service.cpp` (upload to the other slot, trial, rollback, web/SNMP/serial status). `scripts/slot_build.py` links the firmware for slot A (`pico`, 0x10000) or slot B (`pico_b`, 0xE7000) and builds `firmware_full.uf2`
- `tools/`: `fw_keygen.py` (field key in `secret/fw_signing_key`, public key `include/fw_public_key.h`; never run it without being asked, never overwrite), `fw_release.py`, `fw_update.py`, `fwtool.py`, `bench_provision.py` with `bench_device.py`, `bench_label.py`, `bench_log.py` (bench setup and the 40 x 40 mm label; fonts in `fonts/`), `fwsign/` (host signing program built from the device's Monocypher code). `keys/dev/` is the committed development key: normal builds trust it, field builds (`RFPOWER_FW_KEY=field`, `fw_release.py --field`) trust the field key
- `lib/bench_info` (pure): the `benchinfo` block for the bench tool; `lib/web_ui` `default_password.h` (pure): the default web password's two copies (`data/web_default.txt`, `_b.txt`), the bench lock (`data/web_default.lock`) and the lost marker (`data/web_default.lost`), loaded at boot before Ethernet. Hidden menu commands `benchinfo`, `pwlock`, `pwunlock`, `updatedefault` (option 10 kept as the bench default in `data/update_default_*.json`, restored by a factory reset). HIL `test/hil/test_bench.py`
- `lib/hw_revision` (pure): the board revision (entPhysicalHardwareRev, `benchinfo`): known boards, the stored copies' rules, the GP29 VSYS-divider fallback (rev 1.1 vs rev 2/3); `lib/settings` `hw_revision_store.h` (`data/hw_revision.txt`, `_b.txt`, kept by a factory reset), `src/hw_revision_service.cpp`. Hidden menu command `hwrev [1.1|2|3|auto]`; `tools/bench_provision.py --revision` stores it
- `lib/update_client` (pure): update site check-in format and keyed BLAKE2b MACs, URL and HTTP response parsing, check-in timing, update settings codec, download decisions; `src/http_fetch.cpp` (non-blocking HTTP on lwIP raw TCP, 2-segment window), `src/update_service.cpp` (check-ins, downloads into `fw_update_service`); URL and key in their own A/B files (`lib/settings` `update_settings_store.h`); DHCP option 225 in `src/net_stats.cpp`. Hidden menu commands `checkin`, `fetchtest <url>`
- `update-server/`: the update site (Python stdlib, Docker, port 8071): device list, admin login, releases, assignments, shared key; `tests/vectors.json` shared with `test/native/test_update_protocol`
- `test/native`, `test/embedded`, `test/hil`, `test/tools`: the four test layers; `test/fuzz`: libFuzzer harnesses for the parsers of network and flash input (`scripts/fuzz.sh`, seeds from `make_seeds.py`)
