# Energy balance and storage-state addendum

## Verified uploaded anchor
User supplied 63246.pdf (23 pages), accepted manuscript of Schimpe et al., Energy efficiency evaluation of a stationary lithium-ion battery container storage system via electro-thermal modeling and detailed component analysis. Applied Energy 210 (2018), 211–229. DOI https://doi.org/10.1016/j.apenergy.2017.10.129 .

Verified pages: p1/p3 prototype 192 kWh, 248 kW, 20 ft, LFP, eight racks, low-voltage grid. p5: self-discharge measured at 50% SOC over one month at 10/15/25/35/45/55°C; Fig5f is %/30d. Coulombic efficiency set to 100% because self-discharge represented separately. p18 explicitly requests real-world annual data for improved validation of thermal-management consumption. Do not portray all system annual performance as fully validated. Reported 70–80% conversion RTE and 23% overall SCR efficiency are case-specific, not modern BESS design targets.

## Proposed accounting
P_PCC positive for export. Discharge: P_PCC=eta_PCS,d*P_DC,out-P_aux,AC-P_ACpathloss. Charge: P_PCC=-(P_DC,in/eta_PCS,c+P_aux,AC+P_ACpathloss). Place DC auxiliaries at their actual circuit node. Integrate signed metered power: Eout=sum(max(P_PCC,0)*dt_h), Ein=sum(max(-P_PCC,0)*dt_h). Compare matched boundary/state cycles; include externally supplied auxiliaries if outside meter. kW*h=kWh; W*s/3.6e6=kWh.

Ledger: PCS load-dependent conversion; cell overpotential/hysteresis; busbars/cables/connectors I²R; intrinsic self-discharge; BMS/EMS/controls/standby; HVAC/chiller; pumps/fans; transformer if within boundary. Do not subtract detailed losses again after applying an RTE that already includes them.

Qdot_cooling [kW thermal] is not electric demand [kW electric]. P_chiller=Qdot_cooling/COP under declared conditions. Pump electrical P=delta_p*volumetric_flow/(eta_pump*eta_motor), SI units Pa*m3/s=W. Avoid adding pump/fan again when packaged COP already includes them. Heat removal is not a second electric loss. Heat-source location belongs in thermal balance.

## Self-discharge vs aging
For screening: q_next=q-(I_terminal+I_sd(T,SOC,time,SOH))*dt_s/3600 in Ah, discharge-positive; SOC=q/Qavailable. BMS/standby is external drain, not intrinsic cell self-discharge. Calendar aging changes available capacity and resistance at rest; capacity-fade percentage is not an additional per-step energy loss. Mechanistic side-reaction inventory/heat accounting must not be duplicated with empirical leakage/aging terms. A %/30d rate needs an explicit reference capacity vs remaining-charge definition; do not assume exponential law or reuse at arbitrary SOC. OCV drift includes relaxation/hysteresis/temperature changes; LFP plateau limits SOC inference. Use recharge/discharge capacity measurements and RPTs to distinguish reversible charge loss and irreversible capacity loss.

## Supporting primary sources
- SAM official: https://samrepo.nlr.gov/help/battery_storage_fom.html — auxiliary kW charge/discharge/idle, AC/DC location by topology; inspected full relevant section.
- Werner, Paarmann, Wetzel (2021), Calendar Aging of Li-Ion Cells—Experimental Investigation and Empirical Correlation. Batteries 7(2),28. https://doi.org/10.3390/batteries7020028 — read full sections on measurement. Graphite/NCA pouch, not EVE LFP; 40/50/60°C and different SOC. No universal %/month rate.
- Naumann et al. (2018), Analysis and modeling of calendar aging of a commercial LiFePO4/graphite cell. JES 17:153–169. https://doi.org/10.1016/j.est.2018.01.019 . Primary metadata/abstract https://portal.fis.tum.de/en/publications/analysis-and-modeling-of-calendar-aging-of-a-commercial-lifeposub/ . 29-month study, 17 static points ×3 cells; 9-month dynamic validation 15 points. Sony/Murata LFP, not EVE. Full text not inspected.
- Deutschen et al. (2018), Modeling the self-discharge by voltage decay of a NMC/graphite lithium-ion cell. JES 19:113–119. https://doi.org/10.1016/j.est.2018.07.003 . Primary abstract https://eref.uni-bayreuth.de/id/eprint/45466/ . Time-horizon models and prediction bands, NMC not LFP. Full text not inspected.
- Redondo-Iglesias et al. (2018), Global Model for Self-Discharge and Capacity Fade in Lithium-Ion Batteries Based on the Generalized Eyring Relationship. IEEE TVT 67:104–113. https://doi.org/10.1109/TVT.2017.2751218 . Candidate, metadata in author HAL and Werner reference list; full text not inspected.

## Product requirements
Declare meter boundary, mode state machine, ambient/solar/load time series, SOC/SOH initial/final, operating range, parameter provenance and uncertainty. Output losses by component and mode, net AC delivered energy, hold-time retained charge, capacity fade, peak temperature and cooling demand. Validation gate: energy balance residual, dt refinement, separate auxiliary metering, storage tests, independent holdout profiles. Do not invent performance numbers for current concept.
