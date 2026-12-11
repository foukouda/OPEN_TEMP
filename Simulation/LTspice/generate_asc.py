# Generates the OPEN_TEMP LTspice schematics (.asc) as properly wired circuits.
# WARNING: running it overwrites the .asc files in this folder (hand edits made
# in LTspice are lost). The Sch class and the PINS table come from OPEN_WEIGHT.
#
# Values and references are those of the KiCad schematic (netlist of 2026-12-09).
import os

OUT = os.path.dirname(os.path.abspath(__file__))

PINS = {  # R0 pin coordinates
    "res": {"A": (16, 16), "B": (16, 96)},
    "cap": {"A": (16, 0), "B": (16, 64)},
    "ind": {"A": (16, 16), "B": (16, 96)},
    "voltage": {"+": (0, 16), "-": (0, 96)},
    "current": {"+": (0, 0), "-": (0, 80)},
    "bv": {"+": (0, 16), "-": (0, 96)},
    "bi": {"+": (0, 0), "-": (0, 80)},
    "LED": {"A": (16, 0), "K": (16, 64)},
    "TPS259521_behav": {"IN": (-96, -16), "EN": (-96, 48), "ILM": (96, 48), "OUT": (96, -16),
                        "GND": (0, 96)},
    "TPS7A90_behav": {"IN": (-112, -48), "EN": (-112, 16), "SS_CTRL": (-112, 80), "NR/SS": (-48, 112),
                      "FB": (112, 16), "PG": (112, 80), "OUT": (112, -48), "GND": (48, 112)},
}


def tf(rot, p):
    x, y = p
    return {"R0": (x, y), "R90": (-y, x), "R180": (-x, -y), "R270": (y, -x),
            "M0": (-x, y), "M180": (x, -y)}[rot]


WIN = {  # attribute windows for rotated two-pin parts (symbol frame)
    ("res", "R270"): ["WINDOW 0 32 56 VTop 2", "WINDOW 3 0 56 VBottom 2"],
    ("ind", "R270"): ["WINDOW 0 32 56 VTop 2", "WINDOW 3 4 56 VBottom 2"],
}


# LTspice reads the .asc in the Windows code page (1252): µ, ×, ², ° and · exist there,
# the characters below do not.
CP1252_FIX = {"\u2212": "-", "\u2248": "~", "\u03a9": "ohm", "\u03c4": "tau", "\u2074": "4",
              "\u207b": "-", "\u2192": "->", "\u2026": "..."}


class Sch:
    def __init__(self, w, h):
        self.head = ["Version 4", f"SHEET 1 {w} {h}"]
        self.w, self.f, self.s, self.t = [], [], [], []

    def part(self, sym, pin, at, name, value=None, rot="R0", spiceline=None, windows=None):
        """Place `sym` so that its pin `pin` lands on `at`; return all pin positions."""
        px, py = tf(rot, PINS[sym][pin])
        ox, oy = at[0] - px, at[1] - py
        s = [f"SYMBOL {sym} {ox} {oy} {rot}"]
        s += windows if windows is not None else WIN.get((sym, rot), [])
        s.append(f"SYMATTR InstName {name}")
        if value is not None:
            s.append(f"SYMATTR Value {value}")
        if spiceline:
            s.append(f"SYMATTR SpiceLine {spiceline}")
        self.s += s
        return {k: (ox + tf(rot, v)[0], oy + tf(rot, v)[1]) for k, v in PINS[sym].items()}

    def wire(self, *pts):
        for a, b in zip(pts[:-1], pts[1:]):
            self.w.append(f"WIRE {a[0]} {a[1]} {b[0]} {b[1]}")

    def bus(self, y, xs):
        """Horizontal rail split at every tap so each tap is a real junction."""
        xs = sorted(set(xs))
        for a, b in zip(xs[:-1], xs[1:]):
            self.wire((a, y), (b, y))

    def vbus(self, x, ys):
        ys = sorted(set(ys))
        for a, b in zip(ys[:-1], ys[1:]):
            self.wire((x, a), (x, b))

    def gnd(self, p, drop=0):
        if drop:
            self.wire(p, (p[0], p[1] + drop))
            p = (p[0], p[1] + drop)
        self.f.append(f"FLAG {p[0]} {p[1]} 0")

    def label(self, p, name):
        self.f.append(f"FLAG {p[0]} {p[1]} {name}")

    def text(self, x, y, txt, size=2, directive=False):
        self.t.append(f"TEXT {x} {y} Left {size} {'!' if directive else ';'}{txt.replace(chr(10), chr(92) + 'n')}")

    def save(self, fname):
        txt = "\n".join(self.head + self.w + self.f + self.s + self.t) + "\n"
        for a, b in CP1252_FIX.items():
            txt = txt.replace(a, b)
        with open(os.path.join(OUT, fname), "w", encoding="cp1252", newline="\n") as fh:
            fh.write(txt)


