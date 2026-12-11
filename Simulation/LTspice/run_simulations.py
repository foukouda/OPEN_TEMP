"""Run the OPEN_TEMP LTspice simulations and plot the results.

Usage (from this folder):
    python generate_asc.py                 # (re)write the .asc schematics
    python run_simulations.py              # run LTspice in batch mode, then plot
    python run_simulations.py --only 01 04 # run only these simulations, then plot
    python run_simulations.py --no-run     # only re-plot existing .raw files

All six runs take about 15 s and write about 5 MB of .raw files.
Figures are written to ../../Images/Simulation/ (referenced by the README),
the measured values to results.md.
"""
import argparse
import os
import re
import subprocess

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib.ticker import EngFormatter  # noqa: E402

from ltraw import read_raw  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
FIG_DIR = os.path.normpath(os.path.join(HERE, "..", "..", "Images", "Simulation"))
SIMS = ["01_Power_Chain_Startup", "02_Host_5V_Clamp", "03_Host_Noise_Filter",
        "04_Input_Filters_AC", "05_VEXC_Settling", "06_Ratiometric_Tolerances"]
LTSPICE = os.path.expandvars(r"%LOCALAPPDATA%\Programs\ADI\LTspice\LTspice.exe")

# reference palette (light), fixed categorical order (same as OPEN_WEIGHT)
C1, C2, C3, C4 = "#2a78d6", "#eb6834", "#1baf7a", "#eda100"
SURFACE, INK, INK2, GRID = "#fcfcfb", "#0b0b0b", "#52514e", "#e4e3df"

plt.rcParams.update({
    "figure.facecolor": SURFACE, "axes.facecolor": SURFACE, "savefig.facecolor": SURFACE,
    "axes.edgecolor": INK2, "axes.labelcolor": INK, "xtick.color": INK2, "ytick.color": INK2,
    "text.color": INK, "axes.grid": True, "grid.color": GRID, "grid.linewidth": 0.8,
    "axes.spines.top": False, "axes.spines.right": False, "lines.linewidth": 2,
    "font.size": 10, "axes.titlesize": 11, "axes.titleweight": "bold", "legend.frameon": False,
})

LSB = 2.0 ** -24
B, R25, T25 = 3988.0, 10e3, 298.15          # TDK B57861S, beta model
RS, RREF = 1e3, 10e3                        # nominal Rs (R1) and Rref (R9) used by the firmware


def run(name):
    print(f"  LTspice: {name}.asc", flush=True)
    subprocess.run([LTSPICE, "-b", os.path.join(HERE, name + ".asc")], check=True, cwd=HERE)


def meas(name):
    """Stepped .meas results: {measure: [value per step]} (AC values in dB)."""
    out, cur = {}, None
    with open(os.path.join(HERE, name + ".log"), encoding="utf-8", errors="replace") as f:
        for line in f:
            m = re.match(r"^Measurement: (\w+)", line)
            if m:
                cur = out.setdefault(m.group(1).lower(), [])
                continue
            m = re.match(r"^\s+(\d+)\t(\S+)", line)
            if cur is not None and m:
                v = m.group(2)
                db = re.match(r"\(([-\d.eE+]+)dB", v)
                cur.append(float(db.group(1)) if db else (np.nan if v == "failed" else float(v)))
            elif line.strip() == "":
                cur = None
    return out


def steps(x):
    """Split a stepped sweep where the abscissa goes back."""
    idx = list(np.where(np.diff(x) < 0)[0] + 1)
    return list(zip([0] + idx, idx + [len(x)]))


def save(fig, fname):
    os.makedirs(FIG_DIR, exist_ok=True)
    fig.savefig(os.path.join(FIG_DIR, fname), dpi=130, bbox_inches="tight")
    plt.close(fig)
    print(f"  figure: Images/Simulation/{fname}")


def t_of_r(r):
    return 1.0 / (1.0 / T25 + np.log(r / R25) / B) - 273.15


