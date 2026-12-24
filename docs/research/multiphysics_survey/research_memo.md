# BESS multiphysics: research update after latest critique
Date: 12 November 2026. Scope: evidence and methodology, not an assertion of implemented capability. Read the supplied 325-line critique in full. No deck edits made.

## 1. Central recommendation
Keep the research focused on **validated transformations from design changes to model inputs and evidence applicability**. Do not expand to more solvers before this transformation is independently testable. The novelty is not coupling electrical and thermal models, which already exists. The candidate contribution is an executable, auditable BESS-specific contract connecting typed CAD/configuration changes to parameter updates, model applicability, affected analyses, and acceptance reevaluation.

A stronger argument has four layers:
1. Physical models already exist, but their assumptions and required data differ.
2. A CAD change is not itself a physics input. Geometry/configuration must be mapped into parameters, domains and boundary conditions.
3. Incorrect mappings can survive full-versus-selective rerun comparison because both workflows share the same defect.
4. Therefore evaluate parameter mapping independently, then workflow reuse, then physical predictive adequacy. These are three different claims.

## 2. Newly read literature and what it changes

### Brosa Planella et al. (2022), A continuum of physics-based lithium-ion battery models reviewed
Published DOI: https://doi.org/10.1088/2516-1083/ac7d31
Read local full preprint PDF, especially Section 4 and conclusions; publication metadata independently verified. PDF: https://arxiv.org/pdf/2203.16091 . Published open PDF: https://pure.port.ac.uk/ws/portalfiles/portal/53370406/A_continuum_of_physics_based_lithium_ion_battery_models_reviewed_PDF.pdf

The review systematically relates microscopic, homogenized, DFN and single-particle models. Higher complexity adds parameterization and identifiability burdens, not guaranteed useful accuracy. **Use:** explain model selection by decision needs and available measurements, rather than choosing DFN simply because it is more detailed. The review's reduction arguments have chemistry/operating-regime qualifications, including flat OCP and electrolyte depletion. Do not label a generic SPM/DFN setup as validated for the selected LFP pack. This is a cell-model review, not a container airflow or BESS construction study.

### ENERGETIC D2.1 (2024), Benchmark of multiphysics models of battery systems including cooling
Public EU-project deliverable, not a peer-reviewed head-to-head performance benchmark. Final submitted 6 February 2024, project 101103667. Read full PDF relevant Sections 5.2.2–5.2.3, 7, 8.
https://energeticproject.eu/wp-content/uploads/2024/06/D2.1-Benchmark-of-multiphysics-models-of-battery-systems-including-cooling.pdf

Useful structure: classify white/grey/black-box models; distinguish lumped thermal, distributed thermal and electrothermal coupling; specify data/test requirements. Surface sensors may not represent internal temperature in large-format cells. Detailed chemistry, packaging and use cases often require dedicated data rather than a generic dataset. **Use:** a model-selection/data-readiness table. **Caution:** its generic 15–35°C and 5°C statements are not this project's OEM acceptance limits. Its broad software descriptions are not proof that a particular default OpenFOAM solver contains an electrochemical battery model.

### Laue, Röder & Krewer (2021), Practical identifiability of electrochemical P2D models for lithium-ion batteries
https://doi.org/10.1007/s10800-021-01579-5
Read publisher HTML abstract and methodological discussion (Sections 1–2 visible). This study shows ambiguity remaining after quasi-static OCP/C-rate parameterization and uses dynamic/electrode-resolved information to resolve it. **Use:** fit quality alone does not establish unique or physically interpretable parameters. Parameter uncertainty and identifiability belong in the model contract. **Limit:** do not generalize its exact experimental necessity to every ECM or all battery chemistries.

### Calearo et al. (2022), A methodology to model and validate electro-thermal-aging dynamics of electric vehicle battery packs
https://doi.org/10.1016/j.est.2022.105538
Full publisher PDF downloaded; read introduction, Section 6 and conclusion:
https://backend.orbit.dtu.dk/ws/portalfiles/portal/284287816/1_s2.0_S2352152X22015298_main.pdf

A practical pack-level electrical/thermal/aging methodology with real tests. Particularly useful critical detail: Section 6.1.3 supplies measured electrical quantities into the thermal test, rather than all predicted electrical outputs. That isolates thermal-model behavior but does not alone establish end-to-end coupled accuracy. The authors discuss limited characterization temperatures, extrapolation, unknown initial history and usable-versus-total capacity. **Use:** explicitly distinguish isolated subsystem validation from fully integrated prediction. Do not import its EV-specific error percentages as BESS targets; percentage error in Celsius is also less decision-relevant than absolute error and uncertainty.

### Secondary sources located but not fully read in this pass
- Parametrization of physics-based battery models from input–output data: A review of methodology and current research. DOI https://doi.org/10.1016/j.jpowsour.2021.230859 . Abstract and indexed sections read; publisher full-page returned403. Supports sensitivity, identifiability, experiment design, held-out validation as methodological categories, not detailed claims about all reviewed experiments.
- Review of thermal coupled battery models and parameter identification for lithium-ion battery heat generation in EV battery thermal management system. DOI https://doi.org/10.1016/j.ijheatmasstransfer.2023.124748 . Abstract/highlights read. Useful taxonomy simple heat-source/ECM/electrochemical; not yet a full-text evidence source.