# LED models: not Wurth models, fitted on the forward voltages used in the
# design notes (page 6): 1.8 V (red) and 2.0 V (green, yellow) at 1 mA.
MODELS = (
    ".model LED_RED D(Is=9.4e-14 N=3 Rs=10 Cjo=20p type=LED)\n"
    ".model LED_GRN D(Is=7.1e-15 N=3 Rs=10 Cjo=20p type=LED)"
)
# FB1 BLM18AG601SN1D: not a Murata model. 600 ohm at 100 MHz (resistive), DCR
# 0.38 ohm max; the 1.5 uH low-frequency inductance is an estimate.
BEAD = "Rser=0.25 Rpar=600 Cpar=1.5p"
IC_WIN = ["WINDOW 0 0 -128 Center 2", "WINDOW 3 0 136 Center 1"]


def header(s, title, sub):
    s.text(0, -400, title, 3)
    s.text(0, -320, sub, 1)


# ------------------------------------------------------------------ blocks
def host(s, value, spiceline, cable=True, Y=0):
    """Host 3.3 V on J9 pin 1, ribbon cable, FB1, C24. Returns the +3V3_FB point."""
    v = s.part("voltage", "+", (0, Y), "V_HOST", value, spiceline=spiceline,
               windows=["WINDOW 0 -104 48 Left 2", "WINDOW 3 -256 112 Left 1", "WINDOW 123 -256 136 Left 1",
                        "WINDOW 39 -256 160 Left 1"])
    s.gnd(v["-"])
    s.text(-120, Y + 200, "Host: 3.3 V on J9 pin 1", 1)
    x = 0
    if cable:
        l = s.part("ind", "A", (64, Y), "L_CABLE", "100n", rot="R270", spiceline="Rser=50m")
        s.text(40, Y - 112, "10 cm ribbon\n(assumption)", 1)
        s.wire((0, Y), l["A"])
        x = l["B"][0]
    s.label((176, Y), "+3V3_J9")
    fb = s.part("ind", "A", (208, Y), "FB1", "{Lfb}", rot="R270", spiceline=BEAD)
    s.text(184, Y - 112, "BLM18AG601SN1D", 1)
    s.bus(Y, [x, 176, 208])
    c24 = s.part("cap", "A", (368, Y), "C24", "0.1u", spiceline="Rser=10m")
    s.gnd(c24["B"])
    s.label((320, Y), "+3V3_FB")
    s.bus(Y, [fb["B"][0], 320, 368])
    return (368, Y)


def efuse(s, at):
    """IC10 TPS259521, EN tied to IN, R47 on ILM. `at` = +3V3_FB point on the rail."""
    Y = at[1]
    ic = s.part("TPS259521_behav", "IN", (464, Y), "IC10", windows=IC_WIN)
    s.bus(Y, [at[0], 432, 464])
    s.wire(ic["EN"], (432, ic["EN"][1]), (432, Y))
    s.gnd(ic["GND"], 32)
    r47 = s.part("res", "A", (ic["ILM"][0] + 32, ic["ILM"][1]), "R47", "4.42k")
    s.wire(ic["ILM"], r47["A"])
    s.gnd(r47["B"])
    s.text(400, Y + 240, "EN = IN, dVdt and FLT open\nR47: limit 0.6 V / (276 µA/A × 4.42 kΩ) = 0.49 A", 1)
    return ic["OUT"]


