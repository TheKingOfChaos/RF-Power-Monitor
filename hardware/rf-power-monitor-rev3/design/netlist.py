#!/usr/bin/env python3
"""RF-Power-Monitor rev3: the single source of connectivity.

Writes netlist.json (components + nets) and bom.csv. The schematic, the board and the
BOM are generated from this file; nothing else retypes a connection.

Circuit sources:
- RP2040 core: Raspberry Pi Pico / "Hardware design with RP2040" (12 MHz crystal, W25Q16 flash,
  BOOTSEL on QSPI_SS, RUN button, USB 27R series).
- W5500 + magnetics: WIZnet W5500-EVB-Pico-PoE V1.1 schematic, with the W5500 datasheet v1.1.0
  where they differ (pin 23 RSVD to GND, 1V2O 10 nF).
- PoE (rev3): on-board isolated 802.3af PD, Si3404 flyback with the Pulse PA1260NLT, after Skyworks
  UG485 / SI3404FB5V3KIT; values from design/calcs.py. Mode A = centre taps of the discrete 1CT:1CT
  transformer, mode B = spare pairs 4/5 and 7/8.
- Mains sense, TMP1075, factory reset: rev1 carrier (hardware/pico-poe-mains-carrier), unchanged.
Pin map: firmware unchanged (include/pins.h, board = pico).
"""
import csv
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
LIB = "RFPM_Rev2"   # project symbol + footprint library

comps = []
nets = {}


def part(ref, value, sym, fp, pins, lcsc=None, mpn=None, mfr=None, block="", note="", bom=True, extra=None):
    """pins: {pad: net}. A pad may appear on several footprint pads (same number)."""
    c = {"ref": ref, "value": value, "sym": sym, "fp": fp, "block": block}
    if lcsc:
        c["lcsc"] = lcsc
    if mpn:
        c["mpn"] = mpn
    if mfr:
        c["mfr"] = mfr
    if note:
        c["note"] = note
    if not bom:
        c["exclude_from_bom"] = True
    if extra:
        c.update(extra)
    c["pins"] = {str(k): v for k, v in pins.items()}
    comps.append(c)
    for pad, net in c["pins"].items():
        if net is None:
            continue
        nets.setdefault(net, []).append(f"{ref}.{pad}")


# --- common parts -------------------------------------------------------------------------
R0402 = "Resistor_SMD:R_0402_1005Metric"
C0402 = "Capacitor_SMD:C_0402_1005Metric"
C0603 = "Capacitor_SMD:C_0603_1608Metric"
C0805 = "Capacitor_SMD:C_0805_2012Metric"
RES = {  # value: (LCSC, MPN) - JLCPCB basic/extended 0402 thick film 1%
    "3.3R": ("C137986", "RC0402FR-073R3L"),
    "27R": ("C138021", "RC0402FR-0727RL"),
    "49.9R": ("C25120", "0402WGF499JTCE"),
    "75R": ("C114757", "RC0402FR-0775RL"),
    "330R": ("C25104", "0402WGF3300TCE"),
    "470R": ("C114877", "RC0402FR-07470RL"),
    "1k": ("C11702", "0402WGF1001TCE"),
    "4.7k": ("C25900", "0402WGF4701TCE"),
    "5.1k": ("C25905", "0402WGF5101TCE"),
    "5.6k": ("C25908", "0402WGF5601TCE"),
    "10k": ("C60490", "RC0402FR-0710KL"),
    "12.4k 1%": ("C11692", "0402WGF1242TCE"),
    "22k": ("C82868", "RC0402FR-0722KL"),
    "100k": ("C25741", "0402WGF1003TCE"),
    "1M": ("C26083", "0402WGF1004TCE"),
    "150k": ("C25755", "0402WGF1503TCE"),
    "300k": ("C25774", "0402WGF3003TCE"),
}
CAP = {  # value: (LCSC, MPN, footprint)
    "18pF": ("C1549", "0402CG180J500NT", C0402),
    "15pF": ("C1548", "0402CG150J500NT", C0402),
    "10nF": ("C15195", "CL05B103KB5NNNC", C0402),
    "100nF": ("C1525", "CL05B104KO5NNNC", C0402),
    "1uF": ("C52923", "CL05A105KA5NQNC", C0402),
    "4.7uF": ("C19666", "CL10A475KO8NNNC", C0603),
    "10uF": ("C15850", "CL21A106KAYNNNE", C0805),
    "22uF": ("C45783", "CL21A226MAQNNNE", C0805),
    "10nF 100V": ("C107059", "CC0603KRX7R0BB103", C0603),
    "1nF 2kV": ("C81332", "1808B102K202NT", "Capacitor_SMD:C_1808_4520Metric"),
}


def R(ref, value, a, b, block, note=""):
    lc, mpn = RES[value]
    part(ref, value, "Device:R", R0402, {1: a, 2: b}, lc, mpn, block=block, note=note)


def C(ref, value, a, b, block, note=""):
    lc, mpn, fp = CAP[value]
    part(ref, value, "Device:C", fp, {1: a, 2: b}, lc, mpn, block=block, note=note)


