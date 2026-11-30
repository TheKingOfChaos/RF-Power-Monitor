#!/usr/bin/env python3
"""Loop gain calibrated on Skyworks' own measurement, then applied to the rev3 circuit.

Why: the Si3404's internal EROUT -> peak-current gain and its internal filtering ("gmpeak 50 us" in
datasheet rev 1.1 fig. 2.4) are not specified, and the opto CTR/pole are uncertain. UG485 (207263A)
measured the 5 V EVB loop: light load 20 ohm at 50 V in -> crossover 3.2 kHz, phase margin 55.88 deg
(table 13). Same Si3404, same opto family (FOD817), same EROUT network (VDD - 4.7k - EROUT, opto to VSS,
FBL to VSS). Fit two unknowns on that point:
  K   = GMI * CTR             (A/V of EROUT -> Ipk, times opto current gain)
  fe  = one equivalent pole for the opto + internal filter
then run the rev3 values with the same K and fe, and sweep K x0.5..x2 and fe x0.5..x2 for margin.

Plant (DCM peak-current flyback, averaged): C*Vo*dVo/dt = a*Ipk^2 - P_load,  a = 0.5*Lp*fsw*eta
  resistive load:      vo/ipk = (Vo/Ipk) / (1 + s R C / 2) * (1 + s ESR C)
  constant power load: vo/ipk = 2 a Ipk / (Vo C s)          (the TLV62569 buck on VSYS)
Feedback: TLV431 with RT, Zf = R16 + 1/(s C26) cathode-REF; LED from VOUT through R_LED (fast lane):
  ve/vo = -K/GMI... -> T = plant * K * R_PU / R_LED * (1 + Zf/RT) / (1 + s/(2 pi fe))
"""
import json, os, itertools
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
f = np.logspace(1, 5.5, 6000)
s = 2j * np.pi * f


def T(p, K, fe, load="resistive"):
    a = 0.5 * p["Lp"] * p["fsw"] * 0.9
    ipk = np.sqrt(p["Vo"] * p["Io"] / a)
    C, esr = p["C"], p["esr"]
    if load == "resistive":
        R = p["Vo"] / p["Io"]
        plant = (p["Vo"] / ipk) / (1 + s * R * C / 2)
    else:
        plant = 2 * a * ipk / (p["Vo"] * C * s)
    plant = plant * (1 + s * esr * C)
    zf = p["R16"] + 1 / (s * p["C26"])
    return plant * K * p["Rpu"] / p["Rled"] * (1 + zf / p["Rt"]) / (1 + s / (2 * np.pi * fe))


def margins(t):
    mag = 20 * np.log10(np.abs(t))
    ph = np.degrees(np.angle(t))          # wrapped to (-180, 180]
    ph = np.where(ph > 0, ph - 360, ph)   # loop phase here lies between -360 and 0
    i = np.where(np.diff(np.sign(mag)) < 0)[0]
    if not len(i):
        return None, None, None
    k = i[-1]
    pm = 180 + ph[k]
    j = [m for m in range(k, len(f) - 1) if (ph[m] + 180) * (ph[m + 1] + 180) <= 0]
    gm = -mag[j[0]] if j else 60.0
    return f[k], pm, gm


# --- UG485 5 V EVB, light load (table 13/15): 20 ohm, 50 V in --------------------------------
ug = dict(Vo=5.0, Io=0.25, Lp=127e-6, fsw=220e3,
          C=100e-6 * 0.5 + 560e-6 + 1.33e-6, esr=0.038 * 560e-6 / (100e-6 * 0.5 + 560e-6),
          Rt=36.5e3, R16=0.0, C26=1.5e-9, Rled=750, Rpu=4.7e3)
FC_MEAS, PM_MEAS = 3200.0, 55.88
best = None
for K in np.logspace(-1.5, 1.5, 241):
    for fe in np.logspace(3, 5, 161):
        fc, pm, gm = margins(T(ug, K, fe))
        if fc is None:
            continue
        err = (np.log(fc / FC_MEAS) * 20) ** 2 + ((pm - PM_MEAS) / 3) ** 2
        if best is None or err < best[0]:
            best = (err, K, fe, fc, pm)
_, K0, FE0, fc_fit, pm_fit = best
print(f"UG485 fit: K = {K0:.3f} A/V (GMI*CTR), equivalent pole fe = {FE0/1e3:.1f} kHz -> fc {fc_fit:.0f} Hz, PM {pm_fit:.1f} deg (measured 3200 Hz, 55.9 deg)")
# cross-check the fit against the full-load measurement is not possible with this DCM plant (2 ohm = CCM)

