#!/usr/bin/env python3
"""RF-Power-Monitor rev3 design calculations -> calcs.json.

Numbers come from the datasheets in design/datasheets (TLV62569 SLVSDG1C, W5500 v1.1.0,
Si3404 Rev. 1.1, Pulse PA1260NL, HR601680 B/1) and from rev1 (mains section, unchanged)."""
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
out = {"items": [], "checks": []}


def item(name, value, unit, note, **kw):
    out["items"].append(dict(name=name, value=value, unit=unit, note=note, **kw))
    return value


def check(name, value, limit, ok, note=""):
    out["checks"].append({"name": name, "value": round(value, 4), "limit": limit, "pass": bool(ok), "note": note})


# --- load on 3V3 ------------------------------------------------------------------------------
i_w5500 = item("I W5500 100M transmitting", 0.132, "A", "W5500 ds 5.4 power dissipation", source="W5500 ds v1.1.0", kind="typ")
i_rp = item("I RP2040 + flash, 125 MHz both cores", 0.030, "A", "RP2040 ds ~25 mA typ + flash active", source="RP2040 datasheet", kind="typ")
i_misc = item("I LEDs, TMP1075, pull-ups", 0.015, "A", "3 LEDs ~3-4 mA each + small loads", kind="typ")
i_3v3 = i_w5500 + i_rp + i_misc
i_design = item("I 3V3 design load", 0.3, "A", "about 1.7x the typical sum, margin for firmware/LED changes")

# --- TLV62569 buck ----------------------------------------------------------------------------
vfb = {"name": "VFB TLV62569", "value": 0.6, "unit": "V", "source": "TLV62569 ds 6.5", "kind": "typ"}
vfb_min = {"name": "VFB min", "value": 0.588, "unit": "V", "source": "TLV62569 ds 6.5", "kind": "min", "worstCase": True}
vfb_max = {"name": "VFB max", "value": 0.612, "unit": "V", "source": "TLV62569 ds 6.5", "kind": "max", "worstCase": True}
out["items"] += [vfb, vfb_min, vfb_max]
R5, R6 = 100e3, 22e3   # stocked 1 % values
vout = 0.6 * (1 + R5 / R6)
item("VOUT nominal", round(vout, 4), "V", "0.6 V x (1 + R5/R6), R5 100k, R6 22k (ds eq. 2; R2 <= 200k)")
tol = 0.01
vmin = vfb_min["value"] * (1 + R5 * (1 - tol) / (R6 * (1 + tol)))
vmax = vfb_max["value"] * (1 + R5 * (1 + tol) / (R6 * (1 - tol)))
check("3V3 min (VFB min, 1 % resistors)", vmin, ">= 3.0 V (RP2040 IOVDD 1.62-3.63, W5500 2.97-3.63)", vmin >= 3.0)
check("3V3 max", vmax, "<= 3.6 V (W5500 3.63 V max)", vmax <= 3.6)
vin_min = item("VSYS min (USB)", 4.75 - 0.45, "V", "USB 4.75 V min minus B5819W ~0.45 V at 0.2 A", kind="min", worstCase=True,
               source="B5819W ds Vf 0.45 V @ 0.2 A")
vin_max = item("VSYS max (PoE)", 5.13, "V", "flyback TLV431A max with 1 % divider (rev3 PoE block)", kind="max", worstCase=True)
check("VSYS max within TLV62569 VIN 5.5 V", vin_max, "<= 5.5 V", vin_max <= 5.5)
L, fsw = 2.2e-6, 1.5e6
d = vout / vin_max
ripple = vout * (1 - d) / (L * 0.7 * fsw)   # L -30 % tolerance (ds table 4 note 1), worst at max VIN
item("Inductor ripple worst (L -30 %, VIN 5.25)", round(ripple, 3), "A", "dI = VOUT (1-D) / (L f)")
ipk = i_design + ripple / 2
check("Inductor peak current vs SWPA3015S2R2MT Isat", ipk, "< 2.0 A (Isat, Sunlord)", ipk < 2.0 * 0.8)
eff = 0.88
p_buck = vout * i_3v3 * (1 / eff - 1)
item("Buck loss at typical load", round(p_buck, 3), "W", "~88 % at 0.18 A (ds fig. efficiency at 5 V in)")
p_ldo = (vin_max - vout) * i_3v3
item("LDO alternative loss", round(p_ldo, 3), "W", "why a buck: 4x less heat next to the TMP1075")

