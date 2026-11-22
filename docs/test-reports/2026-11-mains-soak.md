# Mains soak test, 14–21 November 2026

**Result: passed.** 384 random mains cuts over 7 days. The device detected every one, with no restart, no unanswered SNMP poll and no failed web page. One cut was reported as a problem; it was caused by the mains switch and the test script, not the firmware (see [The one reported problem](#the-one-reported-problem)).

## Setup

| | |
|---|---|
| Firmware | 3.6.1, slot A behind the boot program, Arduino-Pico 5.4.3 (lwIP 2.2.1) |
| Hardware | W5500-EVB-Pico-PoE on the mains carrier board (`hardware/pico-poe-mains-carrier/`) |
| Mains switch | IKEA Dirigera smart outlet feeding only the carrier's mains detector, so the device itself stays powered |
| Script | [`test/hil/mains_soak.py`](../../test/hil/mains_soak.py), 7 days, gaps 5–45 min, seed `131411533` (`--seed 131411533` repeats the cut sequence) |
| Run | 2026-11-14 21:04 to 2026-11-21 21:04 |
| Access | SNMP v2c and HTTP over IPv4 |

For every cut the script checks over SNMP that:

- the loss shows in `mainsPowerStatus` within 5 s
- `mainsPowerAlarm` stays 0 before 60 s and is raised by 75 s
- the restore shows within 5 s and clears the alarm
- `mainsPowerChanges` grows by exactly 2
- `sysUpTime` does not go back (no restart)

Between cuts it polls SNMP every minute and loads the web page every 10 minutes. The method is described in [docs/TESTING.md](../TESTING.md#mains-soak-test-over-days-testhilmains_soakpy).

## Results

| | |
|---|---|
| Cuts | 384, mains off 13.0 hours in total |
| Cuts that passed | 383 |
| Device restarts | 0 (`sysUpTime` went from 1.9 to 8.9 days without going back) |
| `mainsPowerChanges` | 2 to 768: exactly 2 per cut, no change nobody made |
| SNMP polls without answer | 0 |
| Web page checks | 1,118, none failed |
| Dirigera hub errors | 2, both in the one reported cut |

### By cut length

| Kind | Cuts | Off for | Loss seen after (max) | Restore seen after (max) |
|---|---|---|---|---|
| blip | 51 | 1–2 s | (between polls) | 0.4 s |
| short | 102 | 4–12 s | 0.3 s | 0.3 s |
| medium | 110 | 12–126 s | 0.2 s | 0.2 s |
| long (past the 60 s alarm) | 103 | 69–303 s | 0.5 s | 0.3 s |
| very long | 18 | 635–1,761 s | 0.2 s | 0.2 s |

Detection times are measured from the outlet confirming the switch to the SNMP answer, including starting `snmpget` in WSL, so they are upper bounds. Loss: median 0.1 s, 99th percentile 0.3 s, maximum 0.5 s. Restore: median 0.1 s, 99th percentile 0.3 s, maximum 0.4 s. The limit is 5 s. A blip can fall between two polls, so for blips only the change counter is checked; it was right for all 51.

All 121 long and very long cuts raised `mainsPowerAlarm` after 60 s and cleared it on restore. No alarm was raised early.

## The one reported problem

**2026-11-18 22:16, "medium cut of 126 s: alarm not raised within 75 s"**

The script planned a medium cut (10–55 s). When it switched the outlet back on, the Dirigera hub twice reported the outlet still off (22:15:00 and 22:15:31); the third attempt worked, so mains was off for 126 s.

The script reads `mainsPowerAlarm` only during the planned cut length and not while it retries the hub, so it had no reading after about 55 s, before the alarm is due. It then judged the cut by its real length, 126 s, and reported the alarm missing.

The rest of that cut was correct: the loss showed after 0.2 s, the restore after 0.2 s, `mainsPowerChanges` went from 438 to 440, there was no restart and the alarm was clear afterwards.

**Follow-up:** the script should keep reading the alarm while it retries the hub, so a late switch-on is still judged correctly.

## Data

- [`2026-11-mains-soak-events.csv`](2026-11-mains-soak-events.csv): one line per cut (time, kind, seconds off, loss and restore times, `mainsPowerChanges`, `sysUpTime`, result)
- `python test/hil/mains_soak.py --report <folder>` rebuilds the HTML report from an `events.csv` in that folder
