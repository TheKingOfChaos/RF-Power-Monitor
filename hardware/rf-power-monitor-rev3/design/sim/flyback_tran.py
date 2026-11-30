#!/usr/bin/env python3
"""Si3404 + PA1260NLT flyback: cycle-by-cycle ngspice transient (own behavioural model).

Model (labelled, no vendor model exists):
  controller  peak-current mode with 200 ns leading-edge blanking (ds fig. 2.4 'Blanking Time'): clock 195 kHz sets the switch, it resets when the switch current reaches
              Ipk = GMI * (V(EROUT) - 1 V), GMI 0.866 A/V (from the UG485-calibrated loop, CTR 1 assumed),
              clamped 0..2.4 A (ISWOPEAK); max duty 75 %; switch 1.2 ohm (RONDCDC max)
  lumped pole the opto + Si3404 internal filter as one pole at 11.5 kHz (UG485 calibration): 2.9 nF on EROUT
              with the 4.7k pull-up to VDD 5.2 V
  transformer Lp 77.4 uH, Np:Ns 3.67, leakage 0.8 uH (k from it); clamp D105 + SMAJ30A (BV 34 V, Rs 0.3)
  secondary   SS34, output caps derated (2 x 100 uF x0.5 + 22 uF x0.6 + board VSYS 22 uF + 10 uF x0.5)
  feedback    R109 10R, R110 1k, LED Vf ~1.1 V, TLV431 as a 1.24 V transconductance stage (cathode >= 1.3 V),
              R111 100k / R112 33k, comp R113 10k + C110 10 nF cathode to REF
Cases: VIN 57 V and 37 V port (35.5 V after the bridges): 0.134 A, step to 0.5 A at 6 ms, back at 8.5 ms (start from 0 V, settled by 5 ms).
Writes flyback_tran.json with pass/fail checks.
"""
import json, os, re, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
FSW, LP, NPS, LLK = 195e3, 77.4e-6, 3.67, 0.8e-6
LS = LP / NPS ** 2
K = (1 - LLK / LP) ** 0.5
COUT = 2 * 100e-6 * 0.5 + 22e-6 * 0.6 + 22e-6 + 10e-6 * 0.5
T = 1 / FSW


def netlist(vin):
    r_lo, r_hi = 5.0 / 0.134, 5.0 / 0.5
    return f"""* flyback {vin} V
VIN vin_s 0 {vin}
RVIN vin_s vpos 0.2
CIN vpos 0 8u
COSS swo isns_n 100p
CWP vpos swo 20p
* switch and controller
S1 swo isns_n qd 0 SWM
* gate drive edge ~10 ns via RQ/CQ
.model SWM SW(Ron=1.2 Roff=1Meg Vt=0.5 Vh=0.02)
VSENSE isns_n 0 0
VCLK clk 0 PULSE(0 1 0 5n 5n 40n {T})
VRAMP ramp 0 PULSE(0 1 0 {T*0.999} 1n 1n {T})
VBLANK blank 0 PULSE(0 1 0 5n 5n 200n {T})
BQ q 0 V = max(u(V(clk)-0.5), u(V(qd)-0.5)*max(u(V(ipk)-I(VSENSE)), u(V(blank)-0.5))*u(0.75-V(ramp)))
RQ q qd 10
CQ qd 0 30p
BIPK ipk 0 V = min(max(0.866*(V(erout)-1.0), 0), 2.4)
* transformer
LP1 vpos swo {LP}
LS1 0 vsec {LS}
KT LP1 LS1 {K:.5f}
* primary clamp: D105 then SMAJ30A (cathode at VPOS)
DCL swo clamp DM7
DTVS vpos clamp DZ30
.model DM7 D(Is=1e-9 N=1.8 Rs=0.05 Cjo=10p tt=1u)
.model DZ30 D(Is=1e-12 Rs=0.3 BV=34 IBV=1m Cjo=200p)
* secondary
DOUT vsec vsys DSS34
.model DSS34 D(Is=5e-6 N=1.1 Rs=0.03 Cjo=200p)
CSN vsec snub 1n
RSN snub vsys 10
COUT vsys 0 {COUT}
RESR vsys 0 1e6
* load: 0.134 A, 0.5 A from 3 ms to 5.5 ms
RL vsys 0 {r_lo}
SLOAD vsys lstep lsw 0 SWL
RSTEP lstep 0 {1/(1/r_hi - 1/r_lo)}
VLSW lsw 0 PWL(0 0 6m 0 6.001m 1 8.5m 1 8.501m 0)
.model SWL SW(Ron=0.001 Roff=1e9 Vt=0.5)
* feedback across the isolation
R109 vsys fbinj 10
R110 fbinj optoa 1k
DLED optoa optok DLEDM
.model DLEDM D(Is=1e-18 N=1.6 Rs=5)
R111 fbinj fbref 100k
R112 fbref 0 33k
R113 fbref fbcomp 10k
C110 fbcomp optok 10n
BTLV optok 0 I = u(V(optok)-1.3)*min(max(20*(V(fbref)-1.24), 0), 0.015)
* opto transistor (CTR 1) into EROUT, pull-up 4.7k to VDD, lumped pole 2.9 nF
BOPTO erout 0 I = 1.0 * max(I(VLED), 0)
VLED optok_x optok 0
R114 vdd erout 4.7k
VDD vdd 0 5.2
CER erout 0 2.9n
.options method=gear reltol=1e-3 abstol=1e-9 vntol=1e-5
.tran 20n 11m 0 20n
.meas tran vswo_max MAX v(swo) from=1m to=11m
.meas tran vout_lo_min MIN v(vsys) from=5m to=6m
.meas tran vout_lo_max MAX v(vsys) from=5m to=6m
.meas tran vout_lo_avg AVG v(vsys) from=5m to=6m
.meas tran vout_1ms AVG v(vsys) from=0.9m to=1m
.meas tran vout_start_max MAX v(vsys) from=0 to=6m
.meas tran vout_step_min MIN v(vsys) from=6m to=8.5m
.meas tran vout_hi_avg AVG v(vsys) from=8m to=8.5m
.meas tran vout_back_max MAX v(vsys) from=8.5m to=11m
.meas tran vout_hi_pp PP v(vsys) from=8.2m to=8.5m
.meas tran vout_lo_pp PP v(vsys) from=5.5m to=6m
.meas tran verout_hi AVG v(erout) from=8m to=8.5m
.meas tran ipk_max MAX i(LP1) from=1m to=11m
.meas tran vsec_min MIN v(vsec) from=1m to=11m
.end
"""