# --- power: USB-C, VSYS, 3V3 buck ---------------------------------------------------------
part("J1", "USB-C", "Connector:USB_C_Receptacle_USB2.0_16P", "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12",
     {"A4": "VBUS", "A9": "VBUS", "B4": "VBUS", "B9": "VBUS",
      "A1": "GND", "A12": "GND", "B1": "GND", "B12": "GND", "SH": "GND",
      "A5": "USB_CC1", "B5": "USB_CC2", "A6": "USB_DP", "B6": "USB_DP", "A7": "USB_DN", "B7": "USB_DN",
      "A8": None, "B8": None},
     "C165948", "TYPE-C-31-M-12", "Korean Hroparts", block="power", note="USB 2.0 device: serial menu, flashing, bench power")
R("R1", "5.1k", "USB_CC1", "GND", "power", "UFP Rd")
R("R2", "5.1k", "USB_CC2", "GND", "power", "UFP Rd")
part("D1", "B5819W", "Device:D_Schottky", "Diode_SMD:D_SOD-123", {1: "VSYS", 2: "VBUS"},
     "C8598", "B5819W SL", "Slkor", block="power", note="VBUS to VSYS OR-ing: PoE 5 V never back-feeds USB")
R("R3", "5.6k", "VBUS", "VBUS_SENSE", "power", "VBUS sense to GP24 (as on the Pico)")
R("R4", "10k", "VBUS_SENSE", "GND", "power")
C("C1", "22uF", "VSYS", "GND", "power", "VSYS bulk")
C("C2", "22uF", "VSYS", "GND", "power", "VSYS bulk")
part("U1", "TLV62569DBVR", "Regulator_Switching:TLV62569DBV", "Package_TO_SOT_SMD:SOT-23-5",
     {1: "5V_PROT", 2: "GND", 3: "BUCK_SW", 4: "5V_PROT", 5: "BUCK_FB"},
     "C141836", "TLV62569DBVR", "Texas Instruments", block="power", note="2 A sync buck, 1.5 MHz: 5V_PROT 4.3-5.55 V to 3V3")
C("C3", "10uF", "5V_PROT", "GND", "power", "buck input, at U1 pin 4")
# overvoltage protection: U1 (6 V absolute maximum) is the only load on VSYS, so the eFuse sits in front of it
part("U9", "TPS25200DRVR", "RFPM_Rev2:TPS25200", "RFPM_Rev2:DRV0006A_WSON-6-1EP_2x2mm_P0.65mm",
     {1: "5V_PROT", 2: "OVP_ILIM", 3: None, 4: "OVP_EN", 5: "GND", 6: "VSYS", 7: "GND"},
     "C128401", "TPS25200DRVR", "Texas Instruments", block="power",
     note="5 V eFuse: output clamped to 5.55 V max, off above 7.6 V (8.45 V max), input survives 20 V")
R("R44", "150k", "OVP_ILIM", "GND", "power", "U9 current limit 590-710 mA")
R("R45", "300k", "VSYS", "OVP_EN", "power", "U9 enable: 300k keeps EN below its 7 V limit (datasheet 7.3.1)")
C("C46", "100nF", "VSYS", "GND", "power", "U9 input, at pin 6")
C("C47", "22uF", "5V_PROT", "GND", "power", "U9 output")
part("D107", "SMAJ6.0A", "Device:D_Zener", "Diode_SMD:D_SMA", {1: "VSYS", 2: "GND"}, "C364284", "SMAJ6.0A", block="power",
     note="unidirectional TVS, cathode (pad 1) to VSYS: 6.67-7.37 V breakdown, 10.3 V clamp, below U9's 20 V")
part("L1", "2.2uH", "Device:L", f"{LIB}:IND-SMD_L3.0-W3.0", {1: "BUCK_SW", 2: "+3V3"},
     "C43389", "SWPA3015S2R2MT", "Sunlord", block="power", note="2.2 uH 2 A (TI table 4 standard LC)")
C("C4", "22uF", "+3V3", "GND", "power", "buck output (TI table 4: 10-47 uF)")
R("R5", "100k", "+3V3", "BUCK_FB", "power", "FB top: 0.6 V x (1 + 100k/22k) = 3.327 V")
R("R6", "22k", "BUCK_FB", "GND", "power", "FB bottom")

# --- PoE: RJ45 (no magnetics), discrete 1CT:1CT transformer, WIZPoE-P1 ---------------------
part("J2", "RJ45", f"{LIB}:KH-RJ45-56-8P8C-D", f"{LIB}:RJ45-TH_KH-RJ45-56-8P8C-D",
     {1: "MDI_TX_P", 2: "MDI_TX_N", 3: "MDI_RX_P", 6: "MDI_RX_N", 4: "POE_SP45", 5: "POE_SP45",
      7: "POE_SP78", 8: "POE_SP78", 13: "CHASSIS", 14: "CHASSIS",
      12: "LED_LINK_A", 11: "LED_LINK_K", 10: "LED_ACT_A", 9: "LED_ACT_K"},
     "C2828082", "KH-RJ45-56-8P8C-D", "Kinghelm", block="poe", note="shielded, LEDs, no magnetics; MDI (W5500 has no auto-MDIX)")
