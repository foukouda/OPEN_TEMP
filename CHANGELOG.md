# Changelog

All notable changes to this project are documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project uses [Semantic Versioning](https://semver.org/) (tags without a "v").

## [Unreleased]

### Added

-   EMC, ESD, bus, hot plug, heat and field coupling calculations (Simulation/simulation.json, Simulation/EMC/results.md)

-   Net-by-net breakdown of the copper error of deck 08 (Simulation/LTspice/copper_breakdown.py); deck 08 results corrected (numerical error of the first run)

-   Post-layout simulations in Simulation/ (copper extracted from the routed board, LTspice decks 07-09, KiTherm scenarios A, B, C, OpenFOAM cases prepared), results in README and Simulation/README.md

-   LTspice simulations in Simulation/LTspice (start-up, 5 V host clamp, host noise, input filters, VEXC settling, resistor tolerances) with behavioral models of the TPS259521 and TPS7A90, figures in Images/Simulation

-   KiCad 10 project restarted from the kicad-kibot skill (house skeleton, KDT template)

-   Sheets: AD7124-8 ADC, NTC inputs, power, connectors, holes

-   Doc sheets: block diagram, architecture, sequencing, revisions

-   4x M3 mounting holes H1-H4 to GND

-   JLCPCB 4-layer rules and stackup, self-contained lib/

-   CI: KiBot, DRAFT variant

-   Issue process: forms, labels, milestones, CONTRIBUTING

-   Edge frame as on OPEN_WEIGHT / OPEN_PHASE: 3.25 mm solder-mask openings over GND copper (top side cut at J9 and at the J1-J8 row, full loop on the bottom side) and 66 GND stitching vias 0.6/0.3 mm 1.75 mm from the edge

-   Filter on REFIN1(+): R42 1 kΩ + C22 33 nF C0G (4.82 kHz), so VEXC noise is filtered on the reference as well as on the taps

-   Second check channel on AIN10 (R43-R46, C23), equivalent to a probe at 150 °C; AIN9 stays the 25 °C check

-   Test pads TP7-TP13 on the hot check tap, on the unused inputs AIN11-AIN15 and on CLK

-   5 V host protection: IC10 TPS259521 between FB1 and +3.3V (new net +3V3_FB), R47 4.42 kΩ (0.49 A limit), C24 0.1 µF. +3.3V is held at 3.6 V when the host supplies 5 V

-   Power - Sequencing sheet filled: rail table, start-up timeline, recommended host sequence (calculated from the datasheets, not measured)

-   LCSC number ("Supplier Part Number") on every part

-   PCB updated from the schematic and every part placed inside the outline (host entry and protection under J9, LDO between J9 and IC1, reference and check channels on the right); routing still to do

-   Top silkscreen in the house style: board name in a cartouche like the bottom SONDES NTC box (OPEN TEMP, AD7124-8, 8 × NTC), table of values like the OPEN_PHASE version table (R1-R8 1 kΩ 0,05 %, R9-R16 10 kΩ 0,05 %, RN1-2 1 kΩ 5 %, C1-C8 33 nF C0G), FILTRE and PONT labels as test-point pills over the filter capacitors and the bridge resistors. F.Silkscreen only, 4 groups. DRC: no error, 74 → 88 warnings, all of the kinds already on the board (9 silk_overlap of a band or pill against its own knockout text, 5 text_thickness on Arial Black glyph tips)

-   3D pictures of the routed board in Images/ (top, bottom and two angled views) and a 12 s 3D animation (OPEN_TEMP.mp4 and OPEN_TEMP-spin.webp), shown at the top of the README as on OPEN_WEIGHT

-   Net colours in the PCB editor, one hue per power net: +3V3_J9 lilac, +3V3_FB anise green, +3.3V yellow, +3.0VA turquoise, VEXC magenta (OPEN_TEMP.kicad_pro), shown on all copper (net colour mode All in OPEN_TEMP.kicad_prl). GND keeps its layer colour. Table in the README

### Changed

-   NTC3/4 and NTC7/8 wired and placed as mirrors of NTC2/1 and NTC6/5 around RN1 / RN2: J3, J4, J7, J8 pin 1 = TAP, pin 2 = VEXC

-   Probe connectors J1-J8: JST PH S2B-PH-K-S (no lock) replaced by JST GH SM02B-GHS-TB (positive lock) for the vibrating test bench; same slots, In2.Cu tracks now reach the SMD pads through 8 vias

-   J9 moved 0.62 mm inward so the bottom-side edge frame runs straight past its pads (0.56 mm mask web)

-   C9 on REFOUT: 0.1 µF X7R 0603 replaced by 100 nF C0G 1206 (no voltage coefficient, no microphonics)

-   Bridge resistors R1-R16 and check resistors: Panasonic ERA-3VRW 0.05 % 10 ppm/°C (in stock) instead of the Yageo references

-   J9: plain pin header replaced by a keyed 2 x 5 box header (Würth WR-BHD), same pinout

-   Smaller passives on the power supply and around IC1, values checked against the TI datasheets (TPS7A90 SBVS324B, TPS2595 SLVSE57C): C16, C17 10 µF X7R 0805 → 22 µF X5R 0603 (CL10A226MQ8NRNC); C10-C15, C18-C20, C24 and R29-R37, R41, R42, R46, R47 0603 → 0402 (C18, C19 now X7R); mostly JLCPCB basic parts. Footprints swapped in place on the PCB, R32/R36/R37 tracks extended to the new pads; the project 0402 footprints have no silkscreen bars (KiCad's sit 0.10 mm from the pads, JLC rule 0.15 mm). Start-up inrush now 0.38 A nominal (limit 0.46 A minimum)

-   Filter capacitors C1-C8, C21-C23: 100 nF C0G 1206 → 33 nF C0G 0805 (TDK C2012C0G1H333JT000N, LCSC C76628), the largest C0G made in 0805; 100 nF C0G only exists in 1206. Channel corner now 458 Hz (−30 °C) to 2.35 kHz (155 °C), REFIN1(+) 4.82 kHz; ESC noise at 20 kHz still −28 dB at 25 °C, and the AD7124-8 only needs anti-aliasing around its 614.4 kHz modulator. Placed in head-to-tail pairs just above RN1 / RN2 with one GND via per pair, C21-C23 at the east corner of IC1, and routed to IC1 (DRC: no new item, 114 → 84 unconnected). C9 stays 100 nF C0G 1206, still unplaced

-   Power supply and IC1 support parts placed as in the datasheet layout examples (TPS7A90 SBVS324B Fig. 7-5, TPS2595 SLVSE57C Fig. 68, AD7124-8 layout notes): C9-C19, C24, IC6, IC10, R29-R31, R33, R34, R38-R47 and test pads TP1-TP13 moved; three +3V3_FB segments at IC10 replaced by one. DRC: 84 → 63 unconnected, no new error; 14 new silkscreen warnings (TP rings over their own pad, C17 pad under the IC6 outline). Routing still to do

-   README rewritten for the captured schematic

-   README status brought up to date: PCB routed (DRC 0 error, 0 unconnected, 88 warnings), board size 70 × 48 mm
-   Solder mask red (JLCPCB), silkscreen white

-   Board layout reworked (placement variant A): IC6, IC7, C16-C20, R29-R37, R41, R42, R46, R47, IC10, C24 and LEDs D1-D3 moved; test pads TP1-TP13 moved to the bottom side in two labelled columns (the TEST POINTS notes now say bottom side); bottom silkscreen with NTC 1-8 labels as a segmented band, a SONDES NTC box (−30…+155 °C, 10 kΩ ±1 %), the OPEN THRUST LAB logo and the OSHW logo (new project footprint). DRC: courtyard overlaps 17 → 0; 20 new clearance errors and 2 solder-mask bridges (SPI tracks and R30 inside the top GND edge-frame zone), 63 → 71 unconnected, 7 silkscreen texts under the minimum thickness. Routing still to do

-   Routing finished by hand on the variant A placement. In2.Cu (L3, power): the +3.3V and VEXC zones follow the circuit (+3.3V from IC10 out to the IC6 input, IOVDD of IC1 and IC7 / LEDs; VEXC from C9-R43 to the bridge row), the rest of L3 stays GND between them. F.Cu: small pours per power net at IC10 and IC6 (+3V3_J9, +3V3_FB, +3.3V, +3.0VA), power tracks 0.3-0.5 mm, ~CS on F.Cu, R35 turned 180°, R29 and R40 moved 0.15 mm. Bottom side: AIN11-AIN15 test pads and labels in one column at x 166.4, CAL HOT / CAL / VEXC labels moved onto TP7 / TP5 / TP4 where they now are, no track or via under a label, OPEN THRUST LAB logo moved 1.8 mm. DRC: 3 → 0 errors, 43 → 0 unconnected, 0 parity errors, silkscreen over copper 7 → 1

-   Copper of the excitation reworked after deck 08: VEXC neck 1.8 → 7.4 mm and bar 1.95 → 3.75 mm on In2, same shape copied on B.Cu (new zone VEXC B) with 14 vias; NTCx_H / NTCx_L tracks 0.2 → 0.4 mm; In2 hop of NTC1, 4, 5, 8 0.85 mm so the eight channels have the same series error. No part moved. Copper error at 150 °C (deck 08): −31.5 → −6.8 m°C on NTC1, −17.0 → −4.9 m°C on NTC6. DRC: no new item, 0 unconnected

-   Copper reworked again by hand: zone VEXC B on B.Cu and its 14 VEXC vias removed (VEXC stays on In2); 56 more GND stitching vias on a 5 mm grid (82 → 138); In2 hop on the other tap of each channel 0.4 → 0.85 mm (NTC1_L, NTC2_H, NTC3_H, NTC4_L, NTC5_L, NTC6_H, NTC7_H, NTC8_L); F.Cu pour on PG_3V0A instead of five 0.2 mm tracks; CAL_HOT_TAP 0.6 mm, ADC_CAL_HOT and R43 pad 2 0.4 mm, one VEXC F.Cu segment 0.8 mm, small F.Cu changes around IC7, ~CS and AIN11. No part moved. DRC: 0 errors, 0 unconnected, 74 warnings, one of them new (two GND vias at the same place, 183.0 / 91.5). Decks 07-09 not run again on this copper: the post-layout results in the README still describe the VEXC B version

-   Copper touched up by hand: F.Cu pour on +3.3V at IC7 instead of 0.25-0.3 mm tracks, +3.0VA tracks near IC6 0.2 → 0.4 mm and D2 cathode track 0.4 mm, CAL_TAP and ADC_CAL redrawn, redundant +3V3_FB / GND / +3.3V segments removed, one GND via added near C17. No part moved. DRC: no new item (0 errors, 0 unconnected, 88 warnings)

-   CI: KiBot variant DRAFT → PRELIMINARY, so the fabrication and assembly files are generated (Gerbers, drill, position file, PDF, STEP). The four 3D views of Images/ stay rendered by hand

### Fixed

-   Position file of the CI: measured from the same origin as the Gerbers (it used the auxiliary origin 64 / 106, so the parts would have landed beside the board)

-   Fabrication drawing: leftovers of the template removed (dimensions of a round board with three holes, empty "Ø??" callouts, 100 Ω impedance table and notes; this board has no controlled impedance), mounting holes called out as 4× Ø3.2, bottom copper named L4 instead of L6. Documentation layers only: Gerber copper, mask, paste, silkscreen, outline and drill identical, ERC / DRC identical

-   Two GND vias stacked at (183.0, 91.5): one removed. DRC: 88 → 87 warnings, no new item

-   C20, R32, R35, R36, R37: part numbers of 0402 parts on 0603 footprints, replaced by 0603 parts of the same value: C20 CC0603KRX7R9BB104 (C14663), R32, R36, R37 0603WAF1501T5E (C22843), R35 0603WAF1003T5E (C25803). Footprints and copper unchanged; ERC, DRC and netlist identical

### Removed