def rail33(s, start, kc="1", loads=True):
    """+3.3V rail: C16, C13, C12, C20, IOVDD. Returns the rail x list end."""
    Y = start[1]
    xs = [start[0], 720]
    s.label((720, Y), "+3.3V")
    for x, n, val, sl in ((784, "C16", "{22u*kc}", "Rser=5m"), (864, "C13", "1u", "Rser=10m"),
                          (944, "C12", "0.1u", "Rser=20m"), (1024, "C20", "0.1u", "Rser=20m")):
        c = s.part("cap", "A", (x, Y), n, val.replace("kc", kc), spiceline=sl)
        s.gnd(c["B"])
        xs.append(x)
    if loads:
        i = s.part("bi", "+", (1104, Y), "I_IOVDD", "I=80u*limit(V(+3.3V)/3.3,0,1)",
                   windows=["WINDOW 0 24 8 Left 2", "WINDOW 3 24 104 Left 1"])
        s.gnd(i["-"])
        s.text(1072, Y + 112, "IC1 IOVDD", 1)
        xs.append(1104)
    s.bus(Y, xs)
    return max(xs)


def ldo(s, x_in, kc="1", Y=0):
    """IC6 TPS7A90 +3.3V -> +3.0VA with C18, R33, R34, C19, C17, C10, C11 and the AVDD load."""
    ic = s.part("TPS7A90_behav", "IN", (x_in, Y), "IC6", windows=IC_WIN)
    s.wire((x_in - 32, Y), (x_in, Y))
    s.wire(ic["EN"], (x_in - 32, ic["EN"][1]), (x_in - 32, Y))
    s.wire(ic["SS_CTRL"], (x_in - 32, ic["SS_CTRL"][1]))
    s.gnd((x_in - 32, ic["SS_CTRL"][1]))
    s.text(x_in - 32, Y + 272, "EN = IN\nSS_CTRL = GND", 1)
    c18 = s.part("cap", "A", (ic["NR/SS"][0], ic["NR/SS"][1] + 32), "C18", "10n")
    s.vbus(ic["NR/SS"][0], [ic["NR/SS"][1], ic["NR/SS"][1] + 16, c18["A"][1]])
    s.gnd(c18["B"])
    s.label((ic["NR/SS"][0], ic["NR/SS"][1] + 16), "NR_SS")
    s.gnd(ic["GND"], 32)
    xo = ic["OUT"][0]
    r33 = s.part("res", "A", (xo + 96, Y), "R33", "3.16k")
    r34 = s.part("res", "A", (xo + 96, Y + 128), "R34", "1.15k")
    s.vbus(xo + 96, [r33["B"][1], r33["B"][1] + 16, r34["A"][1]])
    s.gnd(r34["B"])
    fbn = (xo + 96, r33["B"][1] + 16)
    s.wire(ic["FB"], (xo + 48, ic["FB"][1]), (xo + 48, fbn[1]), fbn)
    c19 = s.part("cap", "A", (xo + 192, Y), "C19", "10n")
    s.wire(c19["B"], (xo + 192, fbn[1]), fbn)
    s.label((xo + 48, fbn[1]), "FB")
    s.label(ic["PG"], "PG_3V0A")
    xs = [xo, xo + 96, xo + 192, xo + 240]
    for dx, n, val, sl in ((288, "C17", "{22u*kc}", "Rser=5m"), (368, "C10", "0.1u", "Rser=20m"),
                           (448, "C11", "1u", "Rser=10m")):
        c = s.part("cap", "A", (xo + dx, Y), n, val.replace("kc", kc), spiceline=sl)
        s.gnd(c["B"])
        xs.append(xo + dx)
    s.label((xo + 240, Y), "+3.0VA")
    b = s.part("bi", "+", (xo + 544, Y), "I_AVDD", "I=675u*limit(V(+3.0VA)/2.7,0,1)",
               windows=["WINDOW 0 24 8 Left 2", "WINDOW 3 24 104 Left 1"])
    s.gnd(b["-"])
    s.text(xo + 512, Y + 160, "IC1 AVDD 675 µA max\n(VEXC off at power-up)", 1)
    xs.append(xo + 544)
    s.bus(Y, xs)
    s.text(xo + 16, Y + 304, "+3.0VA = 0.8 V × (1 + R33 / R34) = 2.998 V", 1)


