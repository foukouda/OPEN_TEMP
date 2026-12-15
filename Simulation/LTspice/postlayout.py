"""Post-layout LTspice decks of OPEN_TEMP: the routed board, pin by pin, with the copper of every net.

Usage (from this folder):
    python postlayout.py         # writes the three decks below (does not run LTspice)
    python run_postlayout.py     # runs them in batch, plots, writes results_postlayout.md

Decks:
    07_PostLayout_PDN.cir        AC impedance seen by IC1 at AVDD, IOVDD, REFOUT and REGCAPA,
                                 schematic (kcu = 0) against routed board (kcu = 1)
    08_PostLayout_Ratio.cir      DC: code of the 8 NTC channels and the 2 check channels with the
                                 copper of VEXC, GND, the taps and REFIN1; error in LSB and in degC
    09_PostLayout_Crosstalk.cir  transient: one SPI read (5 MHz SCLK) and the D3 LED switching,
                                 coupled into the analog pins by the extracted capacitances

Inputs: ../PCB/pcb_geometry.json (dump_pcb.py), ../PCB/parasitics.json and pcb_parasitics.lib
(parasitics.py). Every component pin is a node REF_PIN (R1_2, IC1_22 ...); every net is the
.subckt of pcb_parasitics.lib that joins its pins through the extracted copper. kcu scales the
copper (0 = schematic, 1 = routed board) and kc the coupling capacitances (0 = none, 1 = extracted),
so each deck compares the two in one run.

Models (not manufacturer models): IC1 is reduced to what the board sees (2.5 V reference with
0.1 ohm output, AVDD 675 uA plus the REFOUT current, IOVDD 80 uA, 3.3 nA on the buffered inputs,
1.8 V regulators); IC6 and IC10 are the behavioural models of decks 01-03 in deck 07, and their
steady-state equivalents in decks 08 and 09 (regulator held at the FB divider, switch of 36 mohm).
Values come from the board itself (footprint values), not typed again here.
"""
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
PCB = os.path.normpath(os.path.join(HERE, "..", "PCB"))
GEO = json.load(open(os.path.join(PCB, "pcb_geometry.json"), encoding="utf-8"))
PAR = json.load(open(os.path.join(PCB, "parasitics.json"), encoding="utf-8"))

LSB = 2 ** 24
MODELS = [
    ".model LED_RED D(Is=9.4e-14 N=3 Rs=10 Cjo=20p type=LED)",
    ".model LED_GRN D(Is=7.1e-15 N=3 Rs=10 Cjo=20p type=LED)",
]
AC_NETS = {"+3V3_J9", "+3V3_FB", "+3.3V", "+3.0VA", "VEXC", "Net-(IC1-REGCAPA)", "Net-(IC1-REGCAPD)",
           "Net-(IC1-REFIN1(+))"}
ANALOG = re.compile(r"^(VEXC|NTC\d_[HL]|ADC_NTC\d|ADC_CAL(_HOT)?|CAL(_HOT)?_TAP|AIN1\d|"
                    r"Net-\(IC1-REFIN1\(\+\)\)|Net-\(R4[3]-Pad2\)|Net-\(R38-Pad2\)|Net-\(IC1-REGCAP[AD]\))$")
DIGITAL = re.compile(r"^(ADC_)?(~\{CS\}|~\{SYNC\}|SCLK|DIN|DOUT(_~\{RDY\})?|CLK|PG_3V0A)$|^Net-\((D2-K|IC7-2Y|D3-A|D2-A)\)$")


def short(n):
    return n.split("/")[-1]


def safe(name):
    return re.sub(r"[^A-Za-z0-9]+", "_", short(name)).strip("_") or "NONET"


def value(v):
    m = re.match(r"\s*(?:RP_)?([\d.]+)\s*([pnuµmkM]?)", v)
    num, pre = m.groups()
    return num + {"µ": "u", "M": "Meg"}.get(pre, pre)


def size_of(fpid):
    for s, esl in (("0402", "0.4n"), ("0603", "0.6n"), ("0805", "0.8n"), ("1206", "1n")):
        if s in fpid:
            return esl
    return "0.5n"


