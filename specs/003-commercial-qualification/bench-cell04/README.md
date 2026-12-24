# LG M50 cell 04 holdout

This comparison uses the independently recorded discharge from LG M50 cell 04. Records 4740–4778 of cycle 4, step 17 supply 39 surface-temperature, chamber-temperature, current and terminal-voltage readings between 0.04002 and 899.08002 seconds. The CSV excerpt includes the preceding at-rest record 4739 for the initial temperatures and record 4779 after the comparison window for interpolation. The excerpt preserves the original fields and values, with LF line endings.

Chang-Hui Chen, Ferran Brosa Planella, Kieran O'Regan, Dominika Gastol, W. Dhammika Widanage and Emma Kendrick published the original Maccor laboratory file as *Experimental data for “Development of Experimental Techniques for Parameterization of Multi-scale Lithium-ion Battery Models”*. The original file is `LGM50_cell04.csv`, SHA-256 `e1cbb60e79911824d5559f12db8e8ecdd4781d077a45f5b1ecbcf103aa271d9e`. Zenodo lists MD5 `f17615476283d2e15087165697ff9d7c`. [Dataset and original file](https://doi.org/10.5281/zenodo.4032561) · [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)

## Model and comparison

PyBaMM runs the existing Chen2020 SPMe lumped-thermal fixture at 5 A for 900 seconds starting at full SOC. It uses the measured initial surface temperature of 26.4205 °C and initial chamber temperature of 26.6633 °C. The standard worker provides terminal voltage and total cell heat on a 5-second grid. Linear interpolation places its voltage on the 39 observation times and supplies heat to an independent radial solver.

The radial model represents one cylinder of radius 10.5 mm and height 70 mm. The versioned module fixture supplies volumetric heat capacity of 2.85 MJ/(m³ K) and the assumed total ambient resistance of 20 K/W. The model assumes uniform volumetric heating, adiabatic ends and an effective radial conductivity of 0.5 W/(m K). Conductivity and resistance are fixed model assumptions. Chamber temperature varies according to the recorded values. The mesh uses concentric annular control volumes, a cell-centre-to-wall half-cell resistance and a Crank–Nicolson step of at most one second. Each mesh terminates steps exactly at observation times. The reported temperature is at the outer surface.

The checked-in thermal summary records the observed metrics. The generated comparison file includes per-observation results for 8, 16 and 32 radial cells, maximum mesh differences, integrated heat, heat removed, stored energy and balance residuals. Measured comparisons use the 32-cell surface prediction. This holdout measures error on one cell discharge. The archive provides no sensor calibration uncertainty or project acceptance tolerance for this window. Module and installation qualification still require applicable measurements, boundaries and acceptance criteria.

## Reproduce

Run from the repository root with the project's PyBaMM environment and a Chromium/Playwright installation. Supply `--original /path/to/LGM50_cell04.csv` when running the comparison to verify the published file digest and every retained field against the included excerpt.

```bash
core_python=packages/bess-core/.venv/bin/python
bench=specs/003-commercial-qualification/bench-cell04
PYTHONPATH=packages/bess-core/src "$core_python" "$bench/compare.py" --fixtures fixtures --output /tmp/bess-cell04
npm --prefix apps/desktop run build
PYTHONPATH=packages/bess-core/src python "$bench/replay.py" --comparison /tmp/bess-cell04 --assets apps/desktop/dist --core-python "$core_python" --chromium /usr/bin/chromium --receipt /tmp/bess-cell04/sample-export.json
```

The browser check loads the recorded values and the 32-cell prediction against design object C04. It checks the last sample in the viewer, Chat, the source edition, and both JSON downloads before restricting export rights and verifying HTTP 403. Each exported sample includes its original record number, exact step time encoded through the replay timestamp, source license, source-file and source-edition digests, replay digest and the comparison-file digest in the simulation source. The replay clock is the Unix epoch plus the instrument's recorded step time. The published minute-resolution acquisition clock supplies no UTC offset.
