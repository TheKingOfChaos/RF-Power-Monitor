# RF-Power-Monitor rev3: brief

The user's words (2026-11-28):

> this is a studie
> can we add the poe to the board like the WIZPoE-P1 on board for under 6.55 euro

> can we build it on board

Choices given in the chat (2026-11-28):

- Controller: Skyworks Si3404-A-GMR (integrated PD interface and switching FET), JLCPCB C461934.
- Transformer: JLCPCB C6730248 = Pulse PA1260NLT (77.4 uH, 1:0.273:0.682, EP13), 0 in stock at JLCPCB on 2026-11-28; Mouser carries the same part (consign if JLCPCB has none at order time).
- New folder `hardware/rf-power-monitor-rev3`, copied from rev2; rev2 stays as ordered (2026-11-07).
- AI Flow, hands-on: check in with the user after the calculations and after placement.

## What changes from rev2

Rev2 = rev2 unchanged, except the PoE power stage:

- Remove U2 (WIZPoE-P1 plug-in module on 2 x 1x4 sockets).
- Add an on-board isolated IEEE 802.3af PD: two input bridges (mode A centre taps, mode B spare pairs), TVS, 25 k detection signature, class resistor, Si3404 flyback with the PA1260NLT, secondary Schottky rectifier, opto (+ TL431) feedback, 5 V into VSYS (same node, same B5819W OR-ing from USB).
- Parts budget for the PoE stage: under 6.55 EUR per board (the WIZPoE-P1 price the user quotes).
- 1500 Vrms isolation from the PoE side to the logic side, as rev2 has on the Ethernet line side.

Everything else (RP2040, W5500, USB-C, mains sense, TMP1075, buttons, LEDs, pin map, firmware) stays as in rev2.