part("T1", "HR601680", f"{LIB}:HR601680", f"{LIB}:SMD-16_L12.7-W7.2-P1.27-LS9.5-BL",
     {1: "ETH_TD_P", 2: "3V3A", 3: "ETH_TD_N", 6: "ETH_RD_P", 7: "3V3A", 8: "ETH_RD_N",
      16: "MDI_TX_P", 15: "POE_VC1A", 14: "MDI_TX_N", 11: "MDI_RX_P", 10: "POE_VC1B", 9: "MDI_RX_N"},
     "C242560", "HR601680", "HanRun", block="poe", note="10/100 1CT:1CT 350 uH, 1500 Vrms; line CTs carry PoE (about 30 mA here)")
# --- on-board isolated 802.3af PD (rev3): Si3404 flyback, values from design/calcs.py ----------
# Reference: Skyworks UG485 / SI3404FB5V3KIT (netlist checked against its PADS file); parts moved to
# JLCPCB Basic where the circuit allows. Primary side = POE_* nets (PoE potential, isolated 1500 Vrms);
# secondary = VSYS/GND (logic).
PRI = "poe"
D_SMA = "Diode_SMD:D_SMA"
R0603 = "Resistor_SMD:R_0603_1608Metric"
R0805 = "Resistor_SMD:R_0805_2012Metric"
C1206 = "Capacitor_SMD:C_1206_3216Metric"
C1210 = "Capacitor_SMD:C_1210_3225Metric"
def P(ref, val, sym, fp, pins, lcsc, mpn, mfr=None, note="", bom=True):
    part(ref, val, sym, fp, pins, lcsc, mpn, mfr, block=PRI, note=note, bom=bom)
def R2(ref, val, fp, a, b, lcsc, mpn, note=""):
    P(ref, val, "Device:R", fp, {1: a, 2: b}, lcsc, mpn, note=note)
def C2(ref, val, fp, a, b, lcsc, mpn, note=""):
    P(ref, val, "Device:C", fp, {1: a, 2: b}, lcsc, mpn, note=note)
# input: two bridges (mode A centre taps, mode B spare pairs), TVS, ferrites
P("D101", "MB10S", f"{LIB}:MB10S", f"{LIB}:MBS_MDD_MB10S",
  {1: "POE_BR_P", 2: "POE_BR_N", 3: "POE_VC1A", 4: "POE_VC1B"}, "C2488", "MB10S-50MIL", "MDD",
  note="mode A (centre taps), Basic; MDD pinout 1 +, 2 -, 3/4 AC (KiCad MB6S differs); footprint pad order to verify")
P("D102", "MB10S", f"{LIB}:MB10S", f"{LIB}:MBS_MDD_MB10S",
  {1: "POE_BR_P", 2: "POE_BR_N", 3: "POE_SP45", 4: "POE_SP78"}, "C2488", "MB10S-50MIL", "MDD",
  note="mode B (spare pairs), Basic; MDD pinout 1 +, 2 -, 3/4 AC")
P("D103", "SMAJ58A", "Device:D_Zener", D_SMA, {1: "POE_BR_P", 2: "POE_BR_N"}, "C19077554", "SMAJ58A", note="unidirectional TVS, cathode (pad 1) to BR_P; clamps 93.6 V < 100 V abs max (Preferred)")
P("FB101", "600R@100MHz", "Device:FerriteBead_Small", "Inductor_SMD:L_0603_1608Metric", {1: "POE_BR_P", 2: "POE_VPOS"}, "C1002", "GZ1608D601TF", "Sunlord", note="UG485 L1")
P("FB102", "600R@100MHz", "Device:FerriteBead_Small", "Inductor_SMD:L_0603_1608Metric", {1: "POE_BR_N", 2: "POE_VNEG"}, "C1002", "GZ1608D601TF", "Sunlord", note="UG485 L3")
# detection, class, frequency
R2("R101", "4.7R", R0603, "POE_VPOS", "POE_CDET", "C23164", "0603WAF470KT5E", "in series with CDET (UG485 checklist 2a)")
C2("C101", "100nF 100V", C0805, "POE_CDET", "POE_VNEG", "C28233", "CL21B104KCFNNNE", "CDET 0.05-0.12 uF")
R2("R102", "22k", R0402, "POE_VPOS", "POE_RDETM", "C25768", "0402WGF2202TCE", "RDET 22k + 2.2k = 24.2k")
R2("R103", "2.2k", R0402, "POE_RDETM", "POE_RDET", "C25879", "0402WGF2201TCE", "RDET")
R2("R104", "100R", R0402, "POE_VNEG", "POE_RCLM", "C25076", "0402WGF1000TCE", "RCLASS 100 + 33 = 133 ohm, Class 1")
R2("R105", "33R", R0402, "POE_RCLM", "POE_RCL", "C25105", "0402WGF330JTCE", "RCLASS")
R2("R106", "100k", R0402, "POE_VPOS", "POE_RFREQ", "C25741", "0402WGF1003TCE", "RFREQ, ~195 kHz")
P("U101", "Si3404-A-GMR", f"{LIB}:Si3404", f"{LIB}:Si3404_QFN-20-1EP_4x4mm",
  {1: "POE_ISNS", 2: "POE_VPOS", 3: "POE_EROUT", 4: "POE_VSS", 5: "POE_VDD", 6: "POE_RDET", 7: "POE_VNEG",
   8: "POE_ISNS", 9: "POE_RCL", 10: "POE_RFREQ", 11: "POE_VNEG", 12: "POE_VNEG", 13: "POE_VPOS", 14: "POE_VNEG",
   15: "POE_VNEG", 16: None, 17: "POE_VNEG", 18: "POE_SWO", 19: "POE_VSS", 20: "POE_VNEG", 21: "POE_VNEG"},
  "C461934", "Si3404-A-GMR", "Skyworks", note="PD + flyback; FBH (2) to VPOS, FBL (4) to VSS, HSO (8) to ISNS, VT15 (16) open, NC pins 7, 11, 12, 14, 15, 17, 20 and ePad to VNEG: datasheet table 5.1 \"Connect to VNEG for better thermal performance\" (kit netlist too)")