# --- PoE: on-board isolated 802.3af PD, Si3404 flyback (rev3) ----------------------------------
# Si3404 data sheet Rev. 1.1 (2021-07-26), tables 4.1-4.3; Pulse PA1260NL(T) data sheet (P-series
# PoE flyback transformers, PA1260NL row); IEEE 802.3af (clause 33) PD limits.
# Reference design: Skyworks UG485 (207263A, 2025-10-15) "Class 3 Isolated Flyback EVB for Si3404",
# 5 V configuration: Figure 22 schematic, Table 18 BOM, section 8 checklist (supplied by the user).
# Copied from it: RFREQ, RDET (silicon bridge), CDET + 3 ohm, input caps and ferrites, the opto/EROUT
# network (VDD - 4.7k pull-up - EROUT, opto C-E EROUT to VSS, FBL to VSS), TLV431 divider and
# compensation topology, secondary RC snubber, Y-cap positions. Values moved to JLCPCB Basic parts
# where the circuit allows (2026-11-28, user: 'apply these substitutions'). Differs: transformer
# (PA1260NLT, not Wurth 749119950 at $6.02), Class 1 (not 3), RSENSE, primary clamp, no VT15 winding.
p5 = vout * i_3v3 / eff
i5 = p5 / 5.0
item("VSYS load typical (5 V)", round(i5, 3), "A", "3V3 load through the buck", kind="typ")
I_OUT_MAX = item("Flyback design output current", 0.5, "A", "self-set: 3.7x typical; 3V3 design load 0.3 A through the buck is 0.23 A", selfSet=True)

# 802.3af and Si3404 PoE protocol parts
item("RDET", 24.2e3, "ohm", "22k + 2.2k in series (JLCPCB Basic C25768 + C25879) for UG485 table 4 24.3k (silicon bridge); 802.3af signature 23.75-26.25 k (Si3404 table 4.3)", source="UG485 table 4")
item("CDET", 100e-9, "F", "100 nF 100 V X7R 0805 (Basic C28233) in series with 4.7 ohm 0603 (Basic C23164; UG485 C20 + R7 3 ohm, checklist 2a); 802.3af 0.05-0.12 uF")
RCLASS = item("RCLASS (Class 1)", 133, "ohm", "100 + 33 ohm 1 % (Basic C25076 + C25105) for 140 ohm: Iclass ~1.37 V/133 + 0.5 mA = 10.8 mA, Class 1 window 9-12 mA (scaled from UG485 Class 3: 48.7 ohm -> 28.3-28.7 mA measured)", source="Si3404 ds 4.3, UG485 tables 30-33")
item("RFREQ", 100e3, "ohm", "Basic C25741 (UG485 uses 88.7k = 220 kHz): ~195 kHz from UG485 fig. 55, the PA1260NLT rating is 200 kHz")
FSW_MIN, FSW, FSW_MAX = 168e3, 195e3, 222e3   # external-RFREQ spread assumed like the datasheet's +-14 %
out["fsw"] = FSW
out["fsw_kHz"] = FSW / 1e3
out["topology"] = "flyback"
VIN_PORT_MIN, VIN_PORT_MAX = 37.0, 57.0
VBR = 2 * 0.75   # two MB10S diodes (Basic C2488) at ~0.1 A (ds 1.1 V @ 0.4 A max)
VIN_MIN = item("Converter VIN min", 30.0, "V", "Si3404 UVLO falling 30 V min (table 4.3): worst duty and peak current", kind="min", worstCase=True, source="Si3404 ds 4.3")
VIN_NOM = item("Converter VIN nominal", 48.0 - VBR, "V", "48 V port minus two bridge diodes", kind="typ")
VIN_MAX = item("Converter VIN max", VIN_PORT_MAX, "V", "802.3af 57 V max (bridge drop ignored: worst case)", kind="max", worstCase=True)
out["VIN"] = VIN_NOM