def r_of_t(t):
    return R25 * np.exp(B * (1.0 / (t + 273.15) - 1.0 / T25))


ms = EngFormatter(unit="s")
hz = EngFormatter(unit="Hz")
res = {}


# ------------------------------------------------------------------ 01
def plot01():
    name = SIMS[0]
    d, m = read_raw(os.path.join(HERE, name + ".raw")), meas(name)
    t = d["time"]
    seg = steps(t)
    a, b = seg[1]          # kc = 1 (nominal capacitors); seg[0] is kc = 0.45
    tt = t[a:b] * 1e3
    fig, ax = plt.subplots(2, 2, figsize=(12, 7.5))
    x = ax[0, 0]
    x.plot(tt, d["v(+3v3_fb)"][a:b], color=INK2, lw=1, label="+3V3_FB (IC10 input)")
    x.plot(tt, d["v(+3.3v)"][a:b], color=C1, label="+3.3V")
    x.plot(tt, d["v(+3.0va)"][a:b], color=C3, label="+3.0VA")
    x.plot(tt, d["v(pg_3v0a)"][a:b], color=C4, lw=1.5, ls="--", label="PG_3V0A")
    for key, txt, col in (("t33_99", "+3.3V 99 %", C1), ("t_pg", "PG", C4), ("t30_97", "+3.0VA 97 %", C3)):
        v = m[key][1] * 1e3
        x.axvline(v, color=col, lw=0.8, ls=":")
        x.annotate(f"{txt}\n{v:.2f} ms", (v, 0.35 if key != "t_pg" else 1.0), xytext=(4, 0),
                   textcoords="offset points", fontsize=8, color=col)
    x.set(xlim=(0, 3), ylim=(-0.1, 3.8), xlabel="time from host power-on (ms)", ylabel="V",
          title="Rails and power-good (nominal capacitors)")
    x.legend(loc="center right", fontsize=8)
    x = ax[0, 1]
    for (a2, b2), col, lab in ((seg[1], C1, "C16, C17 nominal (22 µF)"), (seg[0], C2, "C16, C17 at 45 % (DC-bias loss)")):
        x.plot(t[a2:b2] * 1e3, d["i(fb1)"][a2:b2], color=col, lw=1.5, label=lab)
    x.axhline(0.49, color=INK, lw=1, ls="--")
    x.axhline(0.46, color=INK2, lw=1, ls=":")
    x.text(0.155, 0.495, "IC10 limit: 0.49 A typ.", fontsize=8)
    x.text(0.155, 0.425, "0.46 A min.", fontsize=8, color=INK2)
    x.set(xlim=(0.15, 0.55), ylim=(-0.02, 0.56), xlabel="ms", ylabel="A", title="Inrush current drawn from the host (FB1)")
    x.legend(loc="center right", fontsize=8)
    x = ax[1, 0]
    x.plot(tt, d["v(+3.0va)"][a:b], color=C3, label="+3.0VA")
    x.axhline(2.998, color=INK2, lw=0.8, ls=":")
    x.axhline(2.9, color=C2, lw=1, ls="--")
    x.text(0.2, 2.902, "IC1 minimum AVDD in full-power mode: 2.9 V", fontsize=8, color=C2)
    x.text(0.2, 3.0, "2.998 V", fontsize=8, color=INK2, va="bottom")
    x2 = x.twinx()
    x2.plot(tt, d["v(nr_ss)"][a:b] * 1e3, color=C4, lw=1, ls="--", label="NR/SS (mV)")
    x2.set_ylabel("NR/SS (mV)", color=C4)
    x2.set_ylim(700, 810)
    x2.spines["right"].set_visible(True)
    x2.grid(False)
    x.set(xlim=(0, 12), ylim=(2.85, 3.02), xlabel="ms", ylabel="V",
          title="+3.0VA: the last 3 % go through RNR (280 kΩ × C18, τ = 2.8 ms)")
    x = ax[1, 1]
    for key, col, lab in (("i(d1)", C2, "D1 red (+3.3V)"), ("i(d2)", C3, "D2 green (PG)"), ("i(d3)", C4, "D3 yellow (~CS)")):
        x.plot(tt, d[key][a:b] * 1e3, color=col, lw=1.5, label=lab)
    x.set(xlim=(0, 3), xlabel="ms", ylabel="mA", title="LED currents")
    x.legend(fontsize=8)
    fig.suptitle("01  Start-up: host 3.3 V (100 µs rise) → FB1 → IC10 → +3.3V → IC6 → +3.0VA", fontweight="bold")
    fig.tight_layout()
    save(fig, "sim01_power_startup.png")
    for i, (a2, b2) in enumerate(seg):     # inrush plateau: median current while +3.3V ramps
        tt2, v2 = t[a2:b2], d["v(+3.3v)"][a2:b2]
        sel = (v2 > 1.0) & (v2 < 3.0)
        m.setdefault("i_plateau", []).append(float(np.median(d["i(fb1)"][a2:b2][sel])))
    res["01"] = m