R2("R107", "1R", R0805, "POE_ISNS", "POE_VSS", "C25271", "0805W8F100KT5E", "RSENSE: 270 mA trip")
C2("C102", "100nF", C0402, "POE_VDD", "POE_VSS", "C1525", "CL05B104KO5NNNC", "CREG 82-220 nF")
C2("C103", "10uF 100V", C1210, "POE_VPOS", "POE_VSS", "C5156756", "FS32X106K101EGG", "input bulk + hot loop")
C2("C104", "10uF 100V", C1210, "POE_VPOS", "POE_VSS", "C5156756", "FS32X106K101EGG", "input bulk + hot loop")
C2("C105", "100nF 100V", C0805, "POE_VPOS", "POE_VSS", "C28233", "CL21B104KCFNNNE", "HF decoupling at T101/U101")
# transformer and primary clamp (dot on 3 and on 8,7: 3 to VPOS, 4 to SWO, 8,7 to GND, 10,9 to the diode)
P("T101", "PA1260NLT", f"{LIB}:PA1260NLT", f"{LIB}:PA1260NLT",
  {1: None, 2: None, 3: "POE_VPOS", 4: "POE_SWO", 5: None, 6: None, 7: "GND", 8: "GND", 9: "VSEC", 10: "VSEC"},
  "C6730248", "PA1260NLT", "Pulse", note="77.4 uH, Np:Ns 3.67, 1500 Vrms; JLCPCB stock 0 on 2026-11-28: consign ~30 from Mouser; aux 2-1 unused")
P("D104", "SMAJ30A", "Device:D_Zener", D_SMA, {1: "POE_CLAMP", 2: "POE_VPOS"}, "C19077547", "SMAJ30A", note="unidirectional TVS clamp: cathode (pad 1) on POE_CLAMP, anode on POE_VPOS (conducts in breakdown only); drain peak ~95 V (Preferred)")
P("D105", "M7", "Device:D", D_SMA, {1: "POE_CLAMP", 2: "POE_SWO"}, "C95872", "M7", note="clamp diode (UG485 S1B), Basic")
# secondary
P("D106", "SS34", "Device:D_Schottky", D_SMA, {1: "VSYS", 2: "VSEC"}, "C8678", "SS34", note="output rectifier, 40 V 3 A, Basic")
C2("C106", "1nF", "Capacitor_SMD:C_0603_1608Metric", "VSEC", "SNUB", "C1588", "CL10B102KB8NNNC", "RC snubber across D106 (UG485 C3)")
R2("R108", "10R", R0805, "SNUB", "VSYS", "C17415", "0805W8F100JT5E", "RC snubber (UG485 R4), ~0.08 W")
C2("C107", "100uF", C1206, "VSYS", "GND", "C15008", "CL31A107MQHNNNE", "flyback output")
C2("C108", "100uF", C1206, "VSYS", "GND", "C15008", "CL31A107MQHNNNE", "flyback output")
C2("C109", "22uF 25V", C1206, "VSYS", "GND", "C12891", "CL31A226KAHNNNE", "flyback output HF")
# feedback across the isolation: TLV431 + PC817 (kit: VOUT-R9-R11/R12 node, TLV431 K = opto K, R16+C26 K-REF)
R2("R109", "10R", R0402, "VSYS", "FB_INJ", "C25077", "0402WGF100JTCE", "loop injection point (kit R9); Bode test between VSYS and FB_INJ")
R2("R110", "1k", R0402, "FB_INJ", "FB_OPTO_A", "C11702", "0402WGF1001TCE", "opto LED resistor")
R2("R111", "100k", R0402, "FB_INJ", "FB_REF", "C25741", "0402WGF1003TCE", "divider top: 1.24 V x (1 + 100k/33k) = 5.0 V")
R2("R112", "33k", R0402, "FB_REF", "GND", "C25779", "0402WGF3302TCE", "divider bottom")
P("U103", "TLV431AIDBZR", f"{LIB}:TLV431_DBZ", "Package_TO_SOT_SMD:SOT-23", {1: "FB_REF", 2: "FB_OPTO_K", 3: "GND"},
  "C56765", "TLV431AIDBZR", "Texas Instruments", note="1.24 V shunt; DBZ pinout REF 1, CATHODE 2, ANODE 3 (TI SLVS139Z table 4-1; KiCad TL431DBZ differs)")