def esr(v):
    x = float(re.match(r"[\d.]+", v).group(0)) * {"p": 1e-12, "n": 1e-9, "u": 1e-6}[v[-1]]
    return "5m" if x >= 10e-6 else "10m" if x >= 1e-6 or x < 50e-9 else "20m"


# ------------------------------------------------------------------ board netlist
def nets_block(ac=False, digital_ac=False):
    """Instances of the net subcircuits; pins of the same copper piece aliased with 1 uohm."""
    L = ["* --- copper of every net (pcb_parasitics.lib); kcu = 0 schematic, 1 routed board"]
    for r in PAR["nets"]:
        net = short(r["net"])
        kind = "PCBL" if ac and (net in AC_NETS) and any("L" in b for b in r["branches"]) else "PCB"
        L.append(f"X_{safe(r['net'])} " + " ".join(r["node_names"]) + f" {kind}_{safe(r['net'])} params: k={{kcu}}")
        for name, k in r["port_of"].items():
            if name != r["node_names"][k]:
                L.append(f"R_alias_{name} {name} {r['node_names'][k]} 1u")
    return L


def passives():
    L = ["* --- passives (values read from the board)"]
    for fp in sorted(GEO["footprints"], key=lambda f: f["ref"]):
        ref, val, pads = fp["ref"], fp["value"], {p["num"]: p for p in fp["pads"] if p["net"]}
        if re.match(r"^R\d", ref):
            L.append(f"R{ref} {ref}_1 {ref}_2 {value(val)}")
        elif re.match(r"^RN\d", ref):
            for a in range(1, 5):
                L.append(f"R{ref}_{a} {ref}_{a} {ref}_{9 - a} {value(val)}")
        elif re.match(r"^C\d", ref):
            v = value(val).replace("u", "u").rstrip()
            v = v if v[-1] in "pnu" else v + "u"
            L.append(f"C{ref} {ref}_1 {ref}_2 {v} Rser={'10m' if 'C0G' in val else esr(v)} Lser={size_of(fp['fpid'])}")
        elif ref == "FB1":
            L.append("* FB1 BLM18AG601SN1D: 600 ohm at 100 MHz, DCR 0.38 ohm max (not a Murata model)")
            L.append("LFB1 FB1_2 FB1_1 1.5u Rser=0.25 Rpar=600 Cpar=1.5p")
        elif ref in ("D1", "D3"):
            L.append(f"D{ref} {ref}_2 {ref}_1 {'LED_RED' if ref == 'D1' else 'LED_GRN'}")
        elif ref == "D2":
            L.append("DD2 D2_2 D2_1 LED_GRN")
    return L


def probes():
    L = ["* --- NTC probes on J1 ... J8 (pin 1 = NTCx_H, pin 2 = NTCx_L), beta model, cable Rcab"]
    for k in range(1, 9):
        L.append(f"R_NTC{k} J{k}_1 J{k}_2 {{10k*exp(3988*(1/(T+273.15)-1/298.15))+Rcab}}")
    return L


