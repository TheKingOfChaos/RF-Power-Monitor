# RF-Power-Monitor: hardware

What the firmware runs on, the boards, and which pin does what. The boards themselves are documented in their own READMEs: [carrier board rev 1.1](../hardware/pico-poe-mains-carrier/README.md), [rev 2](../hardware/rf-power-monitor-rev2/README.md), [rev 2.1](../hardware/rf-power-monitor-rev2.1/README.md) and [rev 3](../hardware/rf-power-monitor-rev3/README.md). Wiring, connectors, LEDs and test points: hardware reference for [rev 2](../hardware/rf-power-monitor-rev2/docs/hardware.md), [rev 2.1](../hardware/rf-power-monitor-rev2.1/docs/hardware.md) and [rev 3](../hardware/rf-power-monitor-rev3/docs/hardware.md).

| Board | RP2040 and W5500 | PoE | Overvoltage protection on 5 V | Status |
|---|---|---|---|---|
| Rev 1.1 | W5500-EVB-Pico-PoE module on a carrier | on the module | | in use |
| Rev 2 | on the board | WIZPoE-P1 plug-in module | no | built, in bring-up; do not use the WIZPoE-P1 for now |
| Rev 2.1 | on the board | WIZPoE-P1 plug-in module | yes | designed, not built |
| Rev 3 | on the board | on the board | yes | designed, not built |

## What you need

- Raspberry Pi Pico (RP2040) with a W5500 Ethernet module on SPI0, or the WIZnet **W5500-EVB-Pico-PoE**, which has both on one board (same pins) and is powered over PoE
- Mains detection circuit on GPIO27 (must be galvanically isolated, 3.3 V max)
- Factory reset push button from GPIO22 to GND
- USB cable for flashing and the serial menu (and for power without PoE)

## Carrier board

![Carrier board with the W5500-EVB-Pico-PoE soldered on](../hardware/pico-poe-mains-carrier/images/iso.png)

[hardware/pico-poe-mains-carrier/](../hardware/pico-poe-mains-carrier/README.md) is a 2-layer carrier PCB (KiCad 10, 80 x 51.5 mm) for the W5500-EVB-Pico-PoE; the module is soldered flat by its castellated edges or plugged into two 1x20 female headers. It carries the isolated mains detector: 230 VAC on a screw terminal, a T 1 A fuse, four 68 k 200 V resistors, an LTV-814S AC optocoupler (5 kVrms), an RC that bridges the zero crossings and a 74LVC1G14 Schmitt inverter driving GPIO27 (HIGH = mains present) and two LEDs (green = mains on, red = off, without firmware). It also has a TMP1075 temperature sensor on I2C0 and the factory reset button on GPIO22. Mains copper keeps at least 6.5 mm clearance and 6.4 mm creepage to the low-voltage side, enforced as DRC rules, with a slot under the optocoupler. Gerbers, BOM and placement files for JLCPCB, the schematic PDF and STEP/GLB models are in [hardware/pico-poe-mains-carrier/fab/](../hardware/pico-poe-mains-carrier/fab/README.md) and `3d/`; `tools/generate.py` generates the whole KiCad project.

How the carrier and the firmware fit together:

| | Carrier | Firmware |
|---|---|---|
| Mains detection | MAINS_OK on GP27, HIGH = present | GPIO27, HIGH = present: matches |
| W5500 | On the module, GP16-GP21 | `include/pins.h` GP16-GP21: matches |
| Power | PoE through the module, 3V3(OUT) feeds the carrier | No dependency |
| Temperature | TMP1075 on I2C0 (GP4 SDA, GP5 SCL, address 0x48) | `ambientTemperature` (63050.5), read every 2 s; absent without the carrier |
| Factory reset button | SW1 from GP22 to GND, below the module (board v1.1) | Reads GPIO22 with the internal pull-up, hold 10 s: matches |
| Mains loss timing | The RC holds the signal about 30-50 ms after mains is lost (bridges zero crossings) | The firmware sees the loss that much later, within the 80 ms [`.clinerules`](../.clinerules) allows from mains to detection |