def leds(s, Y):
    """D1 (+3.3V), D2 (PG via IC7A), D3 (~CS via IC7B), R30 and R35 pull-ups."""
    def led_branch(x, rname, dname, model, top_label=None, top=None):
        if top_label:
            s.label((x, Y), top_label)
        r = s.part("res", "A", (x, Y), rname, "1.5k")
        d = s.part("LED", "A", (x, Y + 128), dname, model)
        s.wire(r["B"], d["A"])
        return d["K"]

    k1 = led_branch(0, "R32", "D1", "LED_RED", "+3.3V")
    s.gnd(k1)
    s.text(-48, Y + 240, "D1 red: +3.3V present", 1)
    k2 = led_branch(256, "R36", "D2", "LED_GRN", "+3.3V")
    inv1 = s.part("bv", "+", (256, Y + 240), "IC7A", "V=if(V(PG_3V0A)>0.5*V(+3.3V),0,V(+3.3V))",
                  windows=["WINDOW 0 24 16 Left 2", "WINDOW 3 24 112 Left 1"])
    s.wire(k2, (256, Y + 240))
    s.gnd(inv1["-"])
    s.text(208, Y + 400, "IC7A SN74LVC2G04 (ideal inverter)\nPG high -> 1Y low -> D2 green on", 1)
    s.label((560, Y), "+3.3V")
    r35 = s.part("res", "A", (560, Y), "R35", "100k")
    s.label(r35["B"], "PG_3V0A")
    # IC7B on ~CS: host pin open at power-up, held high by R30
    s.label((800, Y), "+3.3V")
    r30 = s.part("res", "A", (800, Y), "R30", "100k")
    s.label(r30["B"], "ADC_CSn")
    inv2 = s.part("bv", "+", (1040, Y), "IC7B", "V=if(V(ADC_CSn)>0.5*V(+3.3V),0,V(+3.3V))",
                  windows=["WINDOW 0 24 16 Left 2", "WINDOW 3 24 112 Left 1"])
    s.gnd(inv2["-"])
    r37 = s.part("res", "A", (1168, Y), "R37", "1.5k")
    s.wire(inv2["+"], r37["A"])
    d3 = s.part("LED", "A", (1168, Y + 128), "D3", "LED_GRN")
    s.wire(r37["B"], d3["A"])
    s.gnd(d3["K"])
    s.text(752, Y + 240, "~CS: host pin floating at power-up,\nheld high by R30 -> D3 yellow off", 1)


# ------------------------------------------------------------------ 01
def sim01():
    s = Sch(3200, 1700)
    header(s, "OPEN_TEMP - 01 - Power chain start-up: host 3.3 V -> FB1 -> IC10 -> +3.3V -> IC6 -> +3.0VA",
           "Schematic pages 6 and 7. Checks the figures of the Power - Sequencing sheet: +3.3V at 0.35 ms, 0.38 A inrush (0.49 A limit), "
           "PG at 1.53 ms, +3.0VA at 1.65 ms.\nkc = 1: nominal capacitors; kc = 0.45: C16, C17 (22 µF 0603 X5R 6.3 V) after DC-bias loss (about -55 % at 3 V, assumption).")
    p = host(s, "PWL(0 0 100u 3.3)", "Rser=20m", cable=True)
    out = efuse(s, p)
    xend = rail33(s, out, kc="kc")
    s.bus(0, [xend, 1280])
    ldo(s, 1312, kc="kc")
    leds(s, 720)
    s.text(0, 1280, ".tran 0 12m 0 2u\n.step param kc list 0.45 1\n.param Lfb=1.5u\n"
                    ".options plotwinsize=0 numdgt=15", 2, True)
    s.text(0, 1440, ".save V(+3V3_J9) V(+3V3_FB) V(+3.3V) V(+3.0VA) V(PG_3V0A) V(NR_SS) I(FB1) I(D1) I(D2) I(D3)", 2, True)
    s.text(1200, 1280, ".meas tran T33_10 WHEN V(+3.3V)=0.33 RISE=1\n.meas tran T33_99 WHEN V(+3.3V)=3.267 RISE=1\n"
                       ".meas tran I_inrush MAX I(FB1) FROM 0 TO 2m\n.meas tran T_PG WHEN V(PG_3V0A)=1.65 RISE=1\n"
                       ".meas tran T30_29 WHEN V(+3.0VA)=2.9 RISE=1\n.meas tran T30_97 WHEN V(+3.0VA)=2.908 RISE=1\n"
                       ".meas tran T30_99 WHEN V(+3.0VA)=2.968 RISE=1\n.meas tran T30_999 WHEN V(+3.0VA)=2.995 RISE=1\n"
                       ".meas tran V30_10m FIND V(+3.0VA) AT 10m\n.meas tran V33_10m FIND V(+3.3V) AT 10m\n"
                       ".meas tran I_D2 FIND I(D2) AT 10m", 2, True)
    s.text(2400, 1280, MODELS, 2, True)
    s.save("01_Power_Chain_Startup.asc")