def run(vin):
    # the LED current is measured through VLED: re-wire the diode cathode through it
    cir = netlist(vin).replace("DLED optoa optok DLEDM", "DLED optoa optok_x DLEDM")
    path = os.path.join(HERE, f"flyback_tran_{int(vin)}V.cir")
    open(path, "w").write(cir)
    out = subprocess.run(["ngspice", "-b", path], capture_output=True, text=True, timeout=1800).stdout
    meas = {m.group(1): float(m.group(2)) for m in re.finditer(r"^(\w+)\s+=\s+([-+0-9.eE]+)", out, re.M)}
    return meas, out


res = {}
for vin in (57.0, 35.5):
    m, out = run(vin)
    if not m:
        print(out[-2000:])
    res[vin] = m
    print(vin, {k: round(v, 3) for k, v in m.items()})

hi, lo = res[57.0], res[35.5]
checks = [
    {"name": "SWO drain peak at 57 V", "value": round(hi["vswo_max"], 1), "limit": "<= 102 V (85 % of 120 V)", "pass": hi["vswo_max"] <= 102},
    {"name": "VSYS regulation at 0.134 A (57 V / 35.5 V)", "value": [round(hi["vout_lo_min"], 3), round(hi["vout_lo_max"], 3)],
     "limit": "4.85..5.15 V", "pass": all(4.85 <= r[k] <= 5.15 for r in (hi, lo) for k in ("vout_lo_min", "vout_lo_max"))},
    {"name": "Load step 0.134 -> 0.5 A dip", "value": round(min(hi["vout_step_min"], lo["vout_step_min"]), 3), "limit": ">= 4.75 V",
     "pass": min(hi["vout_step_min"], lo["vout_step_min"]) >= 4.75},
    {"name": "Load release 0.5 -> 0.134 A overshoot", "value": round(max(hi["vout_back_max"], lo["vout_back_max"]), 3), "limit": "<= 5.40 V (TLV62569 VIN 5.5 V)",
     "pass": max(hi["vout_back_max"], lo["vout_back_max"]) <= 5.40},
    {"name": "Start-up overshoot", "value": round(max(hi["vout_start_max"], lo["vout_start_max"]), 3), "limit": "<= 5.40 V", "pass": max(hi["vout_start_max"], lo["vout_start_max"]) <= 5.40},
    {"name": "Ripple at 0.5 A", "value": round(max(hi["vout_hi_pp"], lo["vout_hi_pp"]), 3), "limit": "<= 0.1 V p-p", "pass": max(hi["vout_hi_pp"], lo["vout_hi_pp"]) <= 0.1},
    {"name": "EROUT in its 1-4 V range at 0.5 A", "value": [round(hi["verout_hi"], 2), round(lo["verout_hi"], 2)], "limit": "1..4 V",
     "pass": all(1 <= r["verout_hi"] <= 4 for r in (hi, lo))},
    {"name": "Peak switch current", "value": round(max(hi["ipk_max"], lo["ipk_max"]), 3), "limit": "< 2.1 A (ISWOPEAK min)", "pass": max(hi["ipk_max"], lo["ipk_max"]) < 2.1},
    {"name": "SS34 reverse voltage", "value": round(-min(hi["vsec_min"], lo["vsec_min"]), 1), "limit": "<= 32 V (0.8 x 40 V)", "pass": -min(hi["vsec_min"], lo["vsec_min"]) <= 32},
]
for c in checks:
    print(("PASS " if c["pass"] else "FAIL ") + f'{c["name"]}: {c["value"]} ({c["limit"]})')
json.dump({"model": "own behavioural cycle-by-cycle model (ngspice), assumptions in flyback_tran.py",
           "results": {str(k): v for k, v in res.items()}, "checks": checks, "pass": all(c["pass"] for c in checks)},
          open(os.path.join(HERE, "flyback_tran.json"), "w"), indent=1)
