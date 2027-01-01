# RF-Power-Monitor rev2.1

![RF-Power-Monitor rev2.1, 3D render from KiCad](out/img/board-top.png)

> **Status: designed, not built or ordered (2027-01-01).** Every value below is a design limit, a calculation or a simulation. No rev 2.1 board has been assembled or measured.

Rev 2.1 is [rev 2](../rf-power-monitor-rev2/README.md) with overvoltage protection on the 5 V supply and a load resistor for the PoE module. Nothing from rev 2 was moved or removed, so connectors, mounting holes, pin map and firmware are the same. It was made after two rev 2 boards with a WIZPoE-P1 stopped working when Ethernet was plugged in. **The cause is not proven**, so this is a precaution, not a confirmed fix.

- RP2040 with 2 MB QSPI flash (W25Q16JV) and a 12 MHz crystal, copied from the Raspberry Pi Pico, so **the firmware runs unchanged** (Arduino-Pico board `pico`, same pin map)
- W5500 Ethernet controller, 25 MHz crystal, HanRun HR601680 magnetics and a shielded RJ45 with link/activity LEDs
- WIZPoE-P1 isolated IEEE 802.3af PD module (5 V), fed from the transformer centre taps (mode A) and the spare pairs (mode B), plugged into two 1x4 2.54 mm sockets or soldered
- **Overvoltage protection on VSYS:** a TPS25200 eFuse (U9) in front of the 3.3 V buck and an SMAJ6.0A TVS (D107) on VSYS, see [Overvoltage protection](#overvoltage-protection)
- **Load resistor R46** (150 ohm, 1206) on VSYS, so the board draws more than the WIZPoE-P1's minimum load
- TLV62569 1.5 MHz buck from 5 V to 3.3 V; USB-C for the serial menu, flashing and bench power (VBUS to VSYS through a B5819W, as on the Pico)
- The rev 1 mains detector, TMP1075 and factory reset button, unchanged in function

100 x 64 mm, 2 layers, 1.6 mm, black solder mask, ENIG, assembled by JLCPCB (116 placed parts, 60 BOM lines, all with LCSC numbers). Designed in KiCad 10 from the rev 2 board, which was made with Adom AI Flow (rev 2's brief: [design/brief.md](design/brief.md)). A full datasheet is in [design/datasheet/](design/datasheet/rf-power-monitor-rev2.1-datasheet.pdf). Wiki page: [wiki.adom.inc/thekingofchaos/rf-power-monitor-rev2-1](https://wiki.adom.inc/thekingofchaos/rf-power-monitor-rev2-1).

| Top | Bottom |
|---|---|
| ![Top, isometric](out/img/board-iso-left.png) | ![Bottom](out/img/board-bottom.png) |

## Rev 2, rev 2.1 and rev 3

| | Rev 2 | Rev 2.1 | Rev 3 |
|---|---|---|---|
| PoE | WIZPoE-P1 plug-in module (U2) | The same | On the board |
| Overvoltage on VSYS | No protection: U1 is connected directly to VSYS | U9 (TPS25200) and D107 (SMAJ6.0A) protect U1 | The same as rev 2.1 |
| Load on VSYS, typical | 0.134 A, under the module's 0.15 A minimum | 0.167 A, with R46 | 0.13 A (no such minimum) |
| Test point after the protection | | TP15 (`PROT`) | TP29 (`PROT`) |
| Layers | 2 | 2 | 4 |
| Status | Built, in bring-up | Not built | Not built |

The differences from rev 1.1 are in the [rev 2 README](../rf-power-monitor-rev2/README.md#rev-1-against-rev-2).

New parts: U9, D107, C46, C47, R44, R45, R46 and TP15. U1, C3 and TP15 are on the new net `5V_PROT`; everything else that was on VSYS still is.

## Overvoltage protection

U1 (TLV62569) survives at most 6 V on its input, and everything on the board runs from it. VSYS therefore goes through U9 (TPS25200DRVR) before it reaches U1, on the net `5V_PROT`:

| VSYS | U9 | U1's input |
|---|---|---|
| up to about 5.25 V | on, about 0.07 ohm | VSYS |
| about 5.4 to 7.6 V | clamps | 5.25-5.55 V |
| above 7.6 V (6.8-8.45 V) | switches off | 0 V, the board restarts when VSYS is normal again |

- U9's input survives 20 V. D107 (SMAJ6.0A) clamps short spikes on VSYS to 10.3 V at its rated pulse current.
- U9 also limits the current to 590-710 mA (R44 = 150 k). R45 (300 k) keeps its enable pin below its 7 V limit.
- USB power enters VSYS through D1, so it is protected too.
- D107 is not a continuous clamp: if the module's output stays above about 6.7 V, D107 conducts and heats up until the supply is removed.
- The clamp is not instant. U9 turns off in 0.6 us (typical). If the module lost its regulation, VSYS could rise at about 0.19 V/us and U1 would see at most 5.67 V (`design/calcs.py`).
- It protects against too high a voltage on VSYS only. It does not help if the boards failed for another reason, such as damage on the Ethernet side, a module fitted the wrong way round, or a fault inside the module.
- Calculated from the datasheets, not measured.

## Load resistor R46

The WIZPoE-P1 datasheet asks for a minimum load of 150 mA on 5 V. The board draws about 134 mA with the W5500 transmitting. R46 adds 33 mA, which gives about 167 mA.

- R46 gets warm: 0.18 W at 5.25 V (rated 0.25 W), about 14 C above the air.
- The same datasheet also lists 0.3 A as the minimum output current. **That value is not met.** Measure VSYS on TP2 at idle and without an Ethernet link on the first board.
- A rev 2 board ran for 5 minutes on PoE with the pin-compatible WIZPoE-S1 without restarting, without this resistor (2026-11-23). The P1 was not measured.

## Firmware

The firmware is the same: the pins match [include/pins.h](../../include/pins.h).

| GPIO | Function | GPIO | Function |
|---|---|---|---|
| GP16 | W5500 MISO (SPI0) | GP4 / GP5 | I2C0 SDA / SCL, TMP1075 at 0x48 |
| GP17 | W5500 CS | GP22 | Factory reset (SW3 to GND, hold 10 s) |
| GP18 | W5500 SCK | GP24 | VBUS sense (as on the Pico) |
| GP19 | W5500 MOSI | GP25 | Status LED (D2) |
| GP20 | W5500 RST | GP27 | MAINS_OK, HIGH = mains present |
| GP21 | W5500 INT | | |

GP29 (ADC3) is not connected: the Pico's VSYS/3 divider was left out.

**Board revision:** the firmware knows revisions 1.1, 2 and 3, not 2.1. Store a rev 2.1 board as rev 2 (`tools/bench_provision.py --revision 2` or the hidden menu command `hwrev 2`). SNMP, the label and the update site then say rev 2; the board itself is printed `rev2.1`.

Flash it like a Pico: hold BOOTSEL (SW1) while plugging in USB-C, or let `pio run -e pico -t upload` reset it into the bootloader.

## Connectors

For wiring, LEDs, test points and a board map, see the [hardware reference](docs/hardware.md).

Positions are in mm from the board's top-left corner.

| Ref | Connector | Position | Signals |
|---|---|---|---|
| J2 | RJ45 8P8C, shielded, LEDs (Kinghelm KH-RJ45-56-8P8C-D) | 7.9, 11.5, left edge | 10/100 Ethernet, PoE mode A and B. Its front sticks out 3.1 mm past the edge, to pass through the case wall |
| J1 | USB-C (HRO TYPE-C-31-M-12), USB 2.0 device | 95.6, 21.0, right edge | VBUS, D+, D-, CC1/CC2 5.1 k |
| J4 | 2-pole screw terminal, 5.08 mm, 250 VAC | 93.5, 52.0, right edge | 230 VAC L, N (mains sense only) |
| J3 | SWD, 1x3 2.54 mm, not fitted | 78.8, 10.0 | 1 SWCLK, 2 GND, 3 SWDIO (Pico order) |
| U2 | WIZPoE-P1 sockets, 2 x 1x4 2.54 mm | 21.5, 33.5 | VC1+/- (centre taps), VC2+/- (spare pairs), 5 V, GND |

Mounting: 4x M3 (3.2 mm) at (3.5, 60.5), (63.0, 60.5), (96.5, 3.5) and (96.5, 38.0). The tallest parts are J2, J4 and the WIZPoE-P1 on its sockets.

## Isolation

| Boundary | Clearance | Creepage | How |
|---|---|---|---|
| 230 VAC mains sense to everything else | 6.5 mm | 6.4 mm | Rev 1 rules, as DRC rules in `kicad/rf-power-monitor-rev2.1.kicad_dru`; 5 kVrms optocoupler (U6 LTV-814S); routed slot under U6; no copper pour in the mains area; silkscreen frame with a hazardous-voltage warning |
| Ethernet line side and PoE to logic | 2.0 mm | | 1500 Vrms (802.3, HR601680 hipot rating); Bob Smith termination to chassis |

The mains loop is fused (F1, T 1 A 250 VAC) and carries about 1.2 mA. Wiring to mains must be done by a qualified person, the board must sit in a closed enclosure, and the supply must be fused upstream. The mains section has not been hipot tested.

## Known limits

- **No good PoE result exists with the WIZPoE-P1 on any revision.** Before connecting a new board to PoE, see the first-board checks in the [hardware reference](docs/hardware.md#first-board).
- **WIZPoE-P1 minimum load:** see [Load resistor R46](#load-resistor-r46).
- **HR601680 is not a PoE-rated transformer.** Its centre taps carry about 24 mA DC here (802.3af allows 350 mA per pair): low risk, but outside its rating.
- No TVS diodes on the Ethernet, USB or mains connectors (D107 protects VSYS only); no EMC or safety testing.
- The RP2040's exposed pad has 3 thermal vias (AI Flow asks for 6); the thermal check passed at about 0.1 W.
- 19 small passives carry their reference on the fabrication layer only. R6's reference is hidden: there was no free spot for it beside U9. 7 test points are unlabelled.
- The rev 1 case does not fit; a new case is still to be made.

## Design checks

Run on the saved board and schematic on 2027-01-01:

- ERC: 0 violations.
- DRC (KiCad 10, pours refilled, with the schematic compared): 0 errors, 0 unconnected; 2 silkscreen warnings at U6, the same as rev 2.
- Schematic parity: 133 warnings, none of them a wrong connection. 93 are schematic fields ("Note", "Manufacturer") that the footprints do not carry. 40 are pins the schematic marks unconnected that have no net on the board.
- Against rev 2: all 109 placed parts have the same position, rotation and part number; 7 were added. The back silkscreen also has the TKOC chip logo (10 mm, [hardware/tools/back_logo.py](../tools/back_logo.py)), and the address of rev 2.1's own wiki page.
- The Gerbers in `out/fab/` are exported from the saved board; the ground pour keeps clear of the mains and PoE areas on both layers.
- Calculations in `design/calcs.json` (`design/calcs.py`): 16 checks, all pass. Buck simulation in `design/sim/` (ngspice, 4.7 mV ripple at 0.3 A), from rev 2.
- Current and heat (Adom Fields): highest temperature rise 19 C in still air (budget 60 C), highest current density 54 A/mm2 (rev 2: 63 A/mm2).
- EMC (Adom Fields, an estimate): conducted emissions 2.8 to 10.8 dB **over** the class B limit at 3 MHz; the same calculation gives rev 2 between 7.5 dB over and 0.5 dB under. The tool treats `5V_PROT` as if it were the supply cable and leaves out U9 and the VSYS capacitors, so the rev 2.1 figure is probably too high. Measure it on the first board.
- Bring-up measurements to take on the first board: `design/tests.json`.

![Calculated temperature rise in still air](out/img/fields.png)

## Files

| Path | Contents |
|---|---|
| `kicad/` | KiCad 10 project: `rf-power-monitor-rev2.1.kicad_pro`, `.kicad_sch`, `.kicad_pcb`, `.kicad_dru` |
| `kicad/lib/` | Project symbols and footprints (`RFPM_Rev2`, name kept from rev 2) and the board's parts library (`pcm/`, copy of the AI Flow wiki package, with 3D models) |
| `kicad/tools/` | `gen_sch.py` (schematic from `design/netlist.json`), `fab.sh` (fab files and 3D), `images.sh` (pictures), `vsys_ovp_place.py` and `vsys_ovp_route.py` (how the new parts were added to the rev 2 board; already run), helpers |
| `design/` | Brief, requirements, netlist (`netlist.py` writes `netlist.json` and `bom.csv`), BOM with LCSC numbers (stock of the rev 2 parts 2026-11-02, of the new parts 2026-12-20), calculations, simulation, bring-up tests, datasheet |
| `out/fab/` | Gerbers (zip), JLCPCB BOM and CPL, schematic PDF: see its [README](out/fab/README.md) for the order settings |
| `out/3d/` | 3D model as GLB, and the STEP zipped (`rf-power-monitor-rev2.1-step.zip`) |
| `out/img/` | Renders: top, bottom, isometric, schematic, and the calculated temperature |
| `docs/` | [Hardware reference](docs/hardware.md): wiring, connectors, LEDs, test points, with pictures drawn by [board_drawings.py](../tools/board_drawings.py) |
| `aiflow/` | AI Flow spec and placement moves |

The schematic is generated: change `design/netlist.py`, run it, then `python3 kicad/tools/gen_sch.py`; do not edit the `.kicad_sch` by hand. The routed board is edited in KiCad. After any change to the board, save it and run `bash kicad/tools/fab.sh` and then `bash kicad/tools/images.sh` from this folder (needs `kicad-cli`, `zip` and `pdftoppm`, e.g. in WSL), and `python3 ../tools/board_drawings.py 2.1` for the diagrams.

AI Flow's working files (`aiflow-run/`, board iterations, field solves, logs) and the vendor datasheets stay out of git; see `.gitignore`.

## Ordering

Upload `out/fab/rf-power-monitor-rev2.1-gerbers.zip` to JLCPCB with 2 layers, 1.6 mm, 1 oz, black mask, white silkscreen, ENIG, and the BOM and CPL for assembly. U2 (WIZPoE-P1) and J3 (SWD) are not assembled: order the WIZPoE-P1 separately with two 1x4 2.54 mm female sockets. Check the rotation of J1 (USB-C) and J2 (RJ45) in JLCPCB's placement preview. Check the stock again at order time: the parts from rev 2 were last checked on 2026-11-02.