# ------------------------------------------------------------------ 02
def sim02():
    s = Sch(3200, 1700)
    header(s, "OPEN_TEMP - 02 - Host at 5 V by mistake: IC10 (TPS259521) clamps +3.3V",
           "Hot plug (1 µs edge) of a 3.3 V, 3.47 V (3.3 V + 5 %), 5 V and 5.5 V host. Checks: +3.3V held at 3.6 V (3.4 ... 3.8 V), below the 3.96 V\n"
           "absolute maximum of IOVDD (IC1), +3.0VA unchanged, IC10 dissipation (14 mW at 5 V and 9.9 mA), and the +3V3_FB overshoot from the ribbon and FB1.")
    p = host(s, "PWL(0 0 1u {Vh})", "Rser=20m", cable=True)
    out = efuse(s, p)
    xend = rail33(s, out)
    s.bus(0, [xend, 1280])
    ldo(s, 1312)
    leds(s, 720)
    s.text(0, 1280, ".tran 0 3m 0 0.5u\n.step param Vh list 3.3 3.47 5 5.5\n.param Lfb=1.5u\n"
                    ".options plotwinsize=0 numdgt=15", 2, True)
    s.text(0, 1440, ".save V(+3V3_J9) V(+3V3_FB) V(+3.3V) V(+3.0VA) V(PG_3V0A) I(FB1)", 2, True)
    s.text(1200, 1280, ".meas tran VFB_max MAX V(+3V3_FB)\n.meas tran V33_max MAX V(+3.3V)\n"
                       ".meas tran V33_end AVG V(+3.3V) FROM 2.5m TO 3m\n.meas tran V30_end AVG V(+3.0VA) FROM 2.5m TO 3m\n"
                       ".meas tran I_end AVG I(FB1) FROM 2.5m TO 3m\n"
                       ".meas tran P_IC10 AVG (V(+3V3_FB)-V(+3.3V))*I(FB1) FROM 2.5m TO 3m", 2, True)
    s.text(2400, 1280, MODELS, 2, True)
    s.save("02_Host_5V_Clamp.asc")


# ------------------------------------------------------------------ 03
def sim03():
    s = Sch(2000, 1100)
    header(s, "OPEN_TEMP - 03 - Host noise to +3.3V: FB1 + C24 / C16, C13, C12, C20 filter",
           "AC source on the host 3.3 V. The low-frequency inductance of FB1 is not published by Murata: stepped from 0.5 to 3 µH.\n"
           "IC6 and the LEDs are replaced by their current (9.9 mA in total, page 6). The IC6 rejection to +3.0VA comes from the TI datasheet (Fig. 5-6), not from a model.")
    p = host(s, "3.3", "Rser=20m", cable=True)
    s.s[s.s.index("SYMATTR Value 3.3")] = "SYMATTR Value 3.3 AC 1"
    out = efuse(s, p)
    xend = rail33(s, out, loads=False)
    i = s.part("bi", "+", (1104, 0), "I_LOAD", "I=9.9m*limit(V(+3.3V)/3.3,0,1)",
               windows=["WINDOW 0 24 8 Left 2", "WINDOW 3 24 104 Left 1"])
    s.gnd(i["-"])
    s.text(1072, 112, "IC6 + IC1 IOVDD\n+ LEDs", 1)
    s.bus(0, [xend, 1104])
    s.text(0, 560, ".ac dec 100 10 10Meg\n.step param Lfb list 0.5u 1.5u 3u", 2, True)
    s.text(0, 680, ".save V(+3V3_J9) V(+3V3_FB) V(+3.3V)", 2, True)
    s.text(800, 560, ".meas ac G33_max MAX mag(V(+3.3V))\n.meas ac f_peak WHEN mag(V(+3.3V))=G33_max\n"
                     ".meas ac G33_100k FIND mag(V(+3.3V)) AT 100k\n.meas ac G33_1M FIND mag(V(+3.3V)) AT 1Meg", 2, True)
    s.save("03_Host_Noise_Filter.asc")


