# OPEN_TEMP - post-layout simulations

Goal: find out what the routed board does to the measurement. The LTspice decks 01-06 simulate the
schematic. The tests in this folder add the board itself:
- the copper of every net (resistance, inductance, coupling), extracted from `OPEN_TEMP.kicad_pcb`;
- the heat of the board, with KiTherm and OpenFOAM.

**Status (2026-12-15).** Run on the routing of 2026-12-14.

| Test | Status |
|---|---|
| LTspice 07 (supply impedance) | Done, about 1 hour |
| LTspice 08 (ratio error from the copper) | Done, 1 second |
| LTspice 09 (crosstalk of one SPI read) | Done, 2 h 40 (second run, see section 1) |
| KiTherm A, B, C | Done (`KiTherm/run_kitherm.py`, without the browser UI) |
| OpenFOAM A, B, C | Not run: WSL is not installed on the PC. The cases are generated |

Summary: the routed board adds less than 1 m°C at −30 °C and 25 °C. At 150 °C the copper adds up to
−6.8 m°C (NTC1) and the self-heating up to 3.4 m°C (scenario B). The resistor tolerances give a
standard deviation of 106 m°C at 150 °C (deck 06).

```
OPEN_TEMP.kicad_pcb
  └─ PCB/dump_pcb.py      (KiCad Python, read only) -> PCB/pcb_geometry.json
       ├─ PCB/parasitics.py   -> PCB/parasitics.json, LTspice/pcb_parasitics.lib
       │    └─ LTspice/postlayout.py -> 07, 08, 09 .cir  ── LTspice/run_postlayout.py -> results_postlayout.md
       └─ Thermal/power_map.py -> Thermal/power_map.csv, KiTherm/heat_sources_{A,B,C}.txt
            ├─ KiTherm/run_kitherm.py -> KiTherm/temps_{A,B,C}.csv ─┐
            └─ OpenFOAM/make_case.py -> OpenFOAM/cases/{A,B,C}     ─┴─ Thermal/thermal_error.py -> error in m°C
```

Run everything again after a routing change: `dump_pcb.py`, `parasitics.py`, `postlayout.py`,
`power_map.py` and `make_case.py`. Each one takes less than 2 minutes.

## 1. LTspice, post-layout (`LTspice/`)

| Deck | Question | Compared |
|---|---|---|
| 07_PostLayout_PDN | What impedance does IC1 see on AVDD, IOVDD, REFOUT and REGCAPA, from 1 kHz to 300 MHz? Is the decoupling close enough to the pins? | Schematic (kcu = 0) against the routed board (kcu = 1) |
| 08_PostLayout_Ratio | How many LSB and m°C does the copper add to each of the 8 channels and to the 2 checks? The copper is VEXC on In2, the REFIN1(+) tap at R42, the GND plane and its return currents, and the taps. | Same, at −30 / 25 / 150 °C, with ~CS high and low |
| 09_PostLayout_Crosstalk | What does one SPI read (5 MHz) and the D3 switching couple into the analog pins? Same question with the 614.4 kHz clock on CLK. | Without and with the extracted couplings |

```powershell
cd Simulation\LTspice
python postlayout.py        # already done, run again only if the board changed
python run_postlayout.py    # LTspice batch + figures in Images/Simulation + results_postlayout.md
```

Results (all values in `LTspice/results_postlayout.md`, figures in `Images/Simulation/07_*.png`, `08_*.png`):

| Deck 08: error from the copper, ~CS low | −30 °C | 25 °C | 150 °C |
|---|---|---|---|
| Worst channel (NTC1) | −0.08 m°C | −0.07 m°C | −6.8 m°C |
| Best channel (NTC6) | −0.01 m°C | −0.02 m°C | −4.9 m°C |

- The error has the same sign on all channels. Checks at 25 °C: AIN9 −0.23 ppm, AIN10 −1.01 ppm.
- The drop from the REFOUT pin to the REFIN1(+) pin goes from 3.3 µV (schematic) to 16.9 µV (routed board).

Where the error comes from (`LTspice/copper_breakdown.py`: deck 08 with the copper of one net at a time,
full table in `LTspice/results_copper_breakdown.md`). Probes at 150 °C, in m°C:

