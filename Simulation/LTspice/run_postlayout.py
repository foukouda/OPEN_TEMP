"""Run the post-layout decks 07-09, plot them and write results_postlayout.md.

Usage (from this folder, after ../PCB/dump_pcb.py, ../PCB/parasitics.py and postlayout.py):
    python run_postlayout.py               # run LTspice in batch on 07, 08, 09, then plot
    python run_postlayout.py --only 08     # only this deck
    python run_postlayout.py --no-run      # only re-read existing .log / .raw files

Expected run time (estimate, not measured yet): 07 about 1 min, 08 a few seconds, 09 a few minutes.
Figures go to ../../Images/Simulation/ (names 07_..., 08_..., 09_...), values to results_postlayout.md.
"""
import argparse
import os
import re
import subprocess

import numpy as np
import matplotlib.pyplot as plt

from ltraw import read_raw
from run_simulations import C1, C2, C3, C4, HERE, INK2, LTSPICE, hz, meas, save, steps, t_of_r

DECKS = {"07": "07_PostLayout_PDN", "08": "08_PostLayout_Ratio", "09": "09_PostLayout_Crosstalk"}
LSB = 2.0 ** 24
RS, RREF, VEXC = 1e3, 10e3, 2.5
T_CONV = 80.2e-3          # s, sinc4 settling per channel (Power - Sequencing sheet)
WINDOW = 41e-6            # s, integration window of deck 09 (19 us ... 60 us)


def run(name):
    print(f"  LTspice: {name}.cir", flush=True)
    subprocess.run([LTSPICE, "-b", os.path.join(HERE, name + ".cir")], check=True, cwd=HERE)


