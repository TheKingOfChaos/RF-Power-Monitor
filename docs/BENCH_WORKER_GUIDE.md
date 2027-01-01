# RF Power Bench: guide for the bench

This page is for the person setting up boards. You need the program **RF Power Bench**
(`rf-power-bench.exe` on Windows, `rf-power-bench-linux` on Linux), a USB cable and the
labels. You never type settings: the owner prepares them as **profiles**.

## Start of a batch

1. Start **RF Power Bench**.
2. **Profile**: pick the batch's profile (the owner tells you which). It stays chosen for the
   next boards and the next day.
3. **Board revision**: check it matches the boards (printed on the board, e.g. "rev 3").
   A board printed "rev2.1" is set up as rev 2.
4. **Firmware** shows the firmware the boards will get.

## A new board

1. Click **New board**.
2. **Hold the BOOTSEL button** on the board and plug in the USB cable. Let go once the
   steps start moving.
3. Wait until every step has a tick (about a minute). Do not unplug meanwhile.
4. Click **Print PNG**: the label opens in the PC's program for pictures (the owner sets which
   one, e.g. the printer's app). Print it on a 40 x 40 mm black label (white ribbon) and stick it
   on the board.
5. Unplug the board. Next board: back to step 1.

If the program asks "This board was set up before ... Set it up again?": answer **No** unless
the owner told you to set it up again (the board then gets a new label).

## A board that has been set up before

Plug it in **without** BOOTSEL. Tick **Firmware** (newer firmware), **Profile** (the batch's
settings) or both, then click **Update connected board**. If several boards are connected,
the program asks which one. Print the new label when it is done: the firmware version on it
changes.

If the program says "Unplug the board, hold BOOTSEL, plug it in again", do that: the board
could not switch to BOOTSEL by itself.

Two questions may come before anything is changed:

- "The board has other SNMP settings than profile ...": the board was set up for another batch
  (perhaps another customer). Answer **No** unless the owner told you to move it to this batch.
- "The board says it is rev ...; the chosen revision is rev ...": the board already knows its
  revision. Answer **No** to keep the board's own, unless you are sure the box is right.

## When something goes wrong

A red line says what to do. The most common:

| Message | What to do |
|---|---|
| No board in BOOTSEL | Hold BOOTSEL **while** plugging in; try another cable or USB port. On a new PC the owner may have to install the USB driver once. |
| The board was unplugged or its port closed | Plug it in again and use **Update connected board**. |
| Several boards appeared | Connect one board at a time. |
| Cannot write the database | Tell the owner. Do not continue. |
| Anything else | Click **Details**, take a photo of the screen and tell the owner. |

The **Devices** list shows every board set up here; type part of a hostname, MAC or serial
number to find one, then **Reprint** for a new label or **History** for what was done to it.
