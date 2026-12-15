"""Run the three KiTherm scenarios without the browser UI and write temps_{A,B,C}.csv.

Usage (from this folder, with the Python of the KiTherm tool, see `kitherm env`):
    <kitherm python> run_kitherm.py            # A, B and C
    <kitherm python> run_kitherm.py A          # one scenario

It works on board/OPEN_TEMP.kicad_pcb (a copy of the project board, made here if it is missing).
Heat sources come from heat_sources_<X>.txt. R44 and the other parts that thermal_error.py reads
are added with 1 nW so that the report gives their temperature.
- A, B: natural convection + radiation (emissivity 0.9) on every face, horizontal board, 25 C.
- C: fixed h = 25 W/m2K on every face, no radiation, 25 C.
"""
import csv
import json
import shutil
import subprocess
import sys
from pathlib import Path

from kitherm import kicad, project as P

HERE = Path(__file__).resolve().parent
BOARD = HERE / "board" / "OPEN_TEMP.kicad_pcb"
SRC = HERE.parent.parent / "OPEN_TEMP.kicad_pcb"
EXTRA = ["R44"]                       # no power, but its temperature is needed
EXPOSED = {"IC1", "IC6", "IC10"}
ALL = ["bottom_cu", "bottom_bare", "top_cu", "top_bare", "edges", "sources_top", "sources_sides"]


def powers(scn):
    out = {}
    for line in (HERE / f"heat_sources_{scn}.txt").read_text(encoding="utf-8").splitlines():
        if line.strip() and not line.startswith("#"):
            ref, w = line.split()
            out[ref] = float(w)
    for r in EXTRA:
        out.setdefault(r, 1e-9)
    return out


def make_project(scn, board):
    proj = P.default_project(BOARD, board)
    proj["case"] = scn
    proj["ambient_C"] = 25.0
    for ref, w in powers(scn).items():
        fp = board.footprint(ref)
        if fp is None:
            sys.exit(f"{ref}: not on the board")
        preset = "exposed_pad" if ref in EXPOSED else "resistor" if ref.startswith("R") else "smd_package"
        proj["sources"].append(P.new_source(fp, preset, w))
    if scn == "C":
        proj["boundaries"] = [{"name": "Fan, h = 25 W/m2K", "type": "convection", "h": 25.0, "emissivity": 0.0,
                               "surfaces": ALL}]
    else:
        proj["geometry"]["orientation"] = "horizontal"
        proj["boundaries"] = [{"name": "Natural convection + radiation", "type": "convection", "h_mode": "natural",
                               "h": 10, "emissivity": 0.9, "surfaces": ALL}]
    return proj


def main():
    todo = sys.argv[1:] or ["A", "B", "C"]
    if not BOARD.exists():
        BOARD.parent.mkdir(exist_ok=True)
        shutil.copy2(SRC, BOARD)
    board = kicad.load_board(BOARD)
    pp = P.project_path_for(BOARD)
    for scn in todo:
        proj = make_project(scn, board)
        P.save(proj, pp)
        print(f"=== scenario {scn}: {len(proj['sources'])} sources, "
              f"{sum(s['power'] for s in proj['sources']) * 1e3:.2f} mW", flush=True)
        subprocess.run([sys.executable, "-m", "kitherm", "run", str(BOARD), "--case", scn], check=True, cwd=HERE)
        res = json.loads((P.output_dir(P.load(pp)) / scn / "results.json").read_text(encoding="utf-8"))
        with open(HERE / f"temps_{scn}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["ref", "T_C"])
            for s in res["sources"]:
                w.writerow([s["ref"], f"{s['T_max_C']:.4f}"])
        print(f"written: temps_{scn}.csv", flush=True)
        # temperature map of the top face -> Images/Simulation/thermal_<X>_top.png
        subprocess.run([sys.executable, "-m", "kitherm", "report-pdf", str(BOARD), "--case", scn], check=True, cwd=HERE)
        shutil.copy2(P.output_dir(P.load(pp)) / scn / "report" / "01_map_top.png",
                     HERE.parent.parent / "Images" / "Simulation" / f"thermal_{scn}_top.png")


if __name__ == "__main__":
    main()