def ic1(digital=False):
    L = ["* --- IC1 AD7124-8 as the board sees it (not an ADI model)",
         "R_IC1_A23 IC1_avss IC1_23 50m",
         "R_IC1_A33 IC1_avss IC1_33 50m",
         "V_REFOUT IC1_ref IC1_avss 2.5",
         "L_REFOUT IC1_ref IC1_rl {Lro+1p}",
         "R_REFOUT IC1_rl IC1_22 0.1",
         "B_AVDD IC1_26 IC1_avss I=675u*limit(V(IC1_26,IC1_avss)/2.7,0,1)-I(V_REFOUT)",
         "B_IOVDD IC1_2 IC1_3 I=80u*limit(V(IC1_2,IC1_3)/3.0,0,1)",
         "V_RCA IC1_rca IC1_avss 1.8",
         "R_RCA IC1_rca IC1_24 10",
         "V_RCD IC1_rcd IC1_3 1.8",
         "R_RCD IC1_rcd IC1_1 10"]
    for pin in range(4, 17):                     # AIN0-AIN7, REFIN1(+), REFIN1(-), AIN8, AIN9, AIN10
        L.append(f"I_IN{pin} IC1_{pin} IC1_avss 3.3n")
    if digital:
        L += ["* digital pins: 5 pF inputs, DOUT driven by IC1 (25 ohm)",
              "C_IC1_27 IC1_27 IC1_3 5p", "C_IC1_29 IC1_29 IC1_3 5p", "C_IC1_30 IC1_30 IC1_3 5p",
              "C_IC1_32 IC1_32 IC1_3 5p",
              "B_DOUT IC1_dout IC1_3 V=3.3*V(dpat)", "R_DOUT IC1_dout IC1_28 25",
              "* CLK pin: 614.4 kHz output when clko = 1 (CLK_SEL = 01), high impedance otherwise",
              "B_CLK IC1_clk IC1_3 V=clko*3.3*V(ckpat)", "R_CLK IC1_clk IC1_31 {50+1e9*(1-clko)}"]
    else:
        L += ["R_IC1_27 IC1_27 IC1_3 1G", "R_IC1_28 IC1_28 IC1_3 1G", "R_IC1_29 IC1_29 IC1_3 1G",
              "R_IC1_30 IC1_30 IC1_3 1G", "R_IC1_31 IC1_31 IC1_3 1G", "R_IC1_32 IC1_32 IC1_3 1G"]
    return L


def ic6_ic10(behavioural):
    L = ["* --- IC6 TPS7A90 (pins 9, 10 IN; 1, 2 OUT; 4, 11 GND; 3 FB; 5 PG; 6 SS_CTRL; 7 EN; 8 NR/SS)",
         "R_IC6_I9 IC6_in IC6_9 20m", "R_IC6_I10 IC6_in IC6_10 20m",
         "R_IC6_O1 IC6_out IC6_1 20m", "R_IC6_O2 IC6_out IC6_2 20m",
         "R_IC6_G4 IC6_gnd IC6_4 20m", "R_IC6_G11 IC6_gnd IC6_11 20m"]
    if behavioural:
        L.append("X_IC6 IC6_in IC6_7 IC6_6 IC6_8 IC6_3 IC6_5 IC6_out IC6_gnd TPS7A90_BEHAV")
    else:
        L += ["* steady state: OUT regulated so that FB = 0.8 V, input current = output current + 2.1 mA",
              "V_IC6REF IC6_vr IC6_gnd 0.8",
              "E_IC6 IC6_eo IC6_gnd IC6_vr IC6_3 1e5",
              "V_IC6S IC6_eo IC6_eo2 0",
              "R_IC6S IC6_eo2 IC6_out 5m",
              "F_IC6 IC6_in IC6_gnd V_IC6S 1",
              "I_IC6GND IC6_in IC6_gnd 2.1m",
              "R_IC6_EN IC6_7 IC6_gnd 10Meg", "R_IC6_SS IC6_6 IC6_gnd 10Meg",
              "R_IC6_NR IC6_8 IC6_gnd 1G",
              "R_IC6_PG IC6_5 IC6_gnd 1G"]        # PG released: open drain off, R35 pulls it up
    L += ["* --- IC10 TPS259521 (pins 3, 4 IN; 2 EN; 5 OUT; 7 ILM; 8, 9 GND)",
          "R_IC10_I3 IC10_in IC10_3 10m", "R_IC10_I4 IC10_in IC10_4 10m",
          "R_IC10_G8 IC10_gnd IC10_8 20m", "R_IC10_G9 IC10_gnd IC10_9 20m"]
    if behavioural:
        L.append("X_IC10 IC10_in IC10_2 IC10_7 IC10_5 IC10_gnd TPS259521_BEHAV")
    else:
        L += ["R_IC10_ON IC10_in IC10_5 36m", "I_IC10Q IC10_in IC10_gnd 175u",
              "R_IC10_EN IC10_2 IC10_gnd 10Meg", "R_IC10_ILM IC10_7 IC10_gnd 10Meg"]
    return L


