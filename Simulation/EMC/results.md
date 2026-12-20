# OPEN_TEMP - EMC, ESD, bus and accuracy (calculated)

Run of 2026-12-20 with the kicad-kibot skill and the values of `../simulation.json`. No board has been built: nothing here is measured.

## Radiated emission, class B limit at 10 m, 30 to 300 MHz

J9 cable 0.2 m. Margin in dB; a negative value is above the limit. Expect ±10 dB.

| Source | 1 m probe cable | 0.3 m probe cable |
|---|---|---|
| SCLK 5 MHz, no filter | -25 | -18 |
| SCLK 1 MHz, no filter | -12 | -4 |
| SCLK 5 MHz, 100 ohm and 47 pF at the host | -15 | -1 |
| SCLK 1 MHz, 100 ohm and 47 pF at the host | -2 | +12 |
| SCLK 1 MHz, 220 ohm and 220 pF at the host | +18 | +32 |
| SCLK 1 MHz, 220 ohm and 470 pF at the host | +24 | +39 |
| DOUT 0.5 MHz through RN3 | -3 | +9 |

Assumed: 3 ns edges, a clock that never stops (pessimistic, the host only reads in short bursts), 1/7 of the voltage drives the cable, one probe cable out of eight.

## Electrostatic discharge, 4 kV contact, peak current into the circuit

| Pin | Without protection | With protection |
|---|---|---|
| Probe, TAP side (IC2-IC5 fitted) | 4.4 A | 0 A |
| Probe, VEXC side (IC2-IC5 fitted) | 1.9 A | 0 A |
| J9 SPI to IC1 (**not protected**) | 14.8 A | 0.8 A |
| J9 ~CS to IC7 (**not protected**) | 14.9 A | 6.3 A |
| J9 +3.3V to IC10 (**not protected**) | 2.5 A | 0 A |

IC7 has no series resistor on ~CS: a protection on J9 alone is not enough for it. The clamps inside the circuits are assumed (1 ohm).
The pin 2 of IC2-IC5 is 5.0 mm from the nearest GND via; 4 nH are counted for it.

## Hot plug and bus

- Host at 5 V: 8.3 V on +3V3_FB (LTspice 02), 9.3 V with the general model. EN/UVLO of IC10 is tied to IN: 7 V maximum. With a 3.3 V host: 5.5 V, correct.
- Maximum SCLK: 5.1 MHz (0.1 and 0.2 m), 5.0 MHz (0.5 m), 4.7 MHz (1 m), from t2 = 80 ns and 10 ns of set-up time at the host.

## Field coupling on the board (openEMS, 0.2 mm mesh)

SCLK 5 MHz and DOUT 2.5 MHz into AIN0, AIN3, AIN7, REFIN1(+) and AIN10: 0.042 uV rms at most (AIN0), all harmonics added in phase.
Cables and connector bodies are not in the model.

## Accuracy of the board, without the probe

| | 25 °C | 150 °C |
|---|---|---|
| Noise of one conversion, 12.5 SPS | 0.02 m°C rms | 0.6 m°C rms |
| Sum of the maximum errors (resistors, linearity, drift 20 °C, leakage) | 0.017 °C | 0.28 °C |

Noise, linearity, drift and timing come from the AD7124-4 datasheet (Rev. C, same family): the AD7124-8 file could not be downloaded.
