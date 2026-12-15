"""Measurement error caused by the board heating its own precision resistors.

Usage:
    python thermal_error.py temps.csv [--ambient 25] [--tcr 10] [--tcr44 25]
    python thermal_error.py --openfoam ../OpenFOAM/cases/A_still_air

temps.csv: one line per part, "ref,T_C" (header line allowed), from KiTherm (per-part
temperatures of the report) or written by --openfoam from the probes of the OpenFOAM case.
For every NTC channel the firmware uses the nominal Rs = 1 k and Rref = 10 k: a temperature
rise dT of Rs (R1-R8) and Rref (R9-R16) changes them by TCR x dT (ERA-3VRW: +-10 ppm/K;
the sign is unknown, the worst combination is kept). The result is the error in m°C of the
measured probe temperature at -30, 25 and 150 C, and the error of the two check channels.
"""
import argparse
import csv
import glob
import math
import os

B, R25, RS, RREF = 3988.0, 10e3, 1e3, 10e3


def rntc(T):
    return R25 * math.exp(B * (1 / (T + 273.15) - 1 / 298.15))


def t_of_r(r):
    return 1 / (1 / 298.15 + math.log(r / R25) / B) - 273.15


def channel_error(T, dts, dtr, tcr):
    """Worst error (K) on a probe at T when Rs is dts and Rref dtr above the calibration temperature."""
    worst = 0.0
    for ss in (-1, 1):
        for sr in (-1, 1):
            rs = RS * (1 + ss * tcr * dts)
            rref = RREF * (1 + sr * tcr * dtr)
            ratio = rref / (rs + rntc(T) + rref)
            r_est = RREF / ratio - RS - RREF
            e = t_of_r(r_est) - T
            worst = max(worst, abs(e))
    return worst


def read_temps(path):
    t = {}
    with open(path, encoding="utf-8") as f:
        for row in csv.reader(f):
            if len(row) >= 2:
                try:
                    t[row[0].strip()] = float(row[1])
                except ValueError:
                    pass
    return t


def from_openfoam(case):
    """Last line of the probes of the pcb region -> temps.csv next to the case."""
    idx = os.path.join(case, "probes_index.csv")
    refs = [r[0] for r in csv.reader(open(idx, encoding="utf-8"))][1:]
    files = sorted(glob.glob(os.path.join(case, "postProcessing", "**", "partTemps", "**", "T"), recursive=True))
    if not files:
        raise SystemExit(f"no probe file under {case}/postProcessing (has the case run?)")
    last = [l for l in open(files[-1]) if l.strip() and not l.startswith("#")][-1].split()
    vals = [float(v) - 273.15 for v in last[1:]]
    out = os.path.join(case, "temps.csv")
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ref", "T_C"])
        for r, v in zip(refs, vals):
            w.writerow([r, f"{v:.4f}"])
    print("written:", out)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("temps", nargs="?")
    ap.add_argument("--openfoam")
    ap.add_argument("--ambient", type=float, default=25.0)
    ap.add_argument("--tcr", type=float, default=10.0, help="ppm/K of R1-R16, R38-R40, R43, R45")
    ap.add_argument("--tcr44", type=float, default=25.0, help="ppm/K of R44 (200 ohm 0.1 %%, to check in the BOM)")
    a = ap.parse_args()
    path = from_openfoam(a.openfoam) if a.openfoam else a.temps
    T = read_temps(path)
    tcr = a.tcr * 1e-6
    rise = lambda r: T.get(r, a.ambient) - a.ambient
    print(f"Board parts above ambient ({a.ambient} C): " +
          ", ".join(f"{r} {rise(r):+.2f} K" for r in ("IC6", "IC10", "IC1", "D1", "D2", "D3") if r in T))
    print(f"\n| Channel | Rs rise | Rref rise | -30 C | 25 C | 150 C |\n|---|---|---|---|---|---|")
    for k in range(1, 9):
        ds, dr = rise(f"R{k}"), rise(f"R{8 + k}")
        e = [channel_error(t, ds, dr, tcr) * 1e3 for t in (-30, 25, 150)]
        print(f"| NTC{k} | {ds:+.2f} K | {dr:+.2f} K | {e[0]:.2f} m°C | {e[1]:.2f} m°C | {e[2]:.2f} m°C |")
    # check channels: R39 (25 C) and R44 (150 C) play the probe; the firmware compares the code to its expected value
    d38, d39, d40 = rise("R38"), rise("R39"), rise("R40")
    r39 = 10e3 * (1 + tcr * d39) + 1e3 * tcr * d38 + 10e3 * tcr * d40
    print(f"\nAIN9 check (25 C): up to {abs(10e3 * tcr * (abs(d39) + abs(d40)) + 1e3 * tcr * abs(d38)) / 448.6 * 1e3:.2f} m°C equivalent")
    d43, d44, d45 = rise("R43"), rise("R44"), rise("R45")
    hot = (200 * a.tcr44 * 1e-6 * abs(d44) + 1e3 * tcr * abs(d43) + 10e3 * tcr * abs(d45))
    print(f"AIN10 check (150 C): up to {hot / (B / 423.15 ** 2 * rntc(150)) * 1e3:.2f} m°C equivalent")
    print("\nGradient across the board (same TCR sign assumed): max - min of R1-R16 = "
          f"{max(rise(f'R{k}') for k in range(1, 17)) - min(rise(f'R{k}') for k in range(1, 17)):.3f} K")


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8")
    main()