C2("C110", "10nF", C0402, "FB_OPTO_K", "FB_COMP", "C15195", "CL05B103KB5NNNC", "type II comp C26")
R2("R113", "10k", R0402, "FB_COMP", "FB_REF", "C25744", "0402WGF1002TCE", "type II comp R16")
P("U102", "LTV-817S-TA1-C", "Isolator:LTV-817S", "Package_DIP:SMDIP-4_W9.53mm", {1: "FB_OPTO_A", 2: "FB_OPTO_K", 3: "POE_VSS", 4: "POE_EROUT"},
  "C109227", "LTV-817S-TA1-C", "Lite-On", note="5 kVrms, CTR 200-400 %, Basic (PC817-C-F-AW is DIP-4); collector on EROUT, emitter on VSS (kit U2)")
R2("R114", "4.7k", R0402, "POE_VDD", "POE_EROUT", "C25900", "0402WGF4701TCE", "EROUT pull-up (kit R10)")
P("R115", "DNP", "Device:R", R0402, {1: "POE_EROUT", 2: "POE_ERC"}, None, None, note="not fitted: EROUT RC for loop tuning (kit R13)", bom=False)
P("C111", "DNP", "Device:C", C0402, {1: "POE_ERC", 2: "POE_VSS"}, None, None, note="not fitted: EROUT RC for loop tuning (kit C27)", bom=False)
# Y-caps (kit C1 VPOS-VOUT, C28 VSS-GNDI), each two 2 kV 1206 in series
C2("C112", "1nF 2kV", C1206, "POE_VPOS", "YC1", "C9196", "1206B102K202NT", "Y-cap VPOS-VSYS (series pair)")
C2("C113", "1nF 2kV", C1206, "YC1", "VSYS", "C9196", "1206B102K202NT", "Y-cap VPOS-VSYS (series pair)")
C2("C114", "1nF 2kV", C1206, "POE_VSS", "YC2", "C9196", "1206B102K202NT", "Y-cap VSS-GND (series pair)")
C2("C115", "1nF 2kV", C1206, "YC2", "GND", "C9196", "1206B102K202NT", "Y-cap VSS-GND (series pair)")
# Bob Smith termination: 75R + 10 nF (100 V, DC block for PoE) per pair to one node, 1 nF 2 kV to chassis
R("R7", "75R", "POE_VC1A", "BS1", "poe")
R("R8", "75R", "POE_VC1B", "BS2", "poe")
R("R9", "75R", "POE_SP45", "BS3", "poe")
R("R10", "75R", "POE_SP78", "BS4", "poe")
C("C5", "10nF 100V", "BS1", "BS_COM", "poe")
C("C6", "10nF 100V", "BS2", "BS_COM", "poe")
C("C7", "10nF 100V", "BS3", "BS_COM", "poe")
C("C8", "10nF 100V", "BS4", "BS_COM", "poe")
C("C9", "1nF 2kV", "BS_COM", "CHASSIS", "poe", "Bob Smith to chassis")
C("C10", "1nF 2kV", "CHASSIS", "GND", "poe", "chassis to logic GND (as WIZnet C3)")

# --- W5500 Ethernet -------------------------------------------------------------------------
w = {1: "W_TXN", 2: "W_TXP", 5: "W_RXN", 6: "W_RXP",
     4: "3V3A", 8: "3V3A", 11: "3V3A", 15: "3V3A", 17: "3V3A", 21: "3V3A",
     3: "GND", 9: "GND", 14: "GND", 16: "GND", 19: "GND", 48: "GND", 29: "GND", 23: "GND",
     28: "+3V3", 43: "+3V3", 44: "+3V3", 45: "+3V3",
     10: "W_EXRES", 20: "W_TOCAP", 22: "W_1V2O", 30: "W_XI", 31: "W_XO",
     32: "SPI_CS", 33: "SPI_SCK", 34: "SPI_MISO", 35: "SPI_MOSI", 36: "W_INT", 37: "W_RST",
     25: "LED_LINK_K", 27: "LED_ACT_K",
     7: None, 12: None, 13: None, 18: None, 24: None, 26: None, 38: None, 39: None, 40: None,
     41: None, 42: None, 46: None, 47: None}
part("U3", "W5500", "Interface_Ethernet:W5500", "Package_QFP:LQFP-48_7x7mm_P0.5mm", w,
     "C32843", "W5500", "WIZnet", block="eth", note="PMODE 111: all capable, auto-negotiation")
part("FB1", "120R@100MHz", "Device:FerriteBead_Small", "Inductor_SMD:L_0603_1608Metric", {1: "+3V3", 2: "3V3A"},
     "C12391", "GZ1608D121TF", "Sunlord", block="eth", note="3V3 to W5500 analog supply")
C("C11", "4.7uF", "3V3A", "GND", "eth", "AVDD bulk")
for i, ref in enumerate(["C12", "C13", "C14", "C15", "C16", "C17"]):
    C(ref, "100nF", "3V3A", "GND", "eth", "AVDD, one per pin 4/8/11/15/17/21")
C("C18", "100nF", "+3V3", "GND", "eth", "VDD pin 28")
C("C19", "4.7uF", "W_TOCAP", "GND", "eth", "TOCAP: datasheet 4.7 uF, short trace")
C("C20", "10nF", "W_1V2O", "GND", "eth", "1V2O: datasheet 10 nF")
R("R11", "12.4k 1%", "W_EXRES", "GND", "eth", "EXRES1 to AGND, datasheet")
part("Y1", "25MHz", "Device:Crystal_GND24", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
     {1: "W_XI", 2: "GND", 3: "W_XO_C", 4: "GND"}, "C9006", "X322525MOB4SI", "YXC", block="eth",
     note="CL 12 pF, +-10 ppm: 2 x 18 pF + ~3 pF stray")