## Rev 2 board (ordered 2026-11-07, first board in bring-up since 2026-12-17)

![RF-Power-Monitor rev2, 3D render](../hardware/rf-power-monitor-rev2/out/img/board-iso-left.png)

[hardware/rf-power-monitor-rev2/](../hardware/rf-power-monitor-rev2/README.md) is a single 2-layer board (100 x 64 mm, KiCad 10, designed with Adom AI Flow) that takes over everything from the W5500-EVB-Pico-PoE except the PoE stage: RP2040 with 2 MB flash (Pico core), W5500 with magnetics and RJ45, a TLV62569 3.3 V buck and USB-C. PoE stays the plug-in WIZnet WIZPoE-P1 module. The mains detector, TMP1075 and factory reset button are the rev 1 circuits, and the pin map is the same, so the firmware runs unchanged. JLCPCB fab and assembly files are in `out/fab/`. Ethernet and mains sense work on the first board.

**Do not connect a rev 2 board with a WIZPoE-P1 to a PoE port for now:** two boards stopped working when Ethernet was plugged in. The cause is not known. See the [bring-up table](../hardware/rf-power-monitor-rev2/README.md#bring-up).

## Rev 2.1 board (designed 2027-01-01, not built)

![RF-Power-Monitor rev2.1, 3D render](../hardware/rf-power-monitor-rev2.1/out/img/board-iso-left.png)

[hardware/rf-power-monitor-rev2.1/](../hardware/rf-power-monitor-rev2.1/README.md) is rev 2 with two additions: overvoltage protection on the 5 V supply (a TPS25200 eFuse and a TVS diode in front of the 3.3 V converter) and a 150 ohm load resistor, so that the WIZPoE-P1 gets its minimum load of 150 mA. Nothing else was moved or changed. The firmware has no rev 2.1 setting: store these boards as rev 2.

## Rev 3 board (designed, not built)

![RF-Power-Monitor rev3, 3D render](../hardware/rf-power-monitor-rev3/out/img/board-iso-left.png)

[hardware/rf-power-monitor-rev3/](../hardware/rf-power-monitor-rev3/README.md) has the isolated PoE power stage on the board (Si3404 and a flyback transformer) instead of the plug-in module, on 4 layers in the same size. It has the same overvoltage protection as rev 2.1, and two headers that are not fitted: I2C (J5) and two inputs (J6).

## Pin configuration

All assignments are in [include/pins.h](../include/pins.h).

| Pin | Function | Notes |
|---|---|---|
| GPIO16 | W5500 MISO | SPI0 RX |
| GPIO17 | W5500 CS | |
| GPIO18 | W5500 SCK | |
| GPIO19 | W5500 MOSI | SPI0 TX |
| GPIO20 | W5500 RST | Pulsed low at boot |
| GPIO21 | W5500 INT | Interrupt-driven receive |
| GPIO4 / GPIO5 | I2C0 SDA / SCL | TMP1075 on the carrier board, address 0x48 (ambient temperature) |
| GPIO1 / GPIO3 | Inputs IN1 / IN2 | Rev 3 only: J6 header (not fitted), 1k series resistors R42 / R43. Not used by the firmware yet |
| GPIO22 | Factory reset | Active low, internal pull-up |
| GPIO27 | Mains power detection | HIGH = power present, internal pull-down |
| LED | Onboard LED | Status / reset feedback |

How the firmware reads GPIO27 and GPIO22: [REFERENCE.md](REFERENCE.md#mains-power-monitoring) and [Factory reset](REFERENCE.md#factory-reset). Safety rules for the mains side: [README](../README.md#safety) and the carrier board's [isolation](../hardware/pico-poe-mains-carrier/README.md#isolation).