| Net | NTC1 | NTC2 | NTC3 | NTC4 | NTC5 | NTC6 | NTC7 | NTC8 |
|---|---|---|---|---|---|---|---|---|
| VEXC (pours on In2 and B.Cu) | −2.8 | −2.6 | −2.4 | −2.2 | −1.2 | −1.1 | −1.4 | −1.5 |
| NTCx_H (Rs to the connector) | −2.4 | −3.4 | −3.4 | −2.3 | −2.3 | −3.5 | −3.4 | −2.4 |
| NTCx_L (connector to Rref and tap) | −1.6 | −0.5 | −0.5 | −1.6 | −1.6 | −0.5 | −0.5 | −1.6 |
| GND | −0.1 | 0.0 | +0.1 | +0.1 | +0.1 | +0.1 | +0.1 | +0.1 |
| All the copper (deck 08) | −6.8 | −6.5 | −6.2 | −6.1 | −5.0 | −4.9 | −5.2 | −5.4 |
| All the copper before the rework of 2026-12-15 | −31.5 | −28.2 | −25.5 | −27.1 | −20.4 | −17.0 | −19.5 | −22.9 |

The sum of the single nets is within 0.2 m°C of the full board. A value of 0.03 m°C (0.2 LSB) on a
channel that the net does not touch is solver noise.

- **VEXC.** In2 is 15.2 µm thick (1.13 mΩ per square). Before the rework the REFIN1 tap (R42, TP4) was at
  the top of a neck 1.8 mm wide and the bar along R1 to R8 was 1.95 mm wide: VEXC gave two thirds of the
  error (−9.2 to −20.8 m°C). Now the neck is 7.4 mm wide and the bar 3.75 mm, and both are copied on
  B.Cu (35 µm) and tied to In2 by 14 vias. R1 is still 28 mm to the left of the neck and R8 16 mm to
  the right, so the left channels keep about 1.5 m°C more than the right ones. The drop changes with the
  current of the other channels, so it is not a fixed offset for one channel.
- **NTCx_H and NTCx_L.** Tracks in series with the probe, 0.4 mm wide (0.2 mm before). The current path
  has the same length on the eight channels (14.7 to 14.8 mm), but 3.6 mm of it is on In2, on the L side
  for NTC1, 4, 5, 8 and on the H side for the others. This In2 hop is 0.85 mm wide on NTC1, 4, 5, 8: the
  tracks then add 3.9 to 4.0 m°C on every channel. At 150 °C the probe is 192 Ω and its slope is
  4.3 Ω/K: 1 mΩ in series is 0.23 m°C.
- For comparison, the two wires of a probe cable are in series in the same way (`Rcab` in deck 08).
- Possible changes, not done: move the neck to the centre of the bar, or move the REFIN1 tap to the
  bottom of the neck. Or correct the error in the firmware with one series resistance for each channel.

| Deck 07: impedance at the IC1 pin (schematic → routed board) | 1 MHz | 10 MHz | 100 MHz |
|---|---|---|---|
| AVDD | 8.8 → 40.9 mΩ | 11.7 → 83.8 mΩ | 52.1 → 492 mΩ |
| IOVDD | 6.6 → 162 mΩ | 12.6 → 111 mΩ | 57.0 → 785 mΩ |
| REFOUT | 1.63 → 1.62 Ω | 96.9 → 26.9 mΩ | 0.61 → 1.41 Ω |
| REGCAPA | 1.57 → 1.56 Ω | 135 → 105 mΩ | 0.24 → 0.56 Ω |

| Deck 09: one SPI read | With the couplings | Without |
|---|---|---|
| Largest spike, NTC1 (AIN0) | 307 µV | 2.6 µV |
| Other channels, checks and VREF | 91 to 203 µV | 1.5 to 3.6 µV |
| Equivalent error over one conversion (80.2 ms) | below 10⁻⁶ LSB | |

- The spikes are at the two ~CS edges (20 µs and 27 µs). They have both signs, and their sum is zero.
- The 32 SCLK periods are almost not visible. The 614.4 kHz clock on CLK changes the peaks by less than 1 µV.
- The spike height depends on the 2 ns edge assumed for the host signals.

Notes on the runs:
- Deck 08, correction of 2026-12-15: the first results (−37.9 m°C on NTC1 at 150 °C, −0.95 m°C at 25 °C,
  AIN9 −14.2 ppm) had a numerical error. The copper model used 1 µΩ resistors when the copper is off;
  with 10 kΩ resistors in the same matrix, LTspice lost tens of LSB (NTC1 and NTC2 gave different codes
  on the schematic, where they are identical). The floor is now 100 µΩ in `PCB/parasitics.py`. NTC1 to
  NTC4 now agree within 0.5 LSB on the schematic. Decks 07 and 09 were run before this change and were
  not run again: their results are in mΩ and in tens of µV, far above this error.
- Deck 07: LTspice finds the DC operating point only with its pseudo-transient method, about 5 minutes
  for each of the 8 steps. These operating points have not been checked against deck 08.
- Deck 07: REFOUT shows a peak of about 300 Ω near 150 kHz, with and without the copper. It comes from
  the REFOUT model and its capacitors, not from the board.