## 3. Existing sources that remain essential
The prior verified memo is `/workspace/shared/bess_survey/review/physics_validation_research.md`.
- Yin2022 DOI10.1002/ente.202101131: explicit electric→heat→flow/temperature→electric coupling; direct-liquid cylindrical module, not prismatic coldplate validation.
- Lv2025 DOI10.3390/batteries11060219: cell calorimetry through module/cluster/container thermal modelling. Reopened full HTML this pass, reading Section2. Its 280Ah LFP air-cooled topology and validation point do not transfer to this design.
- Schimpe2018 DOI10.1016/j.apenergy.2017.10.129: keep as component-resolved energy accounting anchor; temperature-dependent self-discharge requires its own evidence, not calendar aging substituted as energy leakage.
- liionpack2022 DOI10.21105/joss.04051: network electrical coupling, not automatically CAD-sensitive spatial cooling.
- preCICEv2 DOI10.12688/openreseurope.14445.2: coupling infrastructure; correct interfaces do not guarantee model adequacy.

## 4. A concrete cable-route contract to add
Contract `CABLE_DC_R1` should have:
- Typed objects: route UID, terminal UIDs, conductor/material ID, electrical net ID, thermal-zone mapping.
- Inputs: conductor centerline length (not endpoint straight-line distance), cross-section, parallel paths, resistivity/reference temperature/temperature coefficient, connector resistances, prescribed or coupled conductor temperature, current/duty profile. Explicit SI units and parameter sources.
- Transform: R(T)=rho_ref[1+alpha(T-T_ref)]L/A + sum(R_contact), per conductor/path. V_drop=IR; Qdot=I²R. Return conductor/path resistance, voltage drop and spatially assigned heat.
- Scope: DC quasi-steady resistance, valid material/temperature range; distinguish fixed-current from constant-power control. A reroute can alter current if the controller maintains terminal power, so I²R should be recomputed in the electrical network, not blindly treated as fixed-current.
- Exclusions: AC skin/proximity effects, cable ampacity and enclosure thermal feedback unless separately represented. Length-only mapping does not establish ampacity under changed bundling/ambient conditions.
- Failure/review: disconnected topology, missing conductor specification, inconsistent units, unsupported thermal context, outside material range, unrepresented effect.
- Dependencies: electrical network, loss ledger and thermal model when cable heat is included; acceptance evaluation for current requirements. An acceptance-threshold-only edit reruns evaluation, not physics, unless it also changes control settings.
- Provenance: geometry revision, mapper version, material dataset version, solver configuration and applicability envelope.

Independent adapter tests: manually constructed line/polyline with known total length; SI/mm conversions; doubling L doubles only conductor-resistance term, not contact term; doubling A halves conductor term; reversing endpoint order preserves R; disconnected endpoint fails; label/color edit leaves physical projection unchanged. These are analytical/metamorphic verification cases, NOT physical validation. Add measured cable/connection resistance and thermal conditions if making predictive claims.

## 5. Physics adequacy and reuse need separate gates
1. Schema/topology gate.
2. **Applicability gate:** can this model express the effect the requested change may introduce?
3. Independent mapper checks.
4. Numerical execution/verification: convergence, conservation, mesh/time-step checks as appropriate.
5. Result eligibility and reuse decision.
6. Current-requirement evaluation.

Unknown physical effect must go to model extension or engineering review. Rerunning an inadequate model is not a conservative remedy. A converged result for a noncompliant design can remain valid evidence; keep execution status, validity and design acceptance separate.

## 6. Energy ledger and validation experiment
Choose explicit electrical boundary (e.g. PCC), include external auxiliary feeds, define charge–hold–discharge cycle and comparable start/end state. Keep separate:
- electrical battery/connection/PCS losses;
- cooling-system electrical input versus heat removed;
- BMS, fans, pumps, chiller, standby feeds (avoid counting equipment included in packaged COP twice);
- intrinsic self-discharge versus externally powered standby;
- capacity/resistance aging versus an instantaneous loss stream.

Subsystem validation uses measured boundary signals to isolate errors. Integrated validation uses the coupled model's predicted intermediate outputs and independently metered total energy. Both should be reported, otherwise good subsystem fits hide compounded coupling error. Temperature criteria should use peak/gradient/time-history errors with sensor uncertainty and intended decision tolerance, not an arbitrary universal1% or1°C threshold.

## 7. Slide additions with highest value
Main deck: one before/after cable-route case showing physical changes→new parameters→rerun/reuse/review→decision. One comparison table: known methods, evidence, transfer boundary, research gap. One three-layer evaluation figure: mapper correctness / workflow correctness / physical predictive adequacy.
Appendix: full contract; physical baseline identity/topology/cooling/data inventory; validation table separating subsystem and integrated tests. Do not replace these with additional solver logos or attractive but unvalidated temperature contours.
