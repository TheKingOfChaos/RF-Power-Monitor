RF-Power-Monitor rev 3 is a single board that watches whether 230 VAC mains is present and reports it over Ethernet with SNMP (v1/v2c traps, IF-MIB counters, CPU and ambient temperature). It is powered over Ethernet (IEEE 802.3af) or USB-C.

Rev 3 is rev 2 with the PoE power stage built onto the board instead of the WIZnet WIZPoE-P1 plug-in module:

- Isolated IEEE 802.3af Class 1 powered device: two MB10S input bridges (mode A centre taps, mode B spare pairs), SMAJ58A input TVS, 24.2 kΩ detection signature, class resistor
- Skyworks Si3404 PD controller with integrated hotswap and switch, running a 195 kHz peak-current-mode flyback through a Pulse PA1260NLT transformer (1500 Vrms) to 5 V on the board's VSYS rail
- TLV431 and LTV-817S optocoupler feedback across the isolation barrier, type II compensation checked against Skyworks' measured loop (UG485) and a cycle-by-cycle ngspice simulation
- PoE stage parts for about €4.7 per board at 25 boards (JLCPCB), against the module's €6.55

The rest is unchanged from rev 2:

- Raspberry Pi RP2040 with 2 MB QSPI flash and a 12 MHz crystal (Raspberry Pi Pico core, so the same firmware runs unchanged)
- WIZnet W5500 hardwired TCP/IP Ethernet controller, 25 MHz crystal, HanRun HR601680 magnetics and a shielded RJ45 without magnetics
- TI TLV62569 buck from the 5 V rail to 3.3 V, USB-C for the serial configuration menu and flashing
- Isolated mains-presence detector (LTV-814S AC-input optocoupler, 74LVC1G14 Schmitt trigger) with 6.5 mm clearance and 6.4 mm creepage to the low-voltage side
- TMP1075 ambient temperature sensor, mains ON/OFF LEDs, status LED, BOOTSEL, reset and factory-reset buttons

Four copper layers, assembled by JLCPCB (parts with LCSC numbers; the PA1260NLT consigned). Designed with Adom AI Flow in KiCad 10. Not built yet.