# ------------------------------------------------------------------ 02
def plot02():
    name = SIMS[1]
    d, m = read_raw(os.path.join(HERE, name + ".raw")), meas(name)
    t = d["time"]
    seg = steps(t)
    vh = [3.3, 3.47, 5.0, 5.5]
    cols = [C1, C3, C2, C4]
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.4))
    for (a, b), v, c in zip(seg, vh, cols):
        ax[0].plot(t[a:b] * 1e3, d["v(+3.3v)"][a:b], color=c, label=f"host {v:g} V")
        ax[0].plot(t[a:b] * 1e3, d["v(+3.0va)"][a:b], color=c, lw=1, ls=":")
        ax[1].plot(t[a:b] * 1e6, d["v(+3v3_fb)"][a:b], color=c, lw=1.2, label=f"host {v:g} V")
    ax[0].axhline(3.96, color=INK, lw=1, ls="--")
    ax[0].text(0.02, 3.98, "IC1 IOVDD: 3.96 V absolute maximum", fontsize=8)
    ax[0].text(1.6, 2.6, "dotted: +3.0VA", fontsize=8, color=INK2)
    ax[0].set(xlim=(0, 3), ylim=(0, 4.3), xlabel="ms", ylabel="V", title="+3.3V: clamped at 3.6 V above 3.87 V at the input")
    ax[0].legend(fontsize=8, loc="lower right")
    ax[1].axhline(7, color=INK, lw=1, ls="--")
    ax[1].text(39, 7.1, "IC10 EN/UVLO (tied to IN): 7 V absolute maximum", fontsize=8, ha="right")
    ax[1].set(xlim=(0, 40), ylim=(0, 10), xlabel="µs", ylabel="V",
              title="+3V3_FB at hot plug (100 nH ribbon + FB1 + C24)")
    ax[1].legend(fontsize=8)
    fig.suptitle("02  Host hot-plugged at 3.3 V, 3.47 V, 5 V or 5.5 V", fontweight="bold")
    fig.tight_layout()
    save(fig, "sim02_host_5v_clamp.png")
    res["02"] = m


# ------------------------------------------------------------------ 03
# TPS7A90 PSRR read by eye on Figure 5-6 of SBVS324B (VIN 3.6 V, VOUT 3.3 V,
# IOUT 10 mA, CNR/SS = CFF = 10 nF): the closest published case to OPEN_TEMP
# (0.3 V of headroom). Not simulated.
PSRR_F = [10, 100, 1e3, 1e4, 1e5, 5e5, 1e6, 2e6]
PSRR_DB = [57.5, 59, 59, 56, 50, 45, 42, 33]