def ic7():
    """SN74LVC2G04: 1A pin 1 -> 1Y pin 6, 2A pin 3 -> 2Y pin 4, GND 2, VCC 5; 25 ohm outputs.
    Output currents are taken from VCC (high) or returned to GND (low), through the right pins."""
    L = ["* --- IC7 SN74LVC2G04 (inverters with a smooth threshold, 25 ohm outputs)"]
    for a, y in (("1", "6"), ("3", "4")):
        # tanh and not a comparison: a hard switch stops the transient solver at the ~CS edge
        hi = f"(0.5+0.5*tanh((0.5*V(IC7_5,IC7_2)-V(IC7_{a},IC7_2))/0.1))"
        L.append(f"B_IC7H{y} IC7_5 IC7_{y} I={hi}*(V(IC7_5)-V(IC7_{y}))/25")
        L.append(f"B_IC7L{y} IC7_{y} IC7_2 I=(1-{hi})*(V(IC7_{y})-V(IC7_2))/25")
    L += ["R_IC7_1 IC7_1 IC7_2 1G", "R_IC7_3 IC7_3 IC7_2 1G", "I_IC7Q IC7_5 IC7_2 1u"]
    return L


def esd(on=True):
    L = ["* --- IC2 ... IC5 TPD4E1U06: leakage on every line (ileak, 10 nA max at 2.5 V)"]
    for fp in GEO["footprints"]:
        if fp["ref"] in ("IC2", "IC3", "IC4", "IC5"):
            for p in fp["pads"]:
                if p["net"] and p["net"].startswith("NTC"):
                    L.append(f"I_{fp['ref']}_{p['num']} {fp['ref']}_{p['num']} {fp['ref']}_2 {{ileak}}")
    return L


def host(transient=False, dc=True):
    """Host at the far end of a 10 cm ribbon (assumption): 3.3 V on pin 1, GND on 2/4/6/8, SPI drivers."""
    L = ["* --- host: 3.3 V and SPI drivers through 10 cm of ribbon (100 nH, 50 mohm per wire: assumption)",
         "V_HOST host_p 0 {Vh}",
         "L_W1 host_p J9_1 100n Rser=50m"]
    for p in ("2", "4", "6", "8"):
        L.append(f"L_W{p} 0 J9_{p} 100n Rser=50m")
    if transient:
        # SPI mode 3: SCLK idles high; one 32-bit read starting at 20 us
        t0, half = 20e-6, 100e-9
        L += [f"V_CS hcs 0 PWL(0 3.3 {t0:.9g} 3.3 {t0 + 2e-9:.9g} 0 {t0 + 7e-6:.9g} 0 {t0 + 7e-6 + 2e-9:.9g} 3.3)",
              f"V_SCLK hsck 0 PULSE(3.3 0 {t0 + 0.2e-6:.9g} 2n 2n {half - 2e-9:.9g} {2 * half:.9g} 32)",
              f"V_DIN hdin 0 PULSE(0 3.3 {t0 + 0.2e-6:.9g} 2n 2n {2 * half - 2e-9:.9g} {4 * half:.9g} 16)",
              "* smooth edges (about 2 ns), patterns start and stop low\n"
              "B_DPAT dpat 0 V=if((time>20.3u)&(time<26.6u),0.5+0.5*tanh(sin(2*pi*1.25Meg*(time-20.3u)-pi/2)/0.02),0)",
              "B_CKPAT ckpat 0 V=0.5+0.5*tanh(sin(2*pi*614.4k*time-pi/2)/0.01)",
              "V_SYNC hsync 0 3.3"]
    else:
        L += ["V_CS hcs 0 {Vcs}", "V_SCLK hsck 0 3.3", "V_DIN hdin 0 3.3", "V_SYNC hsync 0 3.3"]
    for src, pin in (("hcs", "3"), ("hsck", "5"), ("hdin", "7"), ("hsync", "10")):
        L.append(f"R_D{pin} {src} hd{pin} 25")
        L.append(f"L_W{pin} hd{pin} J9_{pin} 100n Rser=50m")
    L += ["L_W9 hd9 J9_9 100n Rser=50m", "C_H9 hd9 0 5p"]
    return L