# ------------------------------------------------------------------ analog front end
def analog(s, rntc, tol=False, vexc="2.5", cable=False, Y=0):
    """REFOUT (VEXC) with C9, NTC channel 1, CAL and CAL_HOT channels, REFIN1 filter, other channels lumped."""
    def R(nom, t):
        return f"{{mc({nom},{t})}}" if tol else nom

    v = s.part("voltage", "+", (0, Y), "V_REFOUT", vexc, spiceline="Rser=0.1",
               windows=["WINDOW 0 -128 48 Left 2", "WINDOW 3 -256 112 Left 1", "WINDOW 123 -256 136 Left 1",
                        "WINDOW 39 -256 160 Left 1"])
    s.gnd(v["-"])
    s.text(-224, Y + 192, "IC1 REFOUT (internal\n2.5 V reference, ideal)", 1)
    c9 = s.part("cap", "A", (96, Y), "C9", "100n", spiceline="Rser=10m")
    s.gnd(c9["B"])
    s.label((48, Y), "VEXC")
    xs = [0, 48, 96]

    def channel(x, top, mid, bot, rf, cf, tap, ain, iname, src=None):
        r1 = s.part("res", "A", (x, Y), top[0], top[1])
        r2 = s.part("res", "A", (x, Y + 128), mid[0], mid[1])
        s.vbus(x, [r1["B"][1], Y + 112, r2["A"][1]])
        if top[2]:
            s.label((x, Y + 112), top[2])
        yb = r2["B"][1]
        if src:
            vs = s.part("voltage", "+", (x, yb + 16), src, "0 AC {aCAB}",
                        windows=["WINDOW 0 -112 40 Left 2", "WINDOW 3 -112 72 Left 1"])
            s.wire(r2["B"], (x, yb + 16))
            yb = vs["-"][1]
        ytap = yb + 32
        s.vbus(x, [yb, ytap])
        r3 = s.part("res", "A", (x, ytap + 32), bot[0], bot[1])
        s.vbus(x, [ytap, ytap + 32])
        s.gnd(r3["B"])
        s.label((x, ytap), tap)
        rf_ = s.part("res", "A", (x + 64, ytap), rf[0], rf[1], rot="R270")
        s.wire((x, ytap), rf_["A"])
        c = s.part("cap", "A", (x + 208, ytap), cf, "33n", spiceline="Rser=10m")
        s.gnd(c["B"])
        i = s.part("current", "+", (x + 304, ytap), iname, "3.3n")
        s.gnd(i["-"])
        s.bus(ytap, [rf_["B"][0], x + 208, x + 256, x + 304])
        s.label((x + 256, ytap), ain)
        xs.append(x)

    channel(240, ("R1", R("1k", "tR"), "NTC1_H"), ("RNTC1", rntc, None), ("R9", R("10k", "tR")),
            ("RN1", "1k"), "C1", "NTC1_L", "ADC_NTC1", "I_AIN0", src="V_CABLE" if cable else None)
    s.text(176, Y + 440 + (96 if cable else 0), "Channel 1: NTC probe (RNTC1) between J1.1 and J1.2\nRN1 = Rf, C1 = Cf, I_AIN0 = buffered input current", 1)
    channel(720, ("R38", R("1k", "tR"), None), ("R39", R("10k", "tR"), None), ("R40", R("10k", "tR")),
            ("R41", "1k"), "C21", "CAL_TAP", "ADC_CAL", "I_AIN9")
    s.text(656, Y + 440, "25 °C check (AIN9)", 1)
    channel(1200, ("R43", R("1k", "tR"), None), ("R44", R("200", "tR44"), None), ("R45", R("10k", "tR")),
            ("R46", "1k"), "C23", "CAL_HOT_TAP", "ADC_CAL_HOT", "I_AIN10")
    s.text(1136, Y + 440, "150 °C check (AIN10)", 1)
    # REFIN1(+) filter
    r42 = s.part("res", "A", (1680, Y), "R42", "1k")
    c22 = s.part("cap", "A", (1680, Y + 160), "C22", "33n", spiceline="Rser=10m")
    s.vbus(1680, [r42["B"][1], Y + 128, c22["A"][1]])
    s.gnd(c22["B"])
    s.label((1680, Y + 128), "REFIN1P")
    s.text(1616, Y + 296, "IC1 REFIN1(+)\n(REFIN1(-) = AIN8 = GND)", 1)
    xs.append(1680)
    # the other seven channels, lumped at 25 C
    rl = s.part("res", "A", (1840, Y), "R_VOIES", "3k")
    s.gnd(rl["B"])
    s.text(1808, Y + 160, "channels 2 ... 8 at 25 °C\n7 × 21 kΩ = 3 kΩ", 1)
    xs.append(1840)
    s.bus(Y, xs)


