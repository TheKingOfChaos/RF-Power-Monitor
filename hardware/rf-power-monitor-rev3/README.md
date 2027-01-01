# RF-Power-Monitor rev3

![RF-Power-Monitor rev3, 3D render from KiCad](out/img/board-top.png)

> **Status: designed, not built or ordered.** Every value below is a design limit, a calculation or a simulation. No rev3 board has been assembled or measured. Boards in use are [rev 1.1](../pico-poe-mains-carrier/README.md) and [rev 2](../rf-power-monitor-rev2/README.md). [Rev 2.1](../rf-power-monitor-rev2.1/README.md) is rev 2 with the same overvoltage protection.

Rev3 is [rev 2](../rf-power-monitor-rev2/README.md) with the PoE power stage on the board instead of the plug-in WIZnet WIZPoE-P1 module (brief: [design/brief.md](design/brief.md)):

- RP2040 with 2 MB QSPI flash (W25Q16JV) and a 12 MHz crystal, copied from the Raspberry Pi Pico, so **the firmware runs unchanged** (Arduino-Pico board `pico`, same pin map)
- W5500 Ethernet controller, 25 MHz crystal, HanRun HR601680 magnetics and a shielded RJ45 with link/activity LEDs
- **On-board isolated IEEE 802.3af powered device (Class 1):** two MB10S input bridges (mode A centre taps, mode B spare pairs), SMAJ58A TVS, Skyworks Si3404 PD controller and flyback switch, Pulse PA1260NLT transformer, SS34 rectifier, TLV431 + LTV-817 feedback, 5 V into VSYS
- **Overvoltage protection on VSYS:** a TPS25200 eFuse (U9) in front of the 3.3 V buck and an SMAJ6.0A TVS (D107) on VSYS, see [Overvoltage protection](#overvoltage-protection)
- TLV62569 1.5 MHz buck from VSYS (5 V) to 3.3 V; USB-C for the serial menu, flashing and bench power (VBUS to VSYS through a B5819W, as on the Pico)
- The rev 1 mains detector, TMP1075 and factory reset button, unchanged in function

100 x 64 mm, **4 layers** (JLC04161H-7628), 1.6 mm, black solder mask, ENIG, assembled by JLCPCB (157 placed parts, 85 BOM lines, all with LCSC numbers). Designed with Adom AI Flow in KiCad 10. Wiki page: [wiki.adom.inc/thekingofchaos/rf-power-monitor-rev3](https://wiki.adom.inc/thekingofchaos/rf-power-monitor-rev3).

| Top | Bottom |
|---|---|
| ![Top, isometric](out/img/board-iso-left.png) | ![Bottom](out/img/board-bottom.png) |

## Rev 2 against rev 3

| | Rev 2 | Rev 3 |
|---|---|---|
| PoE | WIZPoE-P1 plug-in module (U2) on two 1x4 sockets, fitted by hand | On the board: U101 Si3404, T101 PA1260NLT, assembled by JLCPCB (T101 consigned) |
| Layers | 2 | 4: In1 logic GND / PoE VSS, In2 +3V3 / PoE VNEG |
| PoE side to logic | Inside the module | 1500 Vrms: T101, U102 (5 kVrms opto), 2 kV Y-capacitor pairs C112-C115; logic copper keeps 2 mm from the PoE side on every layer |
| Overvoltage on VSYS | No protection: U1 is connected directly to VSYS | U9 (TPS25200) and D107 (SMAJ6.0A) protect U1 |
| Outline, mounting holes, J1 / J2 / J4 | 100 x 64 mm, M3 at (3.5, 60.5), (63.0, 60.5), (96.5, 3.5), (96.5, 38.0) | The same, so a rev 2 case fits |

Everything else (RP2040, W5500, USB-C, mains sense, TMP1075, buttons, LEDs, pin map) is as in rev 2.

## PoE power stage

| | Value | Source |
|---|---|---|
| Input | 37-57 V (802.3af), converter runs down to 30 V (Si3404 UVLO) | `design/calcs.json` |
| Class | 1 (RCLASS 133 ohm), 3.84 W at the PD | |
| Output | 5.0 V into VSYS, designed for 0.5 A (the board draws about 0.13 A) | |
| Switching | Flyback, about 195 kHz, DCM at full load | |
| Input power, typical | about 1.3 W (about 62 % efficient at the typical load) | |
| Switch node peak | 95 V calculated, 92 V simulated at 57 V (limit 102 V, 85 % of 120 V) | `design/sim/flyback_tran.json` |
| Output ripple | 40 mV calculated, 13 mV simulated | |
| Parts cost | about 4.2 EUR per board (5.5 EUR with the transformer from Mouser), plus about 13 EUR JLCPCB Extended-part fees per order | |

The values follow Skyworks' SI3404FB5V3KIT (UG485). U101's NC pins are tied to VNEG with the exposed pad, as datasheet table 5.1 asks. The loop is not tuned on hardware yet: R109 (10 ohm) is the loop injection point for a Bode measurement, and R115/C111 (EROUT RC, not fitted) leave room to change the compensation on the bench.

## Overvoltage protection

U1 (TLV62569) survives at most 6 V on its input, and everything on the board runs from it. VSYS therefore goes through U9 (TPS25200DRVR) before it reaches U1, on the net `5V_PROT`:

| VSYS | U9 | U1's input |
|---|---|---|
| up to about 5.25 V | on, about 0.07 ohm | VSYS (at most 5.13 V from the flyback) |
| about 5.4 to 7.6 V | clamps | 5.25-5.55 V |
| above 7.6 V (6.8-8.45 V) | switches off | 0 V, the board restarts when VSYS is normal again |

- U9's input survives 20 V. D107 (SMAJ6.0A) clamps short spikes on VSYS to 10.3 V at its rated pulse current.
- U9 also limits the current to 590-710 mA (R44 = 150 k). R45 (300 k) keeps its enable pin below its 7 V limit.
- USB power enters VSYS through D1, so it is protected too.
- D107 is not a continuous clamp: if the flyback stays above about 6.7 V, D107 conducts and heats up until the supply is removed.
- The clamp is not instant. U9 turns off in 0.6 us (typical). VSYS can only rise at about 0.035 V/us, because the flyback charges the capacitors C107-C109, C1 and C2, which is slow enough (`design/calcs.py`). TI shows peaks above 6 V for a 1 V/us ramp.
- Calculated from the datasheets, not measured.

## Firmware

The firmware is the same: the pins match [include/pins.h](../../include/pins.h).

| GPIO | Function | GPIO | Function |
|---|---|---|---|
| GP16 | W5500 MISO (SPI0) | GP4 / GP5 | I2C0 SDA / SCL, TMP1075 at 0x48 |
| GP17 | W5500 CS | GP22 | Factory reset (SW3 to GND, hold 10 s) |
| GP18 | W5500 SCK | GP24 | VBUS sense (as on the Pico) |
| GP19 | W5500 MOSI | GP25 | Status LED (D2) |
| GP20 | W5500 RST | GP27 | MAINS_OK, HIGH = mains present |
| GP21 | W5500 INT | GP1 / GP3 | Inputs IN1 / IN2 on J6 (through R42 / R43, 1 k; not used by the firmware yet) |

GP29 (ADC3) is not connected: the Pico's VSYS/3 divider was left out. The firmware does not read it.

The firmware cannot tell rev 2 from rev 3 by itself. Store the revision once at the bench (`tools/bench_provision.py --revision 3`, or the hidden menu command `hwrev 3`; firmware 3.8.0 and later): SNMP (entPhysicalHardwareRev), the label and the update site then show it.

J5 and J6 are expansion headers, not fitted; the firmware does not use J6's inputs yet.

Flash it like a Pico: hold BOOTSEL (SW1) while plugging in USB-C, or let `pio run -e pico -t upload` reset it into the bootloader. SWD is on J3 (not fitted). Reset is SW2.

## Connectors

For wiring, LEDs, test points and a board map, see the [hardware reference](docs/hardware.md).

Positions are in mm from the board's top-left corner.

| Ref | Connector | Position | Signals |
|---|---|---|---|
| J2 | RJ45 8P8C, shielded, LEDs (Kinghelm KH-RJ45-56-8P8C-D) | 7.9, 11.5, left edge | 10/100 Ethernet, PoE mode A and B. Its front sticks out 3.1 mm past the edge, to pass through the case wall |
| J1 | USB-C (HRO TYPE-C-31-M-12), USB 2.0 device | 95.6, 21.0, right edge | VBUS, D+, D-, CC1/CC2 5.1 k |
| J4 | 2-pole screw terminal, 5.08 mm, 250 VAC | 93.5, 52.0, right edge | 230 VAC L, N (mains sense only) |
| J3 | SWD, 1x3 2.54 mm, not fitted | 78.8, 10.0 | 1 SWCLK, 2 GND, 3 SWDIO (Pico order) |
| J5 | I2C, 1x4 2.54 mm, not fitted | 39.95-32.33, 61.2, bottom edge (pin 1 on the right) | 1 GND, 2 +3V3, 3 SDA (GP4), 4 SCL (GP5) (Qwiic order). The TMP1075's bus, with its 4.7 k pull-ups R40/R41; keep cables short (I2C is for about 0.5 m at most) and avoid address 0x48 |
| J6 | Inputs, 1x4 2.54 mm, not fitted | 86.0-93.62, 32.5, right side below J1 | 1 +3V3, 2 IN1 (GP1), 3 IN2 (GP3), 4 GND. 1 k series resistors R42/R43 on the board side. A door contact goes from IN to GND with the RP2040's internal pull-up |

Mounting: 4x M3 (3.2 mm) at (3.5, 60.5), (63.0, 60.5), (96.5, 3.5) and (96.5, 38.0). The tallest parts are T101 (12.3 mm max), J2 and J4.

## Isolation

| Boundary | Clearance | Creepage | How |
|---|---|---|---|
| 230 VAC mains sense to everything else | 6.5 mm | 6.4 mm | Rev 1 rules, as DRC rules in `kicad/rf-power-monitor-rev3.kicad_dru`; 5 kVrms optocoupler (U6 LTV-814S); routed slot under U6; no copper pour in the mains area; silkscreen frame with a hazardous-voltage warning |
| PoE side (RJ45, line windings, bridges, Si3404 primary) to logic | 2.0 mm | | 1500 Vrms (802.3 clause 33.4.1): T101 PA1260NLT 1500 Vrms, U102 LTV-817 5 kVrms, Y-capacitors as series pairs of 1 nF 2 kV; Bob Smith termination to chassis |

The mains loop is fused (F1, T 1 A 250 VAC) and carries about 1.2 mA. Wiring to mains must be done by a qualified person, the board must sit in a closed enclosure, and the supply must be fused upstream. Neither boundary has been hipot tested.

## Known limits

- **HR601680 is not a PoE-rated transformer.** Its centre taps carry the mode A PoE current, about 40 mA DC here (802.3af allows 350 mA per pair): low risk, but outside its rating.
- **The flyback is calculated and simulated only** (own behavioural ngspice model, `design/sim/`). Measure the loop, the switch node and the 802.3af detection and classification on the first board (`design/tests.json`).
- **RP2040 exposed pad:** it is the chip's main ground. It has 2 vias (0.3 mm hole) to the In1 ground plane, in the gap between the paste openings, plus two traces to ground vias beside the package. More vias would need the +3V3, USB and VBUS_SENSE traces under the chip on the bottom layer rerouted.
- **T101 (PA1260NLT)** has no JLCPCB stock (2026-11-28 and 2026-12-06): buy about 30 from Mouser (939 in stock on 2026-12-06) or DigiKey (799) and send them to JLCPCB as consigned parts. The other 80 BOM lines of that date had stock for 30 boards on 2026-12-06; the 4 added with the overvoltage protection had stock on 2027-01-01.
- No TVS diodes on the Ethernet data lines, USB or mains connectors (D103 protects the PoE input only); no EMC or safety testing.
- The rev 1 case does not fit; a new case is still to be made.

## Design checks

Run on the saved board and schematic on 2027-01-01:

- ERC: 0 errors, 1 warning (R102's footprint link).
- DRC (KiCad 10, with the schematic compared): 0 errors, 0 unconnected. Warnings: U6 and U102 differ from their library footprints; the 9 diodes differ from their library footprints because of the cathode bars (updating footprints from the library removes the bars: run `cathode_bars.py` again), and R102's library name.
- Schematic parity: warnings only, none a wrong connection: a schematic field ("Note") the footprints do not carry, pins the schematic marks unconnected that have no net on the board (spare RP2040 GPIOs, W5500 reserved pins, NC pins, T101's unused aux winding), and U5's footprint library name.
- Polarity marks on the silkscreen: a pin 1 dot by every chip and transformer, a cathode bar on every diode and LED (`kicad/tools/pin1_dots.py`, `cathode_bars.py`).
- The back silkscreen has the TKOC chip logo (10 mm, [hardware/tools/back_logo.py](../tools/back_logo.py)), added 2027-01-01.
- Pinouts checked against the datasheets: PA1260NLT winding phasing (dots on pins 3 and 8/7), Si3404, MB10S, TLV431 DBZ, LTV-817, LTV-814, diode directions.
- The Gerbers in `out/fab/` match the saved board; the copper pours are filled.
- Calculations in `design/calcs.json` (`design/calcs.py`, all checks pass), simulations in `design/sim/` (buck and flyback, ngspice).
- Current, heat and EMC (Adom Fields, 2027-01-01): highest temperature rise 29 C in still air (budget 60 C), highest current density 54 A/mm2. Conducted emissions: 1.8 dB below the limit at 3 MHz, +/- 4 dB, before the overvoltage protection was added. U9 then lowers the buck's 3 MHz noise on VSYS by a calculated 8-12 dB. Adom Fields itself reports 6.8 dB over the limit now, because it treats `5V_PROT` as if it were the cable and leaves out U9 and the VSYS capacitors. Measure it on the first board.

![Calculated temperature rise in still air](out/img/fields.png)

- Bring-up measurements to take on the first board (rails, PoE detection and class, flyback, crystals, W5500, mains sense, LEDs): `design/tests.json`.

## Datasheets

Every part on the board, one PDF per datasheet (passives share their series datasheet), downloaded from LCSC/JLCPCB on 2026-12-06 (TPS25200: from TI on 2027-01-01), in [design/datasheets/](design/datasheets/) here and on the [wiki page](https://wiki.adom.inc/thekingofchaos/rf-power-monitor-rev3).

| Datasheet | Used for |
|---|---|
| [Korean Hroparts TYPE-C-31-M-12](design/datasheets/TYPE-C-31-M-12.pdf) | J1 |
| [Uniroyal thick film chip resistors (0402 to 1206)](design/datasheets/Uniroyal-thick-film-chip-resistors.pdf) | 43 resistors, 25 values |
| [Slkor B5819W SL](design/datasheets/B5819W-SL.pdf) | D1 |
| [Yageo RC_L chip resistors](design/datasheets/Yageo-RC_L-chip-resistors.pdf) | 14 resistors, 7 values |
| [Samsung CL series MLCC](design/datasheets/Samsung-CL-MLCC.pdf) | 42 capacitors, 10 values |
| [Texas Instruments TLV62569DBVR](design/datasheets/TLV62569DBVR.pdf) | U1 |
| [Texas Instruments TPS25200DRVR](design/datasheets/TPS25200DRVR.pdf) | U9 |
| [Sunlord SWPA3015S2R2MT](design/datasheets/SWPA3015S2R2MT.pdf) | L1 |
| [Kinghelm KH-RJ45-56-8P8C-D](design/datasheets/KH-RJ45-56-8P8C-D.pdf) | J2 |
| [HanRun HR601680](design/datasheets/HR601680.pdf) | T1 |
| [MDD MB10S-50MIL](design/datasheets/MB10S-50MIL.pdf) | D101, D102 |
| [SMAJ series 400 W TVS](design/datasheets/SMAJ-series-TVS.pdf) | D103, D104, D107 (3 values) |
| [Sunlord GZ1608 ferrite beads](design/datasheets/Sunlord-GZ1608-ferrite-beads.pdf) | FB1, FB101, FB102 (2 values) |
| [Skyworks Si3404-A-GMR](design/datasheets/Si3404-A-GMR.pdf) | U101 |
| [PDC FS32X106K101EGG (10 µF 100 V 1210)](design/datasheets/FS32X106K101EGG.pdf) | C103, C104 |
| [Pulse PA1260NLT](design/datasheets/PA1260NLT.pdf) | T101 |
| [M7 rectifier (M1-M7, SMA)](design/datasheets/M7.pdf) | D105 |
| [SS34 Schottky (SS32-SS3200, SMA)](design/datasheets/SS34.pdf) | D106 |
| [Texas Instruments TLV431AIDBZR](design/datasheets/TLV431AIDBZR.pdf) | U103 |
| [Lite-On LTV-817S-TA1-C](design/datasheets/LTV-817S-TA1-C.pdf) | U102 |
| [Fenghua general series MLCC (incl. 2 kV 1206/1808)](design/datasheets/FH-general-MLCC.pdf) | 12 capacitors, 5 values |
| [Yageo CC X7R MLCC (CC0603KRX7R0BB103)](design/datasheets/CC0603KRX7R0BB103.pdf) | C5, C6, C7, C8 |
| [WIZnet W5500](design/datasheets/W5500.pdf) | U3 |
| [YXC X322525MOB4SI](design/datasheets/X322525MOB4SI.pdf) | Y1 |
| [Raspberry Pi RP2040](design/datasheets/RP2040.pdf) | U4 |
| [Abracon ABM8-272-T3](design/datasheets/ABM8-272-T3.pdf) | Y2 |
| [Winbond W25Q16JVSNIQ](design/datasheets/W25Q16JVSNIQ.pdf) | U5 |
| [XKB TS-1187A-B-A-B](design/datasheets/TS-1187A-B-A-B.pdf) | SW1, SW2, SW3 |
| [Everlight 19-217/BHC-ZL1M2RY/6T](design/datasheets/19-217-BHC-ZL1M2RY-6T.pdf) | D2 |
| [Kangnex WJ500V-5.08-2P](design/datasheets/WJ500V-5.08-2P.pdf) | J4 |
| [SETfuse SCT1032T1A250V](design/datasheets/SCT1032T1A250V.pdf) | F1 |
| [Lite-On LTV-814S-TA1](design/datasheets/LTV-814S-TA1.pdf) | U6 |
| [Samsung CL10B105KB8NQNC](design/datasheets/CL10B105KB8NQNC.pdf) | C43 |
| [Texas Instruments SN74LVC1G14DBVR](design/datasheets/SN74LVC1G14DBVR.pdf) | U7 |
| [Kento KT-0805G green LED](design/datasheets/KT-0805G.pdf) | D3 |
| [NCD0805R1 red LED](design/datasheets/NCD0805R1.pdf) | D4 |
| [Texas Instruments TMP1075DR](design/datasheets/TMP1075DR.pdf) | U8 |

## Files

| Path | Contents |
|---|---|
| `kicad/` | KiCad 10 project: `rf-power-monitor-rev3.kicad_pro`, `.kicad_sch`, `.kicad_pcb`, `.kicad_dru` |
| `kicad/lib/` | Project symbols and footprints (`RFPM_Rev2`, name kept from rev 2) and the board's parts library (`pcm/`, with 3D models) |
| `kicad/tools/` | `gen_sch.py` (schematic from `design/netlist.json`), `fab.sh` (fab files), `images.sh` (pictures), helpers |
| `design/` | Brief, requirements, netlist (`netlist.py` writes `netlist.json` and `bom.csv`), BOM with LCSC numbers and stock (2026-11-28), calculations, simulations, part checks, supply risk, bring-up tests |
| `design/datasheets/` | Datasheet of every part (37 PDFs, see Datasheets) |
| `out/fab/` | Gerbers (zip), JLCPCB BOM and CPL, schematic PDF: see its [README](out/fab/README.md) for the order settings |
| `out/3d/` | 3D model as GLB with solder mask, silkscreen and pads (Z-up and quantized: `kicad/tools/glb_zup.py`, `glb_quantize.py`), and the STEP zipped (`rf-power-monitor-rev3-step.zip`) |
| `out/img/` | Renders: top, bottom, isometric, schematic, and the calculated temperature rise (`fields.png`, 2027-01-01) |
| `aiflow/` | AI Flow spec and placement moves |

The schematic is generated: change `design/netlist.py`, run it, then `python3 kicad/tools/gen_sch.py`; do not edit the `.kicad_sch` by hand. The routed board is edited in KiCad. After any change to the board, save it and run `bash kicad/tools/fab.sh` and then `bash kicad/tools/images.sh` from this folder (needs `kicad-cli`, `zip` and `pdftoppm`, e.g. in WSL).

AI Flow's working files (`aiflow-run/`, board iterations, field solves, logs) stay out of git; see `.gitignore`.

## Ordering

Upload `out/fab/rf-power-monitor-rev3-gerbers.zip` to JLCPCB with **4 layers**, stackup JLC04161H-7628, 1.6 mm, 1 oz outer copper, black solder mask, white silkscreen, ENIG, minimum via hole 0.2 mm (U101's exposed-pad vias and 2 beside it), and the BOM and CPL for assembly. J3 (SWD), J5 (I2C) and J6 (inputs) are not assembled. T101 is a consigned part (see Known limits). Check the stock again at order time, and check the rotation of J1 (USB-C), J2 (RJ45) and T101 in JLCPCB's placement preview.
