# OPEN_TEMP - KiTherm (3D thermal of the routed board)

Run on 2026-12-15 with KiTherm 0.2.0 (build 26), without the browser UI: `run_kitherm.py`.
The results are in `temps_A.csv`, `temps_B.csv`, `temps_C.csv` and in `../README.md`.

**Question.** How warm do the precision resistors get from the board's own heat (IC6, IC10, IC1, LEDs),
and what error does that add to the probe temperature? The same three scenarios are used in
OpenFOAM (`../OpenFOAM`), so the two tools check each other.

| Scenario | Host | Probes | Air | Board power |
|---|---|---|---|---|
| A nominal | 3.3 V | 25 °C | still air, board horizontal, 25 °C | 24.6 mW |
| B worst | 5 V by mistake (IC10 clamps at 3.6 V) | 150 °C | still air, 25 °C | 46.1 mW |
| C fan | 3.3 V | 25 °C | propeller wash: h = 25 W/m²K both faces | 24.6 mW |

The powers are calculated (`../Thermal/power_map.py`, from the design values), not measured.

## Tool

KiTherm (github.com/samerps/KiTherm) is a standalone Python program, not a KiCad plugin. It meshes the
board with Gmsh and solves with SPARTA (default) or Elmer. Its author says it is in early development
and not a replacement for professional tools. It reads the KiCad 10 board of this project.

Installed on this PC as a uv tool (`kitherm env` checks Python, NumPy, SciPy, Gmsh and the solver).

## Run

```powershell
cd Simulation\KiTherm
& "$env:APPDATA\uv\tools\kitherm\Scripts\python.exe" run_kitherm.py        # A, B and C
& "$env:APPDATA\uv\tools\kitherm\Scripts\python.exe" run_kitherm.py B      # one scenario
python ..\Thermal\thermal_error.py temps_A.csv --ambient 25
```

`run_kitherm.py` copies the board to `board/` (KiTherm writes next to the board, and `board/` is not
committed), writes the KiTherm project of each scenario and runs `kitherm run`.

| Setting | Value |
|---|---|
| Stack-up | Read from the board: F.Cu and B.Cu 35 µm, In1.Cu and In2.Cu 15 µm, 1.586 mm in total |
| Copper | Zones, tracks, pads and the 190 plated holes |
| Heat sources | One per line of `heat_sources_<X>.txt`, plus R44 at 1 nW (to read its temperature) |
| Part models | IC1, IC6, IC10: "exposed pad". Resistors: "chip resistor". Others: "SMD package". Contact on the pads only |
| Boundary A, B | Natural convection + radiation (emissivity 0.9) on all faces, board horizontal, air at 25 °C |
| Boundary C | Fixed h = 25 W/m²K on all faces, no radiation, air at 25 °C |
| Mesh | KiTherm defaults: 0.1 mm near the sources, 0.5 mm in the copper. 3 266 866 tetrahedra |
| Temperature of a part | Maximum of its body (`T_max_C` of `results.json`) |

Facts of the run of 2026-12-15:
- Geometry and mesh: about 45 minutes (31 minutes to merge the 845 solids). Each solve: about 30 s on the
  GPU. B and C use the mesh of A again.
- Energy balance: 0.00 % error for the three scenarios.
- The `kicad-cli` copper export failed (exit 3221225477), so KiTherm used its built-in copper reader.
- The mesh has 2 degenerate tetrahedra. The solver reports that they carry no heat.
- No mesh refinement study: the step "solve again with a finer mesh and check that R1-R16 move by less
  than 0.01 K" is not done.

## What to look at

- R1-R16 temperature rise: the bridges sit at the bottom edge, far from IC6. The run gives +0.30 to +0.35 K
  at 25 mW: the whole board warms up, and R1-R16 stay within 0.043 K of each other. The error grows at 150 °C, where the NTC slope is lowest.
- R39 and R44 (check channels): the layout note keeps them away from IC6 and the LEDs.
- IC6, IC10, LEDs: hot spots. KiTherm resolves the layers; the OpenFOAM board is a homogeneous
  block, so OpenFOAM gives lower hot spots.