R("R12", "1M", "W_XI", "W_XO", "eth", "crystal bias (WIZnet R24)")
part("R13", "0R", "Device:R", R0402, {1: "W_XO", 2: "W_XO_C"}, "C17168", "0402WGF0000TCE", block="eth",
     note="drive-level option (WIZnet R23)")
C("C21", "18pF", "W_XI", "GND", "eth")
C("C22", "18pF", "W_XO_C", "GND", "eth")
R("R14", "4.7k", "+3V3", "SPI_CS", "eth", "SCSn idle high while RP2040 boots")
R("R15", "4.7k", "+3V3", "W_INT", "eth")
R("R16", "4.7k", "+3V3", "W_RST", "eth")
# TX: 3.3R series, 49.9R to the transformer centre-tap supply; RX: 6.8 nF AC coupling, 49.9R to a 100 nF node
R("R17", "3.3R", "W_TXP", "ETH_TD_P", "eth")
R("R18", "3.3R", "W_TXN", "ETH_TD_N", "eth")
R("R19", "49.9R", "ETH_TD_P", "3V3A", "eth")
R("R20", "49.9R", "ETH_TD_N", "3V3A", "eth")
part("C23", "6.8nF", "Device:C", C0402, {1: "ETH_RD_P", 2: "ETH_RXC_P"}, "C1542", "0402B682K500NT", block="eth")
part("C24", "6.8nF", "Device:C", C0402, {1: "ETH_RD_N", 2: "ETH_RXC_N"}, "C1542", "0402B682K500NT", block="eth")
R("R21", "3.3R", "ETH_RXC_P", "W_RXP", "eth")
R("R22", "3.3R", "ETH_RXC_N", "W_RXN", "eth")
R("R23", "49.9R", "ETH_RXC_P", "ETH_RX_TERM", "eth")
R("R24", "49.9R", "ETH_RXC_N", "ETH_RX_TERM", "eth")
C("C25", "100nF", "ETH_RX_TERM", "GND", "eth")
C("C26", "100nF", "3V3A", "GND", "eth", "transformer centre taps")
R("R25", "330R", "+3V3", "LED_LINK_A", "eth", "link LED (RJ45 left)")
R("R26", "330R", "+3V3", "LED_ACT_A", "eth", "activity LED (RJ45 right)")

# --- RP2040, flash, crystal, buttons, SWD ---------------------------------------------------
u = {1: "+3V3", 10: "+3V3", 22: "+3V3", 33: "+3V3", 42: "+3V3", 49: "+3V3",
     43: "+3V3", 44: "+3V3", 48: "+3V3", 45: "+1V1", 23: "+1V1", 50: "+1V1", 57: "GND",
     19: "GND", 20: "XIN", 21: "XOUT", 24: "SWCLK", 25: "SWDIO", 26: "RUN",
     46: "USB_DN_MCU", 47: "USB_DP_MCU",
     51: "QSPI_SD3", 52: "QSPI_SCLK", 53: "QSPI_SD0", 54: "QSPI_SD2", 55: "QSPI_SD1", 56: "QSPI_SS",
     6: "I2C_SDA", 7: "I2C_SCL", 27: "SPI_MISO", 28: "SPI_CS", 29: "SPI_SCK", 30: "SPI_MOSI",
     31: "W_RST", 32: "W_INT", 34: "FACTORY_RESET", 36: "VBUS_SENSE", 37: "LED_STATUS", 39: "MAINS_OK",
     3: "IN1", 5: "IN2"}
for p in (2, 4, 8, 9, 11, 12, 13, 14, 15, 16, 17, 18, 35, 38, 40, 41):
    u[p] = None
part("U4", "RP2040", "MCU_RaspberryPi:RP2040", "Package_DFN_QFN:QFN-56-1EP_7x7mm_P0.4mm_EP3.2x3.2mm", u,
     "C2040", "RP2040", "Raspberry Pi", block="mcu", note="firmware board = pico")
for ref in ["C27", "C28", "C29", "C30", "C31", "C32"]:
    C(ref, "100nF", "+3V3", "GND", "mcu", "IOVDD" if ref == "C27" else "")
C("C33", "100nF", "+3V3", "GND", "mcu", "ADC_AVDD")
C("C34", "100nF", "+3V3", "GND", "mcu", "USB_VDD")
C("C35", "1uF", "+3V3", "GND", "mcu", "VREG_VIN")
C("C36", "1uF", "+1V1", "GND", "mcu", "VREG_VOUT")
C("C37", "100nF", "+1V1", "GND", "mcu", "DVDD pin 23")
C("C38", "100nF", "+1V1", "GND", "mcu", "DVDD pin 50")
C("C39", "10uF", "+3V3", "GND", "mcu", "3V3 bulk near RP2040")
R("R27", "27R", "USB_DP_MCU", "USB_DP", "mcu", "USB series (Pico)")
R("R28", "27R", "USB_DN_MCU", "USB_DN", "mcu", "USB series (Pico)")
part("Y2", "12MHz", "Device:Crystal_GND24", "Crystal:Crystal_SMD_3225-4Pin_3.2x2.5mm",
     {1: "XIN", 2: "GND", 3: "XOSC_C", 4: "GND"}, "C20625731", "ABM8-272-T3", "Abracon", block="mcu",
     note="as on the Pico (CL 10 pF, 2 x 15 pF, 1k series)")