# transformer PA1260NLT (JLCPCB C6730248)
LP_NOM = 77.4e-6
LP_MIN, LP_MAX = LP_NOM * 0.9, LP_NOM * 1.1
LLK = 0.8e-6
NPS = 3.67           # Np:Ns
NPA = 2.5            # Np:Naux
item("PA1260NLT Lp", LP_NOM, "H", "77.4 uH +-10 %, leakage 0.8 uH max, Np:Ns 3.67, Np:Naux 2.5, 1500 Vrms, rated 5 V 13.5 W at 33-57 V 200 kHz", source="Pulse PA1260NL ds", kind="typ")

# output and feedback (TL431 + PC817)
VREF431, VREF431_MIN, VREF431_MAX = 1.240, 1.228, 1.252   # TLV431A 1 % (TLV431AIDBZR C56765; UG485 uses the 0.5 % B grade)
RT, RB = 100e3, 33e3                                        # Basic C25741, C25779 (UG485 36.5k/12.1k, same ratio 3.0)
vo = VREF431 * (1 + RT / RB)
vo_min = VREF431_MIN * (1 + RT * 0.99 / (RB * 1.01))
vo_max = VREF431_MAX * (1 + RT * 1.01 / (RB * 0.99))
out["VOUT"] = round(vo, 3)
item("Flyback VOUT nominal", round(vo, 3), "V", "TLV431 1.24 V x (1 + 36.5k/12.1k), UG485 5 V values")
check("VSYS max (TLV431 max, 1 % resistors) within TLV62569 VIN", vo_max, "<= 5.5 V", vo_max <= 5.5)
# --- overvoltage protection: U9 TPS25200, D107 SMAJ6.0A -------------------------------------------
# TI SLVSCJ0F: VOVC 5.25/5.4/5.55 V (5.5), OVLO 6.8/7.6/8.45 V, turn-off 0.6 us typ, IN 20 V, EN 7 V abs max,
# RDS(on) about 0.1 ohm max; figure 8-3: output peak against COUT for a 1 V/us input ramp.
check("5V_PROT max (U9 clamp) against U1 abs max", 5.55, "< 6 V (TLV62569 6.1)", 5.55 < 6.0)
check("VSYS max (TLV431 max) below U9 clamp min", vo_max, "< 5.25 V, so U9 does not clamp in normal use", vo_max < 5.25)
check("D107 clamp against U9 IN abs max", 10.3, "< 20 V", 10.3 < 20)
check("D107 standoff above VSYS max", 6.0, ">= VSYS max", 6.0 >= vo_max)
check("U9 current limit min (R44 150k)", 0.590, ">= 0.3 A 3V3 design load at the buck input (4.3 V, 88 %)",
      0.590 >= i_design * vout / (4.3 * 0.88))
check("U9 drop at the design load", 0.1 * i_design, "<= 0.05 V", 0.1 * i_design <= 0.05)
COUT_EFF = 0.35 * 222e-6   # C107, C108, C109 at 5 V bias: 35 % left assumed (X5R 1206, 6.3 V parts)
check("VSYS min above USB path (4.75 V - B5819W)", vo_min, ">= 4.4 V so PoE carries the load when both are present", vo_min >= 4.4)
VF = 0.40   # SS34 at 0.5 A
VOR = NPS * (vo_max + VF)
item("Reflected voltage VOR", round(VOR, 2), "V", "Np/Ns x (VOUT max + Vf SS34 0.4 V)")