def couplings(threshold_pF=0.001):
    """Extracted coupling capacitances between a digital or supply net and an analog net,
    and between analog nets, lumped between the first pins of each net."""
    first = {short(r["net"]): r["node_names"][0] for r in PAR["nets"]}
    L = ["* --- coupling capacitances (parasitics.json), scaled by kc"]
    n = 0
    for c in PAR["couplings"]:
        a, b = short(c["a"]), short(c["b"])
        if c["C_pF"] < threshold_pF or a not in first or b not in first:
            continue
        an, bn = bool(ANALOG.match(a)), bool(ANALOG.match(b))
        if not (an or bn):
            continue
        n += 1
        L.append(f"C_X{n} {first[a]} {first[b]} {{1e-18+kc*{c['C_pF']:.5g}p}} ; {a} - {b}")
    return L


def header(title, lines):
    return [f"* OPEN_TEMP - {title}", "* Generated by postlayout.py from the routed board. Do not edit by hand.",
            *[f"* {x}" for x in lines], ""]


def common(behavioural, digital, transient, ac):
    L = []
    L += nets_block(ac=ac)
    L += passives()
    L += probes()
    L += ic1(digital=digital)
    L += ic6_ic10(behavioural)
    L += ic7()
    L += esd()
    L += host(transient=transient)
    L += MODELS
    L.append(".include pcb_parasitics.lib")
    if behavioural:
        L += [".include TPS259521_behav.sub", ".include TPS7A90_behav.sub"]
    return L


# ------------------------------------------------------------------ 07
def deck07():
    pins = [("AVDD", "IC1_26", "IC1_23"), ("IOVDD", "IC1_2", "IC1_3"), ("REFOUT", "IC1_22", "IC1_23"),
            ("REGCAPA", "IC1_24", "IC1_23")]
    L = header("07 - Post-layout PDN: impedance seen by IC1 at its supply and reference pins", [
        "A 1 A AC current is injected into one IC1 pin at a time (sel = 1 ... 4); |V| is the impedance.",
        "kcu = 0: schematic (ideal copper); kcu = 1: routed board, copper R and loop L of the power nets.",
        "GND is the resistive copper only (no inductance): the loop inductance sits in the power nets.",
        "IC6 / IC10: behavioural models of decks 01-03 (not TI models). REFOUT output impedance:",
        "0.1 ohm + Lro (estimate, not published by ADI).",
    ])
    L += common(behavioural=True, digital=False, transient=False, ac=True)
    for i, (name, a, b) in enumerate(pins, 1):
        L.append(f"I_Z{i} {a} {b} 0 AC {{if(sel=={i},1,0)}}")
    L += [".param Vh=3.3 Vcs=3.3 T=25 Rcab=0 ileak=0 kc=0 Lro=10u",
          ".step param kcu list 0 1",
          ".step param sel list 1 2 3 4",
          ".ac dec 50 1k 300Meg",
          ".save " + " ".join(f"V({a}) V({b})" for _, a, b in pins)]
    for name, a, b in pins:
        for f, tag in (("100k", "100k"), ("1Meg", "1M"), ("10Meg", "10M"), ("100Meg", "100M")):
            L.append(f".meas ac Z_{name}_{tag} FIND mag(V({a})-V({b})) AT {f}")
    L += [".options plotwinsize=0", ".end"]
    return L