def step_params(name):
    """Parameters of each step, in run order, from the '.step' lines of the log."""
    out = []
    with open(os.path.join(HERE, name + ".log"), encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith(".step"):
                out.append({k.lower(): float(v) for k, v in re.findall(r"(\w+)=([-+\d.eE]+)", line)})
    return out or [{}]


def sens_degc(T):
    """Tap sensitivity dV/dT (V/K) of an NTC channel at T."""
    R = 10e3 * np.exp(3988 * (1 / (T + 273.15) - 1 / 298.15))
    dR = -3988 / (T + 273.15) ** 2 * R
    return -VEXC * RREF * dR / (RS + R + RREF) ** 2


def t_of_code(code):
    return t_of_r(RREF * LSB / code - RS - RREF)


# ------------------------------------------------------------------ 07
def do07(res):
    name = DECKS["07"]
    st = step_params(name)
    raw = read_raw(os.path.join(HERE, name + ".raw"))
    f = raw["frequency"]
    seg = steps(f)
    pins = [("AVDD", "ic1_26", "ic1_23"), ("IOVDD", "ic1_2", "ic1_3"), ("REFOUT", "ic1_22", "ic1_23"),
            ("REGCAPA", "ic1_24", "ic1_23")]
    fig, axs = plt.subplots(2, 2, figsize=(11, 7), sharex=True)
    for (a, b), p in zip(seg, st):
        sel, kcu = int(p.get("sel", 1)), int(p.get("kcu", 0))
        pin, na, nb = pins[sel - 1]
        z = np.abs(raw[f"v({na})"][a:b] - raw[f"v({nb})"][a:b])
        ax = axs.flat[sel - 1]
        ax.loglog(f[a:b], z, color=C1 if kcu else C2, label="routed board" if kcu else "schematic")
        ax.set_title(f"IC1 {pin}")
    for ax in axs.flat:
        ax.set_ylabel("|Z| (ohm)")
        ax.xaxis.set_major_formatter(hz)
        ax.legend()
    fig.suptitle("07 - Impedance seen by IC1: schematic vs routed board")
    save(fig, "07_PostLayout_PDN.png")
    m = meas(name)
    tab = {}
    for i, p in enumerate(st):
        sel, kcu = int(p.get("sel", 1)), int(p.get("kcu", 0))
        pin = pins[sel - 1][0]
        for tag in ("100k", "1m", "10m", "100m"):
            key = f"z_{pin.lower()}_{tag}"
            if key in m:
                # meas() returns dB for AC measures: back to ohm
                tab[(pin, tag, kcu)] = 10 ** (m[key][i] / 20)
    res["07"] = tab


# ------------------------------------------------------------------ 08
def do08(res):
    name = DECKS["08"]
    st = step_params(name)
    m = meas(name)
    chans = [f"ntc{k}" for k in range(1, 9)] + ["cal", "calhot"]
    rows = {}
    for i, p in enumerate(st):
        key = (p.get("t"), p.get("cs"))
        rows.setdefault(key, {})[int(p.get("kcu", 0))] = {c: m[f"code_{c}"][i] for c in chans} | \
            {k: m[k][i] for k in ("vref", "v_refout_to_refin", "v_ainm_to_refm", "v_avss_to_refm", "i_vexc",
                                  "v_avdd", "v_iovdd", "i_host")}
    out = {}
    for (T, cs), d in sorted(rows.items()):
        if 0 not in d or 1 not in d:
            continue
        o = {}
        for c in chans:
            c0, c1 = d[0][c], d[1][c]
            o[c] = {"lsb": c1 - c0, "ppm": (c1 / c0 - 1) * 1e6}
            if c.startswith("ntc"):
                o[c]["mdegc"] = (t_of_code(c1) - t_of_code(c0)) * 1e3
        o["dc"] = {k: (d[0][k], d[1][k]) for k in ("vref", "v_refout_to_refin", "v_ainm_to_refm", "v_avss_to_refm",
                                                   "i_vexc", "v_avdd", "v_iovdd", "i_host")}
        out[(T, cs)] = o
    res["08"] = out
    fig, ax = plt.subplots(figsize=(10, 4.5))
    w = 0.25
    for j, (T, col) in enumerate(((-30, C1), (25, C2), (150, C3))):
        o = out.get((T, 0.0))
        if not o:
            continue
        y = [o[f"ntc{k}"]["mdegc"] for k in range(1, 9)]
        ax.bar(np.arange(8) + (j - 1) * w, y, w, color=col, label=f"{T} °C")
    ax.set_xticks(range(8), [f"NTC{k}" for k in range(1, 9)])
    ax.set_ylabel("error from the copper (m°C)")
    ax.axhline(0, color=INK2, lw=0.8)
    ax.legend()
    ax.set_title("08 - Measurement error added by the routed copper (~CS low, D3 on)")
    save(fig, "08_PostLayout_Ratio.png")


# ------------------------------------------------------------------ 09
def do09(res):
    name = DECKS["09"]
    st = step_params(name)
    m = meas(name)
    vict = [f"ntc{k}" for k in range(1, 9)] + ["cal", "calhot", "vref"]
    runs = {}
    for i, p in enumerate(st):
        runs[(int(p.get("kc", 0)), int(p.get("clko", 0)))] = {
            v: {"base": m[f"base_{v}"][i], "hi": m[f"hi_{v}"][i], "lo": m[f"lo_{v}"][i], "area": m[f"area_{v}"][i]}
            for v in vict}
    out = {}
    for clko in (0, 1):
        if (0, clko) not in runs or (1, clko) not in runs:
            continue
        o = {}
        for v in vict:
            r0, r1 = runs[(0, clko)][v], runs[(1, clko)][v]
            pk = max(abs(r1["hi"] - r1["base"]), abs(r1["lo"] - r1["base"]))
            pk0 = max(abs(r0["hi"] - r0["base"]), abs(r0["lo"] - r0["base"]))
            area = (r1["area"] - r1["base"] * WINDOW) - (r0["area"] - r0["base"] * WINDOW)
            eq = area / T_CONV
            o[v] = {"peak_uV": pk * 1e6, "peak_no_coupling_uV": pk0 * 1e6, "area_Vs": area,
                    "eq_uV": eq * 1e6, "eq_lsb": eq / (VEXC / LSB), "eq_mdegc": eq / sens_degc(25) * 1e3}
        out[clko] = o
    res["09"] = out
    raw = read_raw(os.path.join(HERE, name + ".raw"))
    t = raw["time"]
    seg = steps(t)
    fig, ax = plt.subplots(figsize=(10, 4.5))
    for (a, b), p in zip(seg, st):
        kc, clko = int(p.get("kc", 0)), int(p.get("clko", 0))
        if clko:
            continue
        d = raw["v(ic1_4)"][a:b] - raw["v(ic1_14)"][a:b]
        i19 = np.searchsorted(t[a:b], 19e-6)
        ax.plot(t[a:b] * 1e6, (d - d[i19]) * 1e6, color=C1 if kc else C2,
                label="with extracted coupling" if kc else "no coupling")
    ax.set_xlabel("time (µs)")
    ax.set_ylabel("V(AIN0) - V(AIN8) change (µV)")
    ax.set_title("09 - SPI read (20 ... 27 µs) seen at the AIN0 pin")
    ax.legend()
    save(fig, "09_PostLayout_Crosstalk.png")


# ------------------------------------------------------------------ results
def write(res):
    L = ["# OPEN_TEMP - post-layout LTspice results", "",
         "Generated by `run_postlayout.py` from the decks written by `postlayout.py` (routed board, copper from",
         "`../PCB/parasitics.py`). Schematic = ideal copper (kcu = 0), routed board = extracted copper (kcu = 1).", ""]
    if "08" in res:
        L += ["## 08 Ratiometric accuracy with the routed copper", "",
              "Error added by the copper, all probes at the same temperature, ~CS low (D3 on).", "",
              "| Channel | −30 °C | 25 °C | 150 °C |", "|---|---|---|---|"]
        o = res["08"]
        for k in range(1, 9):
            cells = []
            for T in (-30, 25, 150):
                x = o.get((T, 0.0), {}).get(f"ntc{k}")
                cells.append(f"{x['lsb']:+.1f} LSB, {x['mdegc']:+.2f} m°C" if x else "—")
            L.append(f"| NTC{k} | " + " | ".join(cells) + " |")
        for c, lab in (("cal", "AIN9 (25 °C check)"), ("calhot", "AIN10 (150 °C check)")):
            x = o.get((25, 0.0), {}).get(c)
            if x:
                L.append(f"| {lab} | | {x['lsb']:+.1f} LSB ({x['ppm']:+.2f} ppm) | |")
        d = o.get((25, 0.0), {}).get("dc")
        if d:
            L += ["", "| DC point at 25 °C, ~CS low | Schematic | Routed board |", "|---|---|---|"]
            for k, lab, sc, u in (("vref", "V(REFIN1+) − V(REFIN1−)", 1, "V"),
                                  ("v_refout_to_refin", "REFOUT pin − REFIN1(+) pin", 1e6, "µV"),
                                  ("v_ainm_to_refm", "AIN8 pin − REFIN1(−) pin", 1e6, "µV"),
                                  ("v_avss_to_refm", "AVSS (die) − REFIN1(−) pin", 1e6, "µV"),
                                  ("i_vexc", "REFOUT current", 1e3, "mA"),
                                  ("v_avdd", "AVDD at the pin", 1, "V"),
                                  ("v_iovdd", "IOVDD at the pin", 1, "V"),
                                  ("i_host", "Current from the host", 1e3, "mA")):
                L.append(f"| {lab} | {d[k][0] * sc:.6g} {u} | {d[k][1] * sc:.6g} {u} |")
        L.append("")
    if "07" in res:
        L += ["## 07 Impedance seen by IC1", "", "| Pin | f | Schematic | Routed board |", "|---|---|---|---|"]
        for pin in ("AVDD", "IOVDD", "REFOUT", "REGCAPA"):
            for tag, f in (("100k", "100 kHz"), ("1m", "1 MHz"), ("10m", "10 MHz"), ("100m", "100 MHz")):
                a, b = res["07"].get((pin, tag, 0)), res["07"].get((pin, tag, 1))
                if a is not None and b is not None:
                    L.append(f"| {pin} | {f} | {a * 1e3:.1f} mΩ | {b * 1e3:.1f} mΩ |")
        L.append("")
    if "09" in res:
        L += ["## 09 Crosstalk of one SPI read", "",
              f"Equivalent DC error = coupled area / {T_CONV * 1e3:.1f} ms (one read per conversion), "
              "sensitivity at 25 °C.", "",
              "| Victim | CLK out | Peak (µV) | Peak without coupling (µV) | Equivalent error |", "|---|---|---|---|---|"]
        for clko, o in sorted(res["09"].items()):
            for v, x in o.items():
                L.append(f"| {v.upper()} | {'on' if clko else 'off'} | {x['peak_uV']:.2f} | {x['peak_no_coupling_uV']:.2f} | "
                         f"{x['eq_lsb']:+.3f} LSB, {x['eq_mdegc']:+.4f} m°C |")
        L.append("")
    with open(os.path.join(HERE, "results_postlayout.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))
    print("  results_postlayout.md written")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--no-run", action="store_true")
    args = ap.parse_args()
    todo = [k for k in DECKS if args.only is None or k in args.only]
    if not args.no_run:
        for k in todo:
            run(DECKS[k])
    res = {}
    for k, fn in (("07", do07), ("08", do08), ("09", do09)):
        if k in todo and os.path.exists(os.path.join(HERE, DECKS[k] + ".log")):
            try:
                fn(res)
            except Exception as e:          # one deck failing must not hide the others
                print(f"  {DECKS[k]}: could not read the results ({e})")
    write(res)