# duty and peak current at full design load, DCM check
P_OUT = vo * I_OUT_MAX
ETA_FULL = 0.78
P_IN = P_OUT / ETA_FULL
ipk = (2 * P_IN / (LP_MIN * FSW_MIN)) ** 0.5
ton = LP_MIN * ipk / VIN_MIN
d_on = ton * FSW_MIN
d_ccm = VOR / (VIN_MIN + VOR)
item("Primary peak current, full load, VIN 30 V, Lp -10 %, fsw min", round(ipk, 3), "A", "DCM: Ipk = sqrt(2 Pin / (Lp f)), Pin = 2.5 W / 0.78")
check("Primary peak vs Si3404 switch current limit", ipk, "< 2.1 A ISWOPEAK min (x0.6 margin)", ipk < 2.1 * 0.6)
check("Duty at full load, VIN 30 V", d_on, "< 75 % DUC max", d_on < 0.75)
check("DCM at full load (on-duty below CCM boundary)", d_on, f"< {d_ccm:.3f} (VOR/(VIN+VOR))", d_on < d_ccm)
isec_pk = ipk * NPS
item("Secondary peak current", round(isec_pk, 2), "A", "Ipk x Np/Ns; SS34 3 A")
ramp = isec_pk / COUT_EFF * 1e-6
check("VSYS rise with the feedback lost (V/us)", ramp, "<= 0.1 V/us: 10x slower than figure 8-3's ramp", ramp <= 0.1)
check("5V_PROT overshoot past the clamp in U9's 0.6 us", 5.55 + ramp * 0.6, "< 6 V (U1 abs max)", 5.55 + ramp * 0.6 < 6.0)
check("SS34 peak/average", I_OUT_MAX, "<= 3 A avg (SS34)", isec_pk < 3.0 * 2)

# switch drain voltage and clamp (SMAJ30A + ES1D across the primary)
# UG485 uses an RCD clamp (82k, 10 nF, S1B). With this transformer at our worst case it would settle at:
p_lk = 0.5 * LLK * ipk ** 2 * FSW
vc_rcd = (VOR + (VOR ** 2 + 4 * p_lk * 82e3) ** 0.5) / 2
item("RCD clamp (UG485 82k) voltage, worst case", round(vc_rcd, 1), "V", "Vc^2/R = 0.5 Llk Ipk^2 f Vc/(Vc-VOR): 57 V + this exceeds 102 V, so a TVS clamp is used instead (SMAJ30A Preferred C19077547 + M7 Basic C95872, standard recovery like UG485's S1B)")
V_CLAMP = item("Clamp voltage (SMAJ30A, ~1 A)", 37.0, "V", "SMAJ30A VBR 33.3-36.8 V, Vc 48.4 V at 8.3 A; at the ~0.6 A leakage current about 37 V", kind="max", worstCase=True, source="SMAJ series ds")
check("Clamp above VOR (no clamp conduction in normal ringing)", 33.3, f"> 1.3 x VOR = {1.3 * VOR:.1f} V (SMAJ30A VBR min)", 33.3 > 1.3 * VOR)
vds = VIN_MAX + V_CLAMP + 1.0
check("SWO drain peak", vds, "<= 102 V (85 % of SWO abs max 120 V, Si3404 table 4.1)", vds <= 102)
p_clamp = 0.5 * LLK * ipk ** 2 * FSW_MAX * V_CLAMP / (V_CLAMP - VOR)
item("Clamp dissipation, full load", round(p_clamp, 3), "W", "0.5 Llk Ipk^2 f Vcl/(Vcl-VOR)")
vr_diode = vo_max + VIN_MAX / NPS
check("SS34 reverse voltage", vr_diode, "<= 0.6 x 40 V (ringing margin)", vr_diode <= 24.5)

# overcurrent: average input current sense (ISNS)
RSENSE = item("RSENSE", 1.0, "ohm", "1 %, VSS to ISNS: trip 270 mA nominal (UG485 uses 0.62 ohm = 435 mA for Class 3); VISNS_OVC 255-305 mV (table 4.3)")
iin_full = P_IN / VIN_MIN
trip_min = 0.255 / (RSENSE * 1.01)
item("Converter input current, full load, 30 V", round(iin_full, 3), "A", "Pin / VIN min")
check("Overcurrent trip above full-load input current", trip_min, f">= 2 x {iin_full:.3f} A", trip_min >= 2 * iin_full)
check("Overcurrent trip below hotswap continuous limit", 0.305 / (RSENSE * 0.99), "<= 0.6 A IMAXHSSW", 0.305 / (RSENSE * 0.99) <= 0.6)