def plot03():
    name = SIMS[2]
    d, m = read_raw(os.path.join(HERE, name + ".raw")), meas(name)
    f = d["frequency"]
    seg = steps(f)
    fig, ax = plt.subplots(figsize=(9, 4.8))
    for (a, b), L, c in zip(seg, ["0.5 µH", "1.5 µH", "3 µH"], [C4, C1, C2]):
        ax.semilogx(f[a:b], 20 * np.log10(np.abs(d["v(+3.3v)"][a:b])), color=c, label=f"+3.3V, FB1 = {L}")
    a, b = seg[1]
    g = 20 * np.log10(np.abs(d["v(+3.3v)"][a:b])) - np.interp(np.log10(f[a:b]), np.log10(PSRR_F), PSRR_DB)
    keep = f[a:b] <= 2e6
    ax.semilogx(f[a:b][keep], g[keep], color=C3, ls="--",
                label="+3.0VA estimated up to 2 MHz: +3.3V (1.5 µH) − IC6 PSRR (datasheet Fig. 5-6)")
    ax.xaxis.set_major_formatter(hz)
    ax.set(xlim=(10, 1e7), ylim=(-140, 10), xlabel="frequency", ylabel="dB (relative to the host noise)",
           title="03  Host 3.3 V noise passed to +3.3V and +3.0VA")
    ax.legend(fontsize=8, loc="lower left")
    fig.tight_layout()
    save(fig, "sim03_host_noise.png")
    m["est30_100k"] = [float(np.interp(5.0, np.log10(f[a:b]), g))]
    m["est30_1m"] = [float(np.interp(6.0, np.log10(f[a:b]), g))]
    res["03"] = m


# ------------------------------------------------------------------ 04
def plot04():
    name = SIMS[3]
    d = read_raw(os.path.join(HERE, name + ".raw"))
    f = d["frequency"]
    seg = steps(f)        # order: (src 0, 192), (src 1, 192), (src 0, 10k), (src 1, 10k), (src 0, 206k), (src 1, 206k)
    temps = [(150, 192.0, C2), (25, 10e3, C1), (-30, 206e3, C3)]
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.6))
    out = {}
    for i, (T, R, c) in enumerate(temps):
        a, b = seg[2 * i + 1]          # cable noise
        h = np.abs(d["v(adc_ntc1)"][a:b])       # V_CABLE = 1 V AC in series with the probe
        h = h / h[0]
        hdb = 20 * np.log10(h)
        fc = float(np.interp(-3.0, hdb[::-1], f[a:b][::-1]))
        g20 = float(np.interp(np.log10(2e4), np.log10(f[a:b]), hdb))
        ax[0].semilogx(f[a:b], hdb, color=c, label=f"{T} °C (RNTC {R:g} Ω): fc {fc:.0f} Hz, {g20:.1f} dB at 20 kHz")
        out[T] = {"fc": fc, "g20k": g20}
        a, b = seg[2 * i]              # VEXC disturbance
        k = RREF / (RS + R + RREF)
        e = d["v(adc_ntc1)"][a:b] / k - d["v(refin1p)"][a:b]
        edb = 20 * np.log10(np.abs(e) + 1e-30)
        ax[1].semilogx(f[a:b], edb, color=c, label=f"{T} °C")
        out[T]["e_max"] = float(edb.max())
        out[T]["f_emax"] = float(f[a:b][np.argmax(edb)])
    ax[0].axvline(2e4, color=INK2, lw=0.8, ls=":")
    ax[0].xaxis.set_major_formatter(hz)
    ax[0].set(xlim=(1, 1e6), ylim=(-60, 3), xlabel="frequency", ylabel="dB (relative to DC)",
              title="Noise picked up by the probe cable → AIN0")
    ax[0].legend(fontsize=8, loc="lower left")
    ax[1].xaxis.set_major_formatter(hz)
    ax[1].set(xlim=(1, 1e6), ylim=(-80, 5), xlabel="frequency", ylabel="dB (relative error / relative disturbance)",
              title="Disturbance on VEXC → code error (H_TAP − H_REFIN)")
    ax[1].legend(fontsize=8)
    fig.suptitle("04  Input filters: Rf 1 kΩ + Cf 33 nF (TAP), R42 1 kΩ + C22 33 nF (REFIN1)", fontweight="bold")
    fig.tight_layout()
    save(fig, "sim04_input_filters.png")
    res["04"] = out