- Deck 09: 4 steps, 9556 s in total with a 1 ns maximum time step. The first run stopped at t = 20 µs ("time step too small" on node `ic7_5`). The IC7 inverters
  switched with a comparison. They now use a smooth threshold (tanh), and the DOUT and CLK patterns have
  edges of about 2 ns.

Models are not manufacturer models: IC1 is reduced to what the board sees. IC6 and IC10 are the
behavioural models of decks 01-03 (07) or their steady-state equivalents (08, 09). The copper is
at 20 °C. The ribbon to the host (10 cm, 100 nH, 50 mΩ per wire) is an assumption.

First numbers from the extraction (copper only, before any simulation):

| Path | Copper resistance |
|---|---|
| VEXC: REFOUT pin (IC1.22) to R1 / R5 / R8 | 36 / 19 / 26 mΩ |
| VEXC: REFIN1 tap (R42) to R1 / R5 / R38 | 30 / 14 / 5.5 mΩ |
| GND: REFIN1(−) pin (IC1.13) to the exposed pad | 0.72 mΩ |
| GND: REFIN1(−) pin to R40 / R45 (check channels) | 2.3 / 2.0 mΩ |

Largest couplings into analog nets:
- +3.3V to AIN15: 0.45 pF (unused input);
- VEXC to CAL_TAP and to CAL_HOT_TAP: 0.19 and 0.20 pF;
- tap to tap: 0.25 pF.

No SPI net couples more than 0.05 pF into an analog net. The extraction model and its accuracy are
described at the top of `PCB/parasitics.py` (resistance exact within its assumptions, inductance
±30 %, coupling ±50 %).

## 2. Thermal: KiTherm and OpenFOAM (`Thermal/`, `KiTherm/`, `OpenFOAM/`)

Question: how warm do the precision resistors get from the board's own heat, and what error does
that add? The ERA-3VRW resistors are ±10 ppm/K; `thermal_error.py` converts the rise of each
resistor into m°C per channel.

| Scenario | Host | Probes | Air | Board power |
|---|---|---|---|---|
| A nominal | 3.3 V | 25 °C | still air, horizontal, 25 °C | 24.6 mW |
| B worst | 5 V (IC10 clamps) | 150 °C | still air | 46.1 mW |
| C fan | 3.3 V | 25 °C | 3 m/s along the board (propeller wash, assumption) | 24.6 mW |

- **KiTherm** (3D, layers resolved): run with `KiTherm/run_kitherm.py`, see `KiTherm/README.md`.

  | KiTherm 0.2.0 | A nominal | B worst | C fan |
  |---|---|---|---|
  | R1-R16 above the air | +0.30 to +0.35 K | +0.56 to +0.68 K | +0.09 to +0.12 K |
  | Largest difference between R1-R16 | 0.043 K | 0.111 K | 0.035 K |
  | Hottest part | D2 +0.81 K | D2 +1.16 K | D2 +0.58 K |
  | IC6 / IC10 / IC1 | +0.72 / +0.35 / +0.44 K | +1.08 / +1.14 / +0.74 K | +0.48 / +0.12 / +0.21 K |
  | NTC error at −30 / 25 / 150 °C (worst channel) | 0.05 / 0.09 / 1.75 m°C | 0.10 / 0.18 / 3.36 m°C | 0.02 / 0.03 / 0.61 m°C |
  | AIN9 check / AIN10 check | 0.18 / 11.6 m°C | 0.29 / 18.3 m°C | 0.07 / 5.3 m°C |

  The errors use the worst sign of the TCR. The AIN10 figure comes mostly from R45 (10 kΩ).
  Maps of the top face: `Images/Simulation/thermal_{A,B,C}_top.png`.
- **OpenFOAM** (air flow + board, chtMultiRegionSimpleFoam). Not run. Not installed: it needs WSL + Ubuntu +
  OpenFOAM ESI (openfoam.com). Until it runs, the thermal result comes from KiTherm only.
  - Then: `cd OpenFOAM/cases/A_still_air && ./Allrun` (about 300 k cells, estimate 10-30 min per case).
  - Then: `python ../../../Thermal/thermal_error.py --openfoam .`.
  - The board is a block with the in-plane conductivity of its copper (23.4 W/mK; 0.32 W/mK through),
    so hot spots come out lower than in KiTherm.
  - The dictionaries follow the ESI syntax but have never been run: expect small fixes on the
    first run.

## Not covered

- The probe cables and the connectors, which are off the board. Deck 08 has a `Rcab` parameter
  for them.
- ESD discharges, and conducted noise from the ESC on the bench.
- Measurements: these are simulations of a board that does not exist yet.