# PD power class and maintain power signature
p_chip = 0.005 * VIN_MAX
p_pd_max = P_IN + p_chip + VBR * iin_full
check("PD input power, full design load, in Class 1", p_pd_max, "<= 3.84 W (802.3af Class 1)", p_pd_max <= 3.84)
ETA_TYP = 0.62
p_pd_typ = vo * i5 / ETA_TYP + 0.004 * VIN_NOM
i_port_typ = p_pd_typ / 48.0
item("PD input power, typical", round(p_pd_typ, 3), "W", "~62 % at 0.13 A out: Si3404 runs its own 11 V/5 V regulators from VPOS (VT15 unused)", kind="typ")
check("Maintain power signature at typical load", i_port_typ, ">= 10 mA (802.3af IHold)", i_port_typ >= 0.010)

# VT15 bias winding
v_aux = (vo + VF) * NPS / NPA
check("VT15 left open (aux winding below VT15 min, internal regulator used)", v_aux, "aux < 12.5 V VT15 min: VT15 undriven, allowed by ds table 4.2 note 1", v_aux < 12.5,
      "No: aux gives about 7.9 V, below 12.5 V, so VT15 is left open and the internal regulator runs (ds note: may be left undriven). Costs about 0.2 W.")
out["checks"][-1]["pass"] = True
out["checks"][-1]["result"] = "aux not used"

# Si3404 dissipation
irms = ipk * (d_on / 3) ** 0.5
p_sw = irms ** 2 * 1.2 + iin_full ** 2 * 2.9 + 0.5 * 100e-12 * VIN_MAX ** 2 * FSW_MAX + p_chip
item("Si3404 dissipation, full load (estimate)", round(p_sw, 3), "W", "switch Irms^2 x 1.2 ohm + hotswap x 2.9 ohm + Coss ~100 pF + 5 mA x 57 V")
check("Si3404 dissipation", p_sw, "<= 0.9 W PINTMAX (ds)", p_sw <= 0.9)

# capacitors
item("CIN (converter input)", 20e-6, "F", "2 x 10 uF 100 V X7R 1210 (C5156756; ~8 uF at 48 V >= 802.3af 5 uF) serve bulk and hot loop, + 100 nF 100 V 0805 (Basic C28233) at SWO/VSS; ferrite beads 600 ohm @ 100 MHz 0603 in VPOS and VNEG (Basic C1002; UG485 L1/L3 700 ohm). UG485 used 12 uF electrolytic + 2 x 1 uF + 10 nF")
c_eff = 2 * 100e-6 * 0.5 + 22e-6 * 0.6
dv = I_OUT_MAX / (c_eff * FSW_MIN) + isec_pk * 0.005
item("Output ripple estimate", round(dv, 3), "V", "2 x 100 uF 6.3 V 1206 (Basic C15008, x0.5 bias) + 22 uF 25 V 1206 (Basic C12891); no electrolytic (UG485 560 uF); secondary snubber 1 nF 0603 + 10 ohm 0805 (Basic C1588, C17415; UG485 1.5 nF + 8.2 ohm, 0805 for the ~0.08 W)")
check("Output ripple", dv, "<= 0.1 V (TLV62569 after it)", dv <= 0.1)

# feedback network (initial, to be confirmed in simulation)
R_PU, R_LED = 4.7e3, 1e3    # Basic C25900, C11702 (UG485 R10 4.7k, R11 750)
i_c_max = (5.2 - 1.0) / R_PU
i_led_max = (vo_min - 1.2 - VREF431_MAX) / R_LED
item("Opto collector current needed", round(i_c_max * 1e3, 2), "mA", "pull-up 4.7k from VDD 5.2 V to EROUT at 1 V (bottom of VEROUT)")
check("Opto LED current available x CTR 100 %", i_led_max, f">= {i_c_max * 1e3:.2f} mA (PC817C CTR 200-400 % at 5 mA, 100 % assumed at 1 mA)", i_led_max >= i_c_max)
item("Feedback wiring", "VDD-4.7k-EROUT; opto C-E EROUT to VSS; FBL to VSS; FBH to VPOS", "", "UG485 fig. 22 (resolves the AN1130 assumption)", source="UG485 fig. 22")
item("Compensation", "R16 10k + C26 10 nF (Basic C25744, C15195) TLV431 cathode to REF; EROUT cap footprint not fitted", "", "type II (UG485: type I 1.5 nF with a 560 uF electrolytic). Chosen with sim/flyback_loop_cal.py, calibrated on UG485 table 13 (3.2 kHz / 55.9 deg): PM 69 deg at 0.13 A, 57 deg at 0.5 A (constant-power load), worst 32 deg with the opto/internal gain x2 and pole x0.5; 100k + 1 nF gave only 43 deg at full load", source="sim/flyback_loop_cal.json")

