# RF-Power-Monitor rev 3: hardware reference

[Map](#board-map) · [Mains](#230-v-wiring) · [Power](#power) · [Ethernet](#ethernet-and-poe) · [Connectors](#connectors) · [Expansion headers](#expansion-headers) · [Buttons](#buttons) · [LEDs](#leds) · [Test points](#test-points) · [GPIO](#gpio-and-bus-addresses) · [Serial number](#serial-number-and-revision) · [Size](#size-and-mounting)

> **No rev 3 board has been built yet.** The voltages and currents here are design values, not measurements. Design, isolation and ordering: [README](../README.md). The other boards: [rev 2](../../rf-power-monitor-rev2/docs/hardware.md), [rev 2.1](../../rf-power-monitor-rev2.1/docs/hardware.md).

## Board map

![Connectors, buttons and main chips](img/board-map.svg)

Seen from above. The dashed red area carries 230 V.

PoE comes in at J2 → bridges D101 and D102 → controller U101 and transformer T101 → 5 V (VSYS) → overvoltage protection U9 → U1 → 3.3 V for everything else. U102 carries the voltage feedback back across the isolation. Ethernet data goes J2 → T1 → U3 (W5500) → U4 (RP2040). U5 is the 2 MB flash, U8 the temperature sensor. U6 and U7 detect mains.

## 230 V wiring

**Mains voltage kills. Only a qualified person may connect J4, with the supply switched off.** The board must be in a closed enclosure before the supply is switched on.

| J4 screw | Wire |
|---|---|
| nearest the bottom edge (pin 1) | L |
| nearest the right-hand mounting hole H3 (pin 2) | N |

The board is printed `230VAC L N` in one line, but the screws sit one above the other: use the table.

- 230 V AC, for sensing only. It draws about 1.2 mA and does not power the board.
- Fuse F1: T 1 A, 250 V AC, soldered. The supply must also be fused upstream.
- U6 (5 kVrms optocoupler) isolates mains from the rest. The mains side has not been high-voltage tested.
- The detector reports a loss about 30–50 ms after mains goes.

## Power

| Source | Input | Gives |
|---|---|---|
| PoE, J2 | 802.3af, 37–57 V, Class 1 (3.84 W) | 5.0 V on VSYS, designed for 0.5 A |
| USB-C, J1 | 5 V | about 4.3–4.6 V on VSYS, through D1 |

- The board draws about 0.13 A at 5 V (calculated), about 1.3 W at the switch.
- PoE and USB may be connected together: D1 keeps the PoE supply out of the USB port.
- U1 makes 3.3 V. Its absolute maximum input is **6 V**, so U9 sits between VSYS and U1: it holds U1's input at 5.55 V or less, and switches off when VSYS goes above about 7.6 V. The board then restarts when VSYS is normal again.
- U9 survives 20 V. D107 clamps short spikes on VSYS. U9 also limits the current to 590–710 mA.
- There are no supply jumpers or solder jumpers.

## Ethernet and PoE

10/100 Mbit/s, auto-negotiation. The W5500 cannot swap the pairs itself (no auto-MDIX); an ordinary switch port does that, so use a straight cable.

| RJ45 pin | Data | PoE |
|---|---|---|
| 1, 2 | transmit + and − | mode A |
| 3, 6 | receive + and − | mode A |
| 4, 5 | not used | mode B |
| 7, 8 | not used | mode B |

Both PoE modes work with either polarity. There is no surge protection on the data lines.

## Connectors

| Connector | Pins, from pin 1 | Use |
|---|---|---|
| J1 | USB-C | Serial menu (115200 baud), flashing and bench power |
| J2 | RJ45, shielded | Ethernet and PoE, [see above](#ethernet-and-poe) |
| J3, not fitted | SWCLK, GND, SWDIO | Debug probe, same order as on the Pico |
| J4 | L, N | 230 V AC, [see above](#230-v-wiring) |
| J5, not fitted | GND, 3.3 V, SDA, SCL | I²C, [see below](#expansion-headers) |
| J6, not fitted | 3.3 V, IN1, IN2, GND | Two inputs, [see below](#expansion-headers) |

Pin 1 has a square pad. On J3 and J6 it is on the left, **on J5 on the right**. J3, J5 and J6 have 2.54 mm pitch.

## Expansion headers

- **J5, I²C:** 3.3 V, on the same bus as the temperature sensor. The pull-ups (4.7 kΩ) are on the board. Keep off address 0x48 and keep cables short, 0.5 m at most. The order is the same as Qwiic. Some modules swap GND and VCC, so check yours.
- **J6, inputs:** IN1 is GP1, IN2 is GP3, each through 1 kΩ. **3.3 V at most.** Connect a door contact between IN and GND.
- The 3.3 V pins are the board's own supply, without a fuse. A short circuit there stops the board.
- The firmware does not use J6 or other devices on J5 yet.

## Buttons

| Button | Printed | Use |
|---|---|---|
| SW1 | BOOT | Hold while plugging in USB, or while pressing RESET with USB connected: the drive `RPI-RP2` appears for flashing |
| SW2 | RESET | Restarts the board. Settings are kept. |
| SW3 | FACTORY RESET | Hold for **10 seconds** until the status LED blinks fast: settings go back to their defaults |

**Never copy `firmware.uf2` to the `RPI-RP2` drive:** the board would not start. Use `firmware_full.uf2` or a release's `-usb.uf2`, see the [setup manual](../../../docs/SETUP_MANUAL.md#installing-or-recovering-over-usb).

## LEDs

![LEDs and test points](img/leds-testpoints.svg)

| LED | Printed | Meaning |
|---|---|---|
| D3, green | MAINS ON | mains is present. Works without the firmware. |
| D4, red | MAINS OFF | the board has power, but there is no mains |
| D2, blue | STATUS | off = **normal**. The patterns are below. |
| in J2 | | link, and activity |

There is no power LED. With 3.3 V present, D3 or D4 is always lit: **if both are dark, check the 3.3 V first** (TP3).

| Status LED D2 | Meaning |
|---|---|
| off | normal operation |
| slow blinking (2 Hz) | the factory reset button is being held |
| fast blinking | factory reset done, the board restarts |
| steady blinking, and the board does not answer | the flash could not be read at start-up |
| 3 short, 1 long, repeating | no valid firmware: install a `-usb.uf2` over USB |

## Test points

All on the top side.

### Logic side

Measure against GND, for example TP27.

| Test point | Signal | Expect |
|---|---|---|
| TP1 | USB 5 V (VBUS) | 4.75–5.25 V with USB |
| TP2 | 5 V supply (VSYS) | 4.89–5.12 V on PoE, about 4.3–4.6 V on USB |
| TP3 | +3.3 V | 3.33 V |
| TP4 | switch node of U1 | 0 V to the voltage on TP29, 1.5 MHz. Slower at light load. |
| TP5 | feedback of U1 | 0.59–0.61 V |
| TP6 | RP2040 core supply | 1.1 V |
| TP7 | W5500 analog supply (3V3A) | 3.3 V |
| TP8 | RP2040 crystal | 12 MHz |
| TP9 | W5500 crystal | 25 MHz |
| TP10 | W5500 reset | 3.3 V when running |
| TP11, TP16, TP17 | SPI to the W5500: SCK, MOSI, MISO | bursts, 0–3.3 V |
| TP18 | SPI chip select | 3.3 V, low during a transfer |
| TP12 | optocoupler output (SENSE) | below 0.8 V with mains, 3.3 V without |
| TP13 | MAINS_OK, to GP27 | 3.3 V with mains, 0 V without |
| TP14, TP15 | I²C: SDA, SCL | 3.3 V, short pulses every 2 s |
| TP25 | loop measurement point (FB_INJ) | as TP2 |
| TP27 | GND | 0 V |
| TP29 | 5 V after U9 (5V_PROT, printed `PROT`) | within 50 mV of TP2. **Never above 6 V.** 0 V with 5 V on TP2: U9 is off |

### PoE side

**This side is at PoE potential, up to 57 V, and isolated from GND.** Use a battery-powered meter or a differential probe. Never connect a scope's earth clip here.

| Test point | Signal | Measure against | Expect |
|---|---|---|---|
| TP19 | PoE input after the bridges (VPOS) | TP20 | port voltage minus about 1.5 V |
| TP20 | PoE minus (VNEG) | | |
| TP21 | supply of U101 (VDD) | TP22 | 4.9–5.5 V |
| TP22 | ground of the converter (VSS) | | |
| TP24 | control voltage (EROUT) | TP22 | 1–4 V, steady |
| TP28 | input current across R107, 1 Ω | TP22 | −0.03 to −0.11 V |

TP23 and TP26 do not exist. The full list of first-board measurements is in [design/tests.json](../design/tests.json).

## GPIO and bus addresses

| GPIO | Use |
|---|---|
| GP1, GP3 | J6: IN1, IN2 |
| GP4, GP5 | I²C SDA, SCL (I2C0) |
| GP16, GP17, GP18, GP19 | W5500: MISO, CS, SCK, MOSI (SPI0) |
| GP20, GP21 | W5500: reset, interrupt |
| GP22 | factory reset button, active low |
| GP24 | USB 5 V present |
| GP25 | status LED D2 |
| GP27 | mains detector, high = mains present |

The same pins as on rev 1.1, so the firmware is the same. The list the firmware uses is [include/pins.h](../../../include/pins.h).

| Bus | Address | Device |
|---|---|---|
| I2C0 | 0x48 | U8, TMP1075 temperature sensor |

## Serial number and revision

- The serial number is the unique ID of the flash chip, 16 hex digits. It cannot be changed. The status screen (menu option 1) and the label show it.
- The default hostname is `RF-Power-` and the last six digits of the MAC address.
- The board cannot tell rev 2 from rev 3 by itself. Store the revision once, at the bench: `python tools/bench_provision.py --revision 3`, or the hidden menu command `hwrev 3`. A factory reset keeps it.

## Size and mounting

- 100 × 64 mm, 1.6 mm thick, 4 layers. J2 sticks out 3.1 mm past the left edge.
- Four M3 holes (3.2 mm). Measured from the top left corner, in mm: (3.5, 60.5), (63.0, 60.5), (96.5, 3.5) and (96.5, 38.0).
- The highest parts are T101 (12.3 mm at most), J2 and J4. Outline, holes, J1, J2 and J4 are in the same places as on rev 2.
- The rev 1 case does not fit. There is no case for this board yet.