R("R29", "1k", "XOUT", "XOSC_C", "mcu", "XOUT series, Pico")
C("C40", "15pF", "XIN", "GND", "mcu")
C("C41", "15pF", "XOSC_C", "GND", "mcu")
part("U5", "W25Q16JVSNIQ", "Memory_Flash:W25Q16JVSS", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
     {1: "QSPI_SS", 2: "QSPI_SD1", 3: "QSPI_SD2", 4: "GND", 5: "QSPI_SD0", 6: "QSPI_SCLK", 7: "QSPI_SD3", 8: "+3V3"},
     "C2456211", "W25Q16JVSNIQ", "Winbond", block="mcu",
     note="2 MB, matches board = pico; SN = 150 mil SOIC-8 (the board's pads). Was W25Q16JVSSIQ (SS = 208 mil), "
          "refused by JLCPCB assembly 2026-11-05")
C("C42", "100nF", "+3V3", "GND", "mcu", "flash")
TS1187 = "Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A"
R("R30", "1k", "QSPI_SS", "BOOTSEL_SW", "mcu", "BOOTSEL: hold at reset for USB boot (Pico)")
part("SW1", "BOOTSEL", "Switch:SW_Push", TS1187, {1: "BOOTSEL_SW", 2: "GND"}, "C318884", "TS-1187A-B-A-B", "XKB",
     block="mcu")
R("R31", "1k", "RUN", "RUN_SW", "mcu", "RUN: internal pull-up in RP2040")
part("SW2", "RESET", "Switch:SW_Push", TS1187, {1: "RUN_SW", 2: "GND"}, "C318884", "TS-1187A-B-A-B", "XKB",
     block="mcu")
part("J3", "SWD", "Connector_Generic:Conn_01x03", "Connector_PinHeader_2.54mm:PinHeader_1x03_P2.54mm_Vertical",
     {1: "SWCLK", 2: "GND", 3: "SWDIO"}, None, None, block="mcu", bom=False, note="Pico SWD order; not fitted")
R("R32", "470R", "LED_STATUS", "LED_STATUS_A", "mcu", "GP25 status (LED_BUILTIN)")
part("D2", "Blue", "Device:LED", "LED_SMD:LED_0603_1608Metric", {1: "GND", 2: "LED_STATUS_A"},
     "C2986058", "19-217/BHC-ZL1M2RY/6T", "Everlight", block="mcu", note="status, GP25")

# --- mains sense (rev1, unchanged values) ---------------------------------------------------
R1206 = "Resistor_SMD:R_1206_3216Metric"
part("J4", "230VAC L/N", "Connector:Screw_Terminal_01x02",
     "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
     {1: "AC_L", 2: "AC_N"}, "C8465", "WJ500V-5.08-2P", "Kangnex", block="mains")
part("F1", "T1A 250VAC", "Device:Fuse", "Fuse:Fuse_Schurter_UMT250", {1: "L_FUSED", 2: "AC_L"},
     "C19712559", "SCT1032T1A250V", "SETfuse", block="mains")
for ref, a, b in (("R33", "OPTO_A", "L_FUSED"), ("R34", "N_MID1", "AC_N"), ("R35", "N_MID2", "N_MID1"),
                  ("R36", "OPTO_K", "N_MID2")):
    part(ref, "68k 1206 200V", "Device:R", R1206, {1: a, 2: b}, "C25834", "1206W4F6802T5E", block="mains",
         note="four in series: 1.2 mA peak, 50 mW each")
part("U6", "LTV-814S", "Isolator:LTV-814", "Package_DIP:SMDIP-4_W9.53mm",
     {1: "OPTO_A", 2: "OPTO_K", 3: "GND", 4: "SENSE"}, "C125118", "LTV-814S-TA1", "Lite-On", block="mains",
     note="AC input optocoupler, 5 kVrms")
part("C43", "1uF", "Device:C", C0603, {1: "SENSE", 2: "GND"}, "C5199872", "CL10B105KB8NQNC", block="mains",
     note="bridges zero crossings with R37")
part("R37", "47k", "Device:R", "Resistor_SMD:R_0603_1608Metric", {1: "SENSE", 2: "+3V3"}, "C25819",
     "0603WAF4702T5E", block="mains")
part("U7", "SN74LVC1G14DBVR", "74xGxx:74LVC1G14", "Package_TO_SOT_SMD:SOT-23-5",
     {1: None, 2: "SENSE", 3: "GND", 4: "MAINS_OK", 5: "+3V3"}, "C7835", "SN74LVC1G14DBVR", "Texas Instruments",
     block="mains", note="Schmitt inverter: HIGH = mains present")
C("C44", "100nF", "+3V3", "GND", "mains", "U7")
part("R38", "100R", "Device:R", "Resistor_SMD:R_0603_1608Metric", {1: "LED_G", 2: "MAINS_OK"}, "C22775",
     "0603WAF1000T5E", block="mains")
part("D3", "Green", "Device:LED", "LED_SMD:LED_0805_2012Metric", {1: "GND", 2: "LED_G"}, "C2297",
     "KT-0805G", block="mains", note="mains ON")