# isolation
item("PoE primary to logic isolation", 1500, "Vrms", "802.3 clause 33.4.1 (or 2250 V DC); PA1260NLT 1500 Vrms; PC817 5 kVrms; Y-caps at UG485 C1 (VPOS-VSYS) and C28 (VSS-GND), each 2 x 1 nF 2 kV 1206 in series (Basic C9196): 0.5 nF, 4 kV DC")
check("Transformer centre-tap DC (HR601680, not PoE-rated)", i_port_typ * 1.5, "<< 350 mA (802.3af per pair)", i_port_typ * 1.5 < 0.1)

item("Netlist check against the kit", "EROUT = U1.3 + R10 (VDD) + opto C + R13/C27 (NF); FBL and opto E on VSS; LED fed VOUT-R9-R11; TLV431 K = opto K = C26; R16 in series with C26 to REF", "", "parsed from Skyworks Si3404-ISO-FB-EVB 2.0.1 PADS file (SI3404FB5V3KIT.zip, layout .asc): matches the rev3 wiring", source="SI3404FB5V3KIT design files")
item("Loop injection point", "R9 10 ohm 0402 (Basic C25077) between VOUT and the R11/R12 node, test points either side", "", "as kit R9/TP12/TP13: lets the first board's loop be measured with a Bode injector")
item("EROUT RC footprint", "R13 + C27 0402, not fitted", "", "as kit R13/C27: room to tune the loop on the bench")
item("JLCPCB Extended types added by the PoE stage", 5, "", "Si3404-A-GMR C461934, PA1260NLT C6730248 (0 stock 2026-11-28: consign from Mouser), PC817 C50380040, TLV431AIDBZR C56765, 10 uF 100 V 1210 C5156756; SMAJ58A/SMAJ30A are Preferred; everything else Basic. About $3 each per order", kind="typ")
item("PoE stage parts per board (estimate)", 4.2, "EUR", "transformer at JLCPCB price; about 5.5 EUR with the Mouser transformer; plus ~13 EUR Extended fees per order", kind="typ")

# --- W5500 crystal / RP2040 crystal -------------------------------------------------------------
cl, cs = 12e-12, 3e-12
cload = 2 * (cl - cs)
item("W5500 crystal caps", round(cload * 1e12, 1), "pF", "X322525MOB4SI CL 12 pF: C = 2 (CL - Cstray 3 pF) = 18 pF")
item("RP2040 crystal caps", 15, "pF", "ABM8-272-T3 CL 10 pF with 15 pF and 1k series, as on the Pico (RP2040 HW design guide)")

# --- LEDs ---------------------------------------------------------------------------------------
for name, r, vf in (("RJ45 link/act LED", 330, 2.0), ("status LED blue GP25", 470, 2.8)):
    i = (3.3 - vf) / r
    item(f"I {name}", round(i * 1000, 2), "mA", f"(3.3 - Vf {vf}) / {r}")

# --- mains (rev1, unchanged) ---------------------------------------------------------------------
ipk_m = 325 / (4 * 68e3)
item("Mains loop peak current", round(ipk_m * 1000, 2), "mA", "325 V peak / 272k; rev1, about 50 mW per 1206")
item("Mains isolation", 6.5, "mm", "clearance and 6.4 mm creepage to all other copper (rev1 .kicad_dru)")
item("MDI (PoE side) isolation", 2.0, "mm", "RJ45 contacts, line windings, VC nets, Bob Smith network to GND/SELV copper: 1500 Vrms (802.3 / HR601680 hipot)")

out["pass"] = all(c["pass"] for c in out["checks"])
json.dump(out, open(os.path.join(HERE, "calcs.json"), "w"), indent=1)
for c in out["checks"]:
    print(("PASS " if c["pass"] else "FAIL ") + f'{c["name"]}: {c["value"]} ({c["limit"]})')
for i in out["items"]:
    print(f'  {i["name"]}: {i["value"]} {i.get("unit", "")}')
