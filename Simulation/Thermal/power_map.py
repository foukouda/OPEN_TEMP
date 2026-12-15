"""Heat sources of the OPEN_TEMP board, per part and per scenario (input of KiTherm and OpenFOAM).

Usage (from this folder, after ../PCB/dump_pcb.py):
    python power_map.py

Writes power_map.csv (Ref, x, y, side, box, W per scenario) and ../KiTherm/heat_sources_<S>.txt
(lines "REF  watts" to type in KiTherm's Heat sources step).

Scenarios (the same in KiTherm and OpenFOAM):
    A  nominal : host 3.3 V, the 8 probes at 25 C, continuous reading (~CS low, D3 on), still air 25 C
    B  worst   : host at 5 V by mistake (IC10 clamps +3.3V at 3.6 V), the 8 probes at 150 C
                 (largest REFOUT current), ~CS low, still air 25 C
    C  fan     : A in the propeller wash of the bench, 3 m/s along the board (KiTherm: h = 25 W/m2K)
Powers are calculated from the design values (schematic CALCULS & BUDGET panels, typical ground
currents), not measured. The probes themselves are off the board.
"""
import csv
import json
import math
import os

HERE = os.path.dirname(os.path.abspath(__file__))
GEO = json.load(open(os.path.join(HERE, "..", "PCB", "pcb_geometry.json"), encoding="utf-8"))
KIT = os.path.normpath(os.path.join(HERE, "..", "KiTherm"))


def rntc(T):
    return 10e3 * math.exp(3988 * (1 / (T + 273.15) - 1 / 298.15))


def powers(vrail, vhost, tprobe, cs_low=True):
    P = {}
    rs, rref = 1e3, 10e3
    i_ch = 2.5 / (rs + rntc(tprobe) + rref)
    for k in range(1, 9):
        P[f"R{k}"] = i_ch ** 2 * rs
        P[f"R{8 + k}"] = i_ch ** 2 * rref
    i_cal, i_hot = 2.5 / 21e3, 2.5 / 11.2e3
    P["R38"], P["R39"], P["R40"] = i_cal ** 2 * 1e3, i_cal ** 2 * 10e3, i_cal ** 2 * 10e3
    P["R43"], P["R44"], P["R45"] = i_hot ** 2 * 1e3, i_hot ** 2 * 200, i_hot ** 2 * 10e3
    i_vexc = 8 * i_ch + i_cal + i_hot
    i_div = 3.0 / (3.16e3 + 1.15e3)
    P["R33"], P["R34"] = i_div ** 2 * 3.16e3, i_div ** 2 * 1.15e3
    # IC1: AVDD core 675 uA, the reference buffer drops 3.0 - 2.5 V on the REFOUT current, IOVDD 80 uA
    P["IC1"] = 3.0 * 675e-6 + (3.0 - 2.5) * i_vexc + vrail * 80e-6
    i_avdd = 675e-6 + i_vexc
    P["IC6"] = (vrail - 3.0) * (i_avdd + i_div) + vrail * 2.1e-3
    i_d1 = (vrail - 1.8) / 1.5e3
    i_d2 = (vrail - 2.0) / 1.5e3
    i_d3 = (vrail - 2.0) / 1.5e3 if cs_low else 0.0
    P["D1"], P["R32"] = 1.8 * i_d1, 1.5e3 * i_d1 ** 2
    P["D2"], P["R36"] = 2.0 * i_d2, 1.5e3 * i_d2 ** 2
    P["D3"], P["R37"] = 2.0 * i_d3, 1.5e3 * i_d3 ** 2
    P["IC7"] = 25 * (i_d2 ** 2 + i_d3 ** 2)
    P["R30"] = vrail ** 2 / 100e3 if cs_low else 0.0
    i_tot = i_avdd + i_div + 2.1e-3 + i_d1 + i_d2 + i_d3 + 80e-6 + (vrail / 100e3 if cs_low else 0)
    if vhost > 3.87:                       # TPS259521 output clamp: linear drop vhost - 3.6 V
        P["IC10"] = (vhost - vrail) * i_tot + vhost * 175e-6
    else:
        P["IC10"] = i_tot ** 2 * 0.036 + vhost * 175e-6
    P["FB1"] = i_tot ** 2 * 0.25
    return P, i_tot


SCEN = {
    "A": dict(vrail=3.3, vhost=3.3, tprobe=25, air="still air, horizontal board, 25 C"),
    "B": dict(vrail=3.6, vhost=5.0, tprobe=150, air="still air, horizontal board, 25 C"),
    "C": dict(vrail=3.3, vhost=3.3, tprobe=25, air="forced air 3 m/s along x (KiTherm: h = 25 W/m2K both faces), 25 C"),
}


def main():
    fps = {f["ref"]: f for f in GEO["footprints"]}
    res = {}
    for s, c in SCEN.items():
        res[s], itot = powers(c["vrail"], c["vhost"], c["tprobe"])
        print(f"  {s}: {sum(res[s].values()) * 1e3:.1f} mW on the board, {itot * 1e3:.2f} mA from the host ({c['air']})")
    refs = sorted(set().union(*[set(p) for p in res.values()]),
                  key=lambda r: (r.rstrip("0123456789"), int("".join(ch for ch in r if ch.isdigit()) or 0)))
    with open(os.path.join(HERE, "power_map.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["ref", "x_mm", "y_mm", "side", "box_x0", "box_y0", "box_x1", "box_y1"] + [f"P_{s}_W" for s in SCEN])
        for r in refs:
            fp = fps[r]
            (x0, y0), (x1, y1) = fp["courtyard"]
            w.writerow([r, fp["pos"][0], fp["pos"][1], fp["side"], x0, y0, x1, y1] +
                       [f"{res[s].get(r, 0.0):.6g}" for s in SCEN])
    os.makedirs(KIT, exist_ok=True)
    for s, c in SCEN.items():
        with open(os.path.join(KIT, f"heat_sources_{s}.txt"), "w", encoding="utf-8") as f:
            f.write(f"# OPEN_TEMP scenario {s}: {c['air']}; host {c['vhost']} V, +3.3V at {c['vrail']} V, "
                    f"probes at {c['tprobe']} C. Total {sum(res[s].values()) * 1e3:.2f} mW.\n")
            f.write("# Ref  Power_W   (parts below 10 uW left out)\n")
            for r in refs:
                if res[s].get(r, 0) >= 1e-5:
                    f.write(f"{r:5s} {res[s][r]:.6f}\n")
    print("written: power_map.csv, ../KiTherm/heat_sources_{A,B,C}.txt")


if __name__ == "__main__":
    main()