# ------------------------------------------------------------------ 05
def plot05():
    name = SIMS[4]
    d = read_raw(os.path.join(HERE, name + ".raw"))
    t = d["time"]
    seg = steps(t)        # Rntc 192, 10k, 206k
    fig, ax = plt.subplots(figsize=(9, 4.8))
    out = {}
    for (a, b), (T, c) in zip(seg, [(150, C2), (25, C1), (-30, C3)]):
        r = d["v(adc_ntc1)"][a:b] / d["v(refin1p)"][a:b]
        err = np.abs(r / r[-1] - 1) / LSB
        tt = t[a:b]
        ax.semilogy(tt * 1e3, np.maximum(err, 1e-3), color=c, label=f"NTC channel at {T} °C")
        bad = np.where(err > 1)[0]
        out[T] = float(tt[bad[-1]]) if len(bad) else 0.0
    a, b = seg[1]
    for key, c, lab in (("v(adc_cal)", INK2, "AIN9 (25 °C check)"), ("v(adc_cal_hot)", C4, "AIN10 (150 °C check)")):
        r = d[key][a:b] / d["v(refin1p)"][a:b]
        err = np.abs(r / r[-1] - 1) / LSB
        ax.semilogy(t[a:b] * 1e3, np.maximum(err, 1e-3), color=c, lw=1, ls="--", label=lab)
    ax.axhline(1, color=INK, lw=1, ls="--")
    ax.text(0.2, 1.3, "1 LSB = 2⁻²⁴", fontsize=8)
    ax.axvline(10, color=INK, lw=1)
    ax.text(9.9, 1e3, "firmware\nwait\n(10 ms)", fontsize=8, ha="right")
    ax.set(xlim=(0, 12), ylim=(1e-2, 1e9), xlabel="time after REF_EN = 1 (ms)", ylabel="ratio error (LSB)",
           title="05  Settling of V(AIN) / V(REFIN1) after VEXC is switched on")
    ax.legend(fontsize=8, loc="upper right")
    fig.tight_layout()
    save(fig, "sim05_vexc_settling.png")
    res["05"] = out