# ------------------------------------------------------------------ 04
def sim04():
    s = Sch(2600, 1300)
    header(s, "OPEN_TEMP - 04 - Input filters (AC): Rf 1 kΩ + Cf 33 nF on the TAPs, R42 1 kΩ + C22 33 nF on REFIN1(+)",
           "src = 1: noise picked up by the probe cable (V_CABLE). Checks the 458 Hz (-30 °C) to 2.35 kHz (150 °C) cut-off and -28 dB at 20 kHz.\n"
           "src = 0: disturbance on VEXC. The measurement is ratiometric: the relative code error is H_TAP - H_REFIN (the two filters differ).")
    analog(s, "{Rntc}", vexc="2.5 AC {aEXC}", cable=True)
    s.text(0, 800, ".ac dec 100 1 1Meg\n.step param src list 0 1\n.step param Rntc list 192 10k 206k\n"
                   ".param aEXC={1-src} aCAB={src}", 2, True)
    s.text(0, 1000, ".save V(VEXC) V(NTC1_L) V(ADC_NTC1) V(REFIN1P) V(CAL_TAP) V(ADC_CAL)", 2, True)
    s.text(900, 800, "; RNTC1: 206 kΩ (-30 °C), 10 kΩ (25 °C), 192 Ω (150 °C)\n; TDK B57861S probe, B25/100 = 3988 K", 1)
    s.save("04_Input_Filters_AC.asc")


# ------------------------------------------------------------------ 05
def sim05():
    s = Sch(2600, 1300)
    header(s, "OPEN_TEMP - 05 - Settling after REF_EN = 1: VEXC goes from 0 to 2.5 V, how long before the first conversion?",
           "The Power - Sequencing sheet waits 10 ms (5 tau = 1.7 ms at -30 °C). A 24-bit reading needs the V(AIN) / V(REFIN) ratio\n"
           "within 1 LSB (2^-24 = 0.06 ppm), that is ln(2^24) = 16.6 tau. REFOUT rising in 50 µs is an assumption (not in the datasheet).")
    analog(s, "{Rntc}", vexc="PWL(0 0 50u 2.5)")
    s.text(0, 800, ".tran 0 12m 0 2u\n.step param Rntc list 192 10k 206k\n"
                   ".options plotwinsize=0 numdgt=15 reltol=1e-7 abstol=1e-15 vntol=1e-12", 2, True)
    s.text(0, 1000, ".save V(VEXC) V(ADC_NTC1) V(REFIN1P) V(ADC_CAL) V(ADC_CAL_HOT)", 2, True)
    s.save("05_VEXC_Settling.asc")


# ------------------------------------------------------------------ 06
def sim06():
    s = Sch(2600, 1300)
    header(s, "OPEN_TEMP - 06 - Ratiometric accuracy: resistor tolerances (Monte Carlo) and independence from VEXC",
           "Code = 2^24 × V(AIN) / V(REFIN1(+)). R1, R9, R38 ... R40, R43, R45 at 0.05 %, R44 at 0.1 % (uniform draw). VEXC swept from 2.4 to 2.6 V:\n"
           "the code must not move. Checks the control codes 7 989 150 (AIN9) and 14 979 657 (AIN10) and the error in °C of the NTC channel.")
    analog(s, "{10k*exp(3988*(1/(T+273.15)-1/298.15))}", tol=True, vexc="2.5")
    s.text(0, 800, ".dc V_REFOUT 2.4 2.6 0.1\n.step param run 1 300 1\n.step param T list -30 25 150\n"
                   ".param tR=0.0005 tR44=0.001\n.options numdgt=15", 2, True)
    s.text(0, 1000, ".save V(ADC_NTC1) V(REFIN1P) V(ADC_CAL) V(ADC_CAL_HOT)", 2, True)
    s.text(900, 800, "; RNTC1 = 10 kΩ × exp(3988 K × (1/T - 1/298.15 K)): beta model of the probe (exact, not drawn)", 1)
    s.save("06_Ratiometric_Tolerances.asc")


if __name__ == "__main__":
    for f in (sim01, sim02, sim03, sim04, sim05, sim06):
        f()
    print("written:", sorted(x for x in os.listdir(OUT) if x.endswith(".asc")))