# --- rev3 -----------------------------------------------------------------------------------
calcs = {i["name"]: i["value"] for i in json.load(open(os.path.join(HERE, "..", "calcs.json")))["items"]}
COUT = 2 * 100e-6 * 0.5 + 22e-6 * 0.6 + 2 * 22e-6 * 0.5 + 10e-6 * 0.5


def rev3(R16=100e3, C26=1e-9, Rled=1e3, Rt=100e3, Io=0.134, extraC=0.0, esr=None):
    C = COUT + extraC
    return dict(Vo=calcs["Flyback VOUT nominal"], Io=Io, Lp=77.4e-6, fsw=195e3, C=C,
                esr=(esr if esr is not None else 0.003 / 4), Rt=Rt, R16=R16, C26=C26, Rled=Rled, Rpu=4.7e3)


def sweep(params_fn, label):
    rows = []
    for io, load, kx, fx in itertools.product((0.134, 0.5), ("resistive", "constant-power"), (0.5, 1, 2), (0.5, 1, 2)):
        fc, pm, gm = margins(T(params_fn(io), K0 * kx, FE0 * fx, load))
        rows.append(dict(io=io, load=load, Kx=kx, fex=fx, fc=round(fc) if fc else None,
                         pm=round(pm, 1) if pm is not None else None, gm=round(gm, 1) if gm is not None else None))
    nom = [r for r in rows if r["Kx"] == 1 and r["fex"] == 1]
    worst = min(rows, key=lambda r: r["pm"] if r["pm"] is not None else -999)
    wgm = min(rows, key=lambda r: r["gm"] if r["gm"] is not None else 999)
    print(f"\n== {label}")
    for r in nom:
        print(f"  {r['io']} A {r['load']:14s}: fc {r['fc']} Hz  PM {r['pm']} deg  GM {r['gm']} dB")
    print(f"  worst PM over K x0.5..2, fe x0.5..2: {worst}")
    print(f"  worst GM: {wgm}")
    return dict(label=label, nominal=nom, worst_pm=worst, worst_gm=wgm, rows=rows)


variants = {
    "A: as in calcs (R16 100k, C26 1 nF, R_LED 1k, ceramic only)": lambda io: rev3(Io=io),
    "B: UG485 type I (R16 0, C26 1.5 nF), R_LED 1k, ceramic only": lambda io: rev3(R16=0, C26=1.5e-9, Io=io),
    "C: R16 10k, C26 10 nF, R_LED 1k, ceramic only": lambda io: rev3(R16=10e3, C26=10e-9, Io=io),
    "D: R16 0, C26 1.5 nF + 330 uF polymer (ESR 25 mohm)": lambda io: rev3(R16=0, C26=1.5e-9, Io=io, extraC=330e-6,
                                                                           esr=0.025 * 330e-6 / (COUT + 330e-6)),
}
results = {k: sweep(v, k) for k, v in variants.items()}

chosen = results["C: R16 10k, C26 10 nF, R_LED 1k, ceramic only"]
checks = [
    {"name": "Calibration matches UG485 table 13", "value": round(pm_fit, 1), "limit": "PM 55.9 deg +-3, fc 3.2 kHz +-10 %",
     "pass": bool(abs(pm_fit - PM_MEAS) < 3 and abs(fc_fit / FC_MEAS - 1) < 0.1)},
    {"name": "Chosen comp: phase margin, nominal, all loads", "value": min(r["pm"] for r in chosen["nominal"]), "limit": ">= 45 deg",
     "pass": bool(min(r["pm"] for r in chosen["nominal"]) >= 45)},
    {"name": "Chosen comp: phase margin, worst corner (K x0.5..2, fe x0.5..2)", "value": chosen["worst_pm"]["pm"], "limit": ">= 30 deg",
     "pass": bool(chosen["worst_pm"]["pm"] >= 30)},
    {"name": "Chosen comp: highest nominal crossover", "value": max(r["fc"] for r in chosen["nominal"]), "limit": "<= fsw/10 = 19.5 kHz",
     "pass": bool(max(r["fc"] for r in chosen["nominal"]) <= 19.5e3)},
]
for c in checks:
    print(("PASS " if c["pass"] else "FAIL ") + f'{c["name"]}: {c["value"]} ({c["limit"]})')
out = dict(checks=checks, pass_=all(c["pass"] for c in checks), model=__doc__.strip().split("\n")[0], calibration=dict(source="UG485 207263A table 13 (5 V, 20 ohm, 50 V)",
           K=K0, fe_Hz=FE0, fc_fit=fc_fit, pm_fit=pm_fit), variants=results)
out["pass"] = out.pop("pass_")
json.dump(out, open(os.path.join(HERE, "flyback_loop_cal.json"), "w"), indent=1, default=float)
os.remove(os.path.join(HERE, "flyback_loop.json")) if os.path.exists(os.path.join(HERE, "flyback_loop.json")) else None