part("D4", "Red", "Device:LED", "LED_SMD:LED_0805_2012Metric", {1: "MAINS_OK", 2: "LED_R"}, "C84256",
     "NCD0805R1", block="mains", note="mains OFF")
part("R39", "330R", "Device:R", "Resistor_SMD:R_0603_1608Metric", {1: "+3V3", 2: "LED_R"}, "C105881",
     "RC0603FR-07330RL", block="mains")

# --- ambient temperature, factory reset -----------------------------------------------------
part("U8", "TMP1075DR", "RFPM_Rev2:TMP1075", "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm",
     {1: "I2C_SDA", 2: "I2C_SCL", 3: None, 4: "GND", 5: "GND", 6: "GND", 7: "GND", 8: "+3V3"},
     "C2878381", "TMP1075DR", "Texas Instruments", block="sensor", note="I2C0 0x48, away from U1/U3/U4 heat")
C("C45", "100nF", "+3V3", "GND", "sensor", "U8")
R("R40", "4.7k", "+3V3", "I2C_SDA", "sensor")
R("R41", "4.7k", "+3V3", "I2C_SCL", "sensor")
part("SW3", "FACTORY RESET", "Switch:SW_Push", TS1187, {1: "FACTORY_RESET", 2: "GND"}, "C318884",
     "TS-1187A-B-A-B", "XKB", block="sensor", note="GP22 to GND, hold 10 s (internal pull-up)")

# --- expansion headers (not fitted): I2C0 and two inputs ------------------------------------
HDR4 = "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical"
part("J5", "I2C", "Connector_Generic:Conn_01x04", HDR4, {1: "GND", 2: "+3V3", 3: "I2C_SDA", 4: "I2C_SCL"},
     None, None, block="sensor", bom=False,
     note="not fitted: I2C0 on the TMP1075's bus (pull-ups R40/R41), Qwiic pin order; keep cables short")
part("J6", "INPUTS", "Connector_Generic:Conn_01x04", HDR4, {1: "+3V3", 2: "EXT_IN1", 3: "EXT_IN2", 4: "GND"},
     None, None, block="mcu", bom=False,
     note="not fitted: two inputs, e.g. door contact to GND with the internal pull-up")
R("R42", "1k", "EXT_IN1", "IN1", "mcu", "GP1 input, series protection")
R("R43", "1k", "EXT_IN2", "IN2", "mcu", "GP3 input, series protection")

# --- test pads (aiflow test plan, design/tests.json): adom/testpoint-pad-0-5mm --------------
_tests = json.load(open(os.path.join(HERE, "tests.json")))
_tp = 0
_tp_nets = set()
for _t in _tests:
    for _net in ([_t["net"]] if _t["kind"] in ("dc", "ripple", "waveform", "scope", "bode") else []) + ([_t["ref"]] if _t.get("ref") not in (None, "VSYS") else []):
        if _net in _tp_nets:
            continue
        _tp_nets.add(_net)
        _tp += 1
        if _net == _t["net"] and _t.get("probe"):
            continue   # probed on a part's pad (switch nodes: no stub); the number stays reserved so the others keep theirs
        part(f"TP{_tp}", "TP_0.5mm", "Connector:TestPoint", f"{LIB}:TestPoint_Pad_D0.5mm", {1: _net},
             None, "Adom_TestPoint_D0.5mm", block="test", bom=False, note=f'probe spot for {_net} (test plan {_t["id"]})',
             extra={"page": "adom/testpoint-pad-0-5mm"})

# --- mechanics ------------------------------------------------------------------------------
for i in range(1, 5):
    part(f"H{i}", "M3", "Mechanical:MountingHole", "MountingHole:MountingHole_3.2mm_M3", {}, bom=False,
         block="mech")

out = {"design": "rf-power-monitor-rev3", "lib": LIB, "components": comps,
       "nets": {k: v for k, v in sorted(nets.items())}}
json.dump(out, open(os.path.join(HERE, "netlist.json"), "w"), indent=1)

with open(os.path.join(HERE, "bom.csv"), "w", newline="") as fh:
    wr = csv.writer(fh)
    snap = {}
    sp = os.path.join(HERE, "sourcing", "lcsc_2026-11-28.json")
    if os.path.exists(sp):
        snap = json.load(open(sp))
    wr.writerow(["ref", "value", "function", "mpn", "manufacturer", "package", "source", "lcsc",
                 "stock_checked_2026-11-28", "mpn_url", "note"])
    for c in comps:
        if c.get("exclude_from_bom") or not c.get("mpn") and not c.get("lcsc"):
            continue
        wr.writerow([c["ref"], c["value"], c["block"], c.get("mpn", ""), c.get("mfr", ""),
                     c["fp"].split(":")[1], "LCSC" if c.get("lcsc") else "", c.get("lcsc", ""),
                     (snap.get(c.get("lcsc"), {}) or {}).get("stock", ""),
                     f'https://www.lcsc.com/product-detail/{c["lcsc"]}.html' if c.get("lcsc") else "", c.get("note", "")])

single = [n for n, p in nets.items() if len(p) < 2]
print(f"{len(comps)} parts, {len(nets)} nets, {sum(len(v) for v in nets.values())} pins")
if single:
    print("single-pin nets:", single)