# ------------------------------------------------------------------ 06
def plot06():
    name = SIMS[5]
    d = read_raw(os.path.join(HERE, name + ".raw"))
    v = d["v_refout"]
    seg = steps(v)        # 3 temperatures x 300 runs, each a VEXC sweep 2.4 ... 2.6 V
    n_run = len(seg) // 3
    codes = {k: np.zeros((3, n_run)) for k in ("ntc", "cal", "hot")}
    ratio_span = 0.0
    for j, (a, b) in enumerate(seg):
        ti, run = j // n_run, j % n_run      # .step run is the inner loop, T the outer one
        k = a + int(np.argmin(np.abs(v[a:b] - 2.5)))
        ref = d["v(refin1p)"][k]
        codes["ntc"][ti, run] = d["v(adc_ntc1)"][k] / ref / LSB
        codes["cal"][ti, run] = d["v(adc_cal)"][k] / ref / LSB
        codes["hot"][ti, run] = d["v(adc_cal_hot)"][k] / ref / LSB
        cs = d["v(adc_ntc1)"][a:b] / d["v(refin1p)"][a:b] / LSB
        ratio_span = max(ratio_span, float(cs.max() - cs.min()))
    temps = [-30, 25, 150]
    fig, ax = plt.subplots(1, 3, figsize=(15, 4.6))
    out = {"ratio_span_lsb": ratio_span}
    for i, (T, c) in enumerate(zip(temps, [C3, C1, C2])):
        code = codes["ntc"][i]
        r_est = RREF * (1 / (code * LSB) - 1) - RS
        dT = t_of_r(r_est) - T
        ax[0 if T < 100 else 1].hist(dT * 1e3, bins=30, color=c, alpha=0.75, label=f"{T} °C: {dT.mean()*1e3:+.1f} ± {dT.std()*1e3:.1f} m°C (max {np.abs(dT).max()*1e3:.0f})")
        out[T] = {"mean": float(dT.mean()), "std": float(dT.std()), "max": float(np.abs(dT).max())}
    for x, ttl in ((ax[0], "NTC channel at −30 °C and 25 °C"), (ax[1], "NTC channel at 150 °C")):
        x.set(xlabel="temperature error from R1, R9 (m°C)", ylabel="runs", title=ttl)
        x.legend(fontsize=8)
    cal_nom, hot_nom = 2 ** 24 * 10 / 21, 2 ** 24 * 10 / 11.2
    dc = (codes["cal"].ravel() / cal_nom - 1) * 1e6
    dh = (codes["hot"].ravel() / hot_nom - 1) * 1e6
    ax[2].hist(dc, bins=40, color=C1, alpha=0.75, label=f"AIN9 (7 989 150): ±{np.abs(dc).max():.0f} ppm max")
    ax[2].hist(dh, bins=40, color=C2, alpha=0.75, label=f"AIN10 (14 979 657): ±{np.abs(dh).max():.0f} ppm max")
    ax[2].set(xlabel="deviation from the expected code (ppm)", ylabel="runs", title="Check channels: code spread")
    ax[2].legend(fontsize=8)
    out["cal_ppm"] = float(np.abs(dc).max())
    out["hot_ppm"] = float(np.abs(dh).max())
    out["cal_mean"] = float(codes["cal"].mean())
    out["hot_mean"] = float(codes["hot"].mean())
    out["n"] = n_run
    fig.suptitle(f"06  Monte Carlo, {n_run} runs per temperature (uniform ±0.05 %, R44 ±0.1 %)", fontweight="bold")
    fig.tight_layout()
    save(fig, "sim06_tolerances.png")
    res["06"] = out