# ------------------------------------------------------------------ 08
def deck08():
    chans = [(f"NTC{k + 1}", f"IC1_{4 + k}") for k in range(8)] + [("CAL", "IC1_15"), ("CALHOT", "IC1_16")]
    L = header("08 - Post-layout ratiometric accuracy: codes with the routed copper", [
        "Code = 2^24 x (V(AINx) - V(AIN8)) / (V(REFIN1+) - V(REFIN1-)), read at the IC1 pins.",
        "kcu = 0: schematic; kcu = 1: routed board (VEXC on In2, GND plane and pours, taps, REFIN1 tap).",
        "All 8 probes at T (stepped); cs = 1: ~CS high (D3 off), cs = 0: ~CS low (D3 on, more GND current).",
        "IC6 / IC10 in steady state. Copper at 20 C (kcu = 1.02 at 25 C, +0.39 %/K).",
    ])
    L += common(behavioural=False, digital=False, transient=False, ac=False)
    L += ["V_DUMMY dummy 0 0", "R_DUMMY dummy 0 1k",
          ".param Vh=3.3 Vcs={3.3*cs} Rcab=0 ileak=0 kc=0 Lro=0",
          ".step param kcu list 0 1",
          ".step param T list -30 25 150",
          ".step param cs list 0 1",
          ".dc V_DUMMY 0 1 1",
          ".options numdgt=15 reltol=1e-9 abstol=1e-15 vntol=1e-12 gmin=1e-15"]
    vref = "(V(IC1_12)-V(IC1_13))"
    for name, pin in chans:
        L.append(f".meas dc CODE_{name} FIND {LSB}*(V({pin})-V(IC1_14))/{vref} AT 0")
    L += [f".meas dc VREF FIND {vref} AT 0",
          ".meas dc V_REFOUT_TO_REFIN FIND V(IC1_22)-V(IC1_12) AT 0",
          ".meas dc V_AINM_TO_REFM FIND V(IC1_14)-V(IC1_13) AT 0",
          ".meas dc V_AVSS_TO_REFM FIND V(IC1_avss)-V(IC1_13) AT 0",
          ".meas dc I_VEXC FIND -I(V_REFOUT) AT 0",
          ".meas dc V_AVDD FIND V(IC1_26)-V(IC1_23) AT 0",
          ".meas dc V_IOVDD FIND V(IC1_2)-V(IC1_3) AT 0",
          ".meas dc I_HOST FIND -I(V_HOST) AT 0",
          ".end"]
    return L


# ------------------------------------------------------------------ 09
def deck09():
    victims = [(f"NTC{k + 1}", f"IC1_{4 + k}") for k in range(8)] + [("CAL", "IC1_15"), ("CALHOT", "IC1_16")]
    L = header("09 - Post-layout crosstalk: one SPI read and the D3 LED switching, coupled into the analog pins", [
        "~CS low at 20 us, 32 SCLK periods at 5 MHz (mode 3), DIN and DOUT toggling, ~CS high at 27 us.",
        "D3 turns on with ~CS (IC7B): its 0.9 mA flows in +3.3V and GND during the read.",
        "kc = 0: no coupling capacitance; kc = 1: extracted couplings. clko = 1: IC1 outputs its",
        "614.4 kHz clock on CLK (pin 31, TP13); 0: CLK pin unused (default register setting).",
        "Equivalent DC error = area of V(AINx) - V(AIN8) (kc = 1 minus kc = 0) / conversion time.",
    ])
    L += common(behavioural=False, digital=True, transient=True, ac=False)
    L += couplings()
    L += [".param Vh=3.3 T=25 Rcab=0 ileak=0 kcu=1 Lro=10u",
          ".step param kc list 0 1",
          ".step param clko list 0 1",
          ".tran 0 60u 0 1n",
          ".options plotwinsize=0 numdgt=15 reltol=1e-6 abstol=1e-13 vntol=1e-9",
          ".save V(IC1_14) V(IC1_12) V(IC1_13) V(IC1_30) V(IC1_32) " +
          " ".join(f"V({p})" for _, p in victims)]
    for name, pin in victims + [("VREF", "IC1_12")]:
        neg = "IC1_13" if name == "VREF" else "IC1_14"
        d = f"V({pin})-V({neg})"
        L += [f".meas tran BASE_{name} FIND {d} AT 19u",
              f".meas tran HI_{name} MAX {d} FROM 19u TO 60u",
              f".meas tran LO_{name} MIN {d} FROM 19u TO 60u",
              f".meas tran AREA_{name} INTEG {d} FROM 19u TO 60u"]
    L += [".end"]
    return L


def write(name, lines):
    path = os.path.join(HERE, name)
    with open(path, "w", encoding="cp1252", errors="replace", newline="\r\n") as f:
        f.write("\n".join(lines) + "\n")
    print("written:", name, f"({len(lines)} lines)")


if __name__ == "__main__":
    write("07_PostLayout_PDN.cir", deck07())
    write("08_PostLayout_Ratio.cir", deck08())
    write("09_PostLayout_Crosstalk.cir", deck09())