def write_results():
    r1, r2, r3, r4, r5, r6 = (res.get(k) for k in ("01", "02", "03", "04", "05", "06"))
    L = ["# OPEN_TEMP - LTspice results", "",
         "Generated by `run_simulations.py`. IC10 and IC6 are behavioral models: see the `.sub` headers for what they cover.", ""]
    if r1:
        L += ["## 01 Start-up (host 3.3 V, 100 µs rise; C16, C17 nominal / at 45 %)", "",
              "| Quantity | Schematic note | Simulated (nominal) | Simulated (C at 45 %) |", "|---|---|---|---|",
              f"| +3.3V at 99 % | 0.35 ms after the host | {r1['t33_99'][1]*1e3:.2f} ms | {r1['t33_99'][0]*1e3:.2f} ms |",
              f"| Inrush (plateau / peak) | 0.38 A, 0.49 A limit | {r1['i_plateau'][1]:.2f} A / {r1['i_inrush'][1]:.2f} A | {r1['i_plateau'][0]:.2f} A / {r1['i_inrush'][0]:.2f} A |",
              f"| PG_3V0A high | 1.53 ms | {r1['t_pg'][1]*1e3:.2f} ms | {r1['t_pg'][0]*1e3:.2f} ms |",
              f"| +3.0VA ≥ 2.9 V (AVDD min.) | — | {r1['t30_29'][1]*1e3:.2f} ms | {r1['t30_29'][0]*1e3:.2f} ms |",
              f"| +3.0VA at 99 % | 1.65 ms | {r1['t30_99'][1]*1e3:.2f} ms | {r1['t30_99'][0]*1e3:.2f} ms |",
              f"| +3.0VA at 10 ms | 2.998 V | {r1['v30_10m'][1]:.4f} V | {r1['v30_10m'][0]:.4f} V |",
              f"| D2 current | 0.87 mA | {r1['i_d2'][1]*1e3:.2f} mA | {r1['i_d2'][0]*1e3:.2f} mA |", ""]
    if r2:
        L += ["## 02 Host hot plug", "", "| Host | +3V3_FB max | +3.3V max | +3.3V settled | +3.0VA | IC10 dissipation |",
              "|---|---|---|---|---|---|"]
        for i, vh in enumerate([3.3, 3.47, 5, 5.5]):
            L.append(f"| {vh:g} V | {r2['vfb_max'][i]:.2f} V | {r2['v33_max'][i]:.3f} V | {r2['v33_end'][i]:.3f} V | "
                     f"{r2['v30_end'][i]:.3f} V | {r2['p_ic10'][i]*1e3:.1f} mW |")
        L.append("")
    if r3:
        L += ["## 03 Host noise (FB1 low-frequency inductance stepped)", "",
              "| FB1 | Max gain to +3.3V | at | 100 kHz | 1 MHz |", "|---|---|---|---|---|"]
        for i, Lf in enumerate(["0.5 µH", "1.5 µH", "3 µH"]):
            L.append(f"| {Lf} | {r3['g33_max'][i]:+.1f} dB | {r3['f_peak'][i]:.0f} Hz | {r3['g33_100k'][i]:.1f} dB | {r3['g33_1m'][i]:.1f} dB |")
        L += ["", f"+3.0VA estimated with the datasheet PSRR (Fig. 5-6): {r3['est30_100k'][0]:.0f} dB at 100 kHz, "
              f"{r3['est30_1m'][0]:.0f} dB at 1 MHz.", ""]
    if r4:
        L += ["## 04 Input filters", "", "| Temperature | TAP fc (note) | Simulated fc | At 20 kHz (note −28 dB) | Max VEXC → code error |",
              "|---|---|---|---|---|"]
        for T, note in ((-30, "458 Hz"), (25, "—"), (150, "2.35 kHz")):
            o = r4[T]
            L.append(f"| {T} °C | {note} | {o['fc']:.0f} Hz | {o['g20k']:.1f} dB | {o['e_max']:.1f} dB at {o['f_emax']:.0f} Hz |")
        L.append("")
    if r5:
        L += ["## 05 Settling after REF_EN = 1 (ratio error below 1 LSB = 2⁻²⁴)", "",
              "| Temperature | Time | Firmware wait |", "|---|---|---|"]
        for T in (-30, 25, 150):
            L.append(f"| {T} °C | {r5[T]*1e3:.2f} ms | 10 ms |")
        L.append("")
    if r6:
        L += [f"## 06 Tolerances ({r6['n']} runs per temperature)", "",
              "| Temperature | Mean error | Standard deviation | Maximum |", "|---|---|---|---|"]
        for T in (-30, 25, 150):
            o = r6[T]
            L.append(f"| {T} °C | {o['mean']*1e3:+.1f} m°C | {o['std']*1e3:.1f} m°C | {o['max']*1e3:.0f} m°C |")
        L += ["", f"AIN9 code: mean {r6['cal_mean']:.0f} (expected 7 989 150), ±{r6['cal_ppm']:.0f} ppm at most.",
              f"AIN10 code: mean {r6['hot_mean']:.0f} (expected 14 979 657), ±{r6['hot_ppm']:.0f} ppm at most.",
              f"VEXC from 2.4 to 2.6 V: the NTC channel code moves by {r6['ratio_span_lsb']:.1f} LSB at most "
              "(the 3.3 nA input current is the only non-ratiometric term).", ""]
    with open(os.path.join(HERE, "results.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))
    print("  results.md written")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=None)
    ap.add_argument("--no-run", action="store_true")
    args = ap.parse_args()
    todo = [s for s in SIMS if args.only is None or s[:2] in args.only]
    if not args.no_run:
        for s in todo:
            run(s)
    for s, fn in zip(SIMS, (plot01, plot02, plot03, plot04, plot05, plot06)):
        if os.path.exists(os.path.join(HERE, s + ".raw")):
            fn()
    write_results()
