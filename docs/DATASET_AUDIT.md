# Complete Dataset Audit (`docs/DATASET_AUDIT.md`)

**Scope:** Phase 1 — Read-only dataset, model, and experimental artifact audit for `D:\SATCom_Project`.
**Methodological Guardrails:**
- Original (`data/hybrid_link_dataset.csv`) and matched (`data/matched_ml_scenarios.csv`, `data/matched_rf_fso_scenarios_for_ml.csv`) synthetic datasets are kept strictly separate.
- Held-out 80:20 test benchmark (**98.05%**) is kept separate from full-dataset diagnostics (**99.61%**) and matched-scenario evaluation (**97.41%**).
- ERA5 cloud attenuation is **model-derived** from **ERA5 reanalysis** grid-mean liquid water path (LWP), **not** measured optical attenuation; both are kept strictly distinct from **synthetic** link-simulation datasets.
- The V1 June 1–7, 2025 Bengaluru pilot (168 hours) remains separate from the V2 expanded 2024 ERA5 dataset.
- Expanded ERA5 status (V2 manifest): **January–August 2024** have been retrieved and validated (**5,856 continuous hourly records**, zero missing values); **September 2024** is submitted to CDS and remains queued/accepted (not completed); **October 2024–December 2025** are not yet available, so the complete January 2024–December 2025 dataset is **not** available.
- Random Forest forecasting did **not** outperform persistence on the held-out pilot forecast test.
- MATLAB empirical BPSK/AWGN BER and Python theoretical coherent BPSK/AWGN BER are distinguished and not mixed without explicit comparability checks.

---

## 1. Dataset Inventory Summary

| Category | File Path | Size (Bytes) | Shape (Rows × Cols) | Missing / Dupes | Classification | Primary Intended Use |
|---|---|---:|---:|---|---|---|
| Original ML Dataset | `data/hybrid_link_dataset.csv` | 968,813 | 10,000 × 6 | 0 / 0 | Synthetic | Training & 80:20 held-out benchmark (98.05%) |
| Matched ML (4-feat) | `data/matched_ml_scenarios.csv` | 1,017,389 | 10,000 × 7 | 0 / 0 | Synthetic | Separate matched-scenario comparison (97.41%) |
| Matched (Legacy 5-col) | `data/matched_rf_fso_scenarios_for_ml.csv` | 588,582 | 10,000 × 5 | 0 / 0 | Synthetic | Legacy/archived; incompatible with 4-feature RF model |
| Trained Model | `results/rf_fso_random_forest.joblib` | 8,661,199 | — | — | Model artifact | Backend `/api/predict` inference |
| ML Eval (Full Diagnostic) | `results/ml_evaluation_metrics.json` | 1,106 | — | — | Diagnostic JSON | Diagnostic reference only (99.61% full-dataset) |
| ML Predictions (Full) | `results/ml_link_predictions.csv` | 995,057 | 10,000 × 7 | 0 / 0 | Diagnostic CSV | Full-dataset prediction inspection |
| Strategy Comparison (80:20) | `results/strategy_comparison.csv` | 113 | 3 × 3 | 0 / 0 | Benchmark CSV | Held-out 2,000-sample accuracy summary |
| Strategy Test Preds (80:20) | `results/strategy_test_predictions.csv` | 36,903 | 2,000 × 5 | 0 / 0 | Benchmark CSV | Held-out 2,000-sample per-row predictions |
| Strategy ML Report (80:20) | `results/strategy_ml_test_report.csv` | 350 | 5 × 5 | 0 / 0 | Benchmark CSV | Held-out 2,000-sample precision/recall/F1 |
| Matched ML Predictions | `results/matched_ml_predictions.csv` | 1,094,035 | 10,000 × 9 | 0 / 0 | Evaluation CSV | Matched-scenario per-row predictions |
| Final Strategy Accuracy | `results/step13_final_strategy_comparison.csv` | 221 | 4 × 5 | 0 / 0 | Evaluation CSV | 4-strategy accuracy on `matched_ml_scenarios.csv` |
| Final BER Comparison | `results/step14_ber_strategy_comparison.csv` | 468 | 4 × 6 | 0 / 0 | Simulated BER | 4-strategy theoretical BER summary |
| Per-Scenario BER | `results/step14_per_scenario_ber.csv` | 1,325,708 | 10,000 × 8 | 0 / 0 | Simulated BER | Per-scenario theoretical BER distribution |
| Final Summary CSV | `results/final_satcom_results_summary.csv` | 626 | 4 × 10 | 0 / 0 | Summary CSV | Frontend/UI results summary table |
| Sweep: RF | `results/rf_sweep_results.csv` | 88 | 4 × 4 | 0 / 0 | Simulated | Step 2 RF BER sweep |
| Sweep: FSO | `results/fso_sweep_results.csv` | 149 | 5 × 5 | 0 / 0 | Simulated | Step 3 FSO BER sweep |
| Sweep: Hybrid | `results/hybrid_sweep_results.csv` | 360 | 4 × 6 | 0 / 0 | Simulated | Step 4 hybrid BER sweep |
| ERA5 Pilot (Processed) | `data/weather/processed/bengaluru_era5_hourly.csv` | 33,076 | 168 × 22 | 0 / 0 | Reanalysis | Bengaluru June 1–7, 2025 hourly weather |
| ERA5 Pilot (Raw Units) | `data/weather/processed/bengaluru_era5_hourly_raw_units.csv` | 18,868 | 168 × 11 | 0 / 0 | Reanalysis | Raw-unit archival table |
| ERA5 1550 nm Attenuation | `data/weather/processed/bengaluru_era5_cloud_attenuation_1550nm.csv` | 49,883 | 168 × 28 | 0 / 0 | Model-derived | 1550 nm LWP cloud attenuation (30°–90°) |
| ERA5 Optical Sensitivity | `data/weather/processed/bengaluru_era5_optical_sensitivity.csv` | 108,783 | 168 × 48 | 0 / 0 | Model-derived | Droplet radius (5–20 µm) & elevation sensitivity |
| Forecast Predictions | `data/weather/forecast_experiment/forecast_predictions.csv` | 6,472 | 58 × 6 | 0 / 0 | Model-derived | Val (29) & Test (29) RF vs persistence forecast |
| Proactive Link Sim | `data/weather/forecast_experiment/link_selection_simulation.csv` | 91,360 | 348 × 18 | 0 / 0 | Simulated | Reactive vs proactive switching (29 test h × 4 el × 3 policies) |
| Test Fixture | `tests/fixtures/bengaluru_era5_hourly_synthetic_1week.csv` | 775 | 7 × 11 | 0 / 0 | Synthetic | Unit test fixture only (7 rows) |

---

## 2. Detailed Dataset Audits

### 2.1 Original Synthetic RF–FSO Dataset

#### `data/hybrid_link_dataset.csv`
- **File size:** 968,813 bytes | **Shape:** 10,000 rows × 6 columns | **Missing:** 0 | **Duplicates:** 0
- **Provenance:** Generated by `python/step6_generate_dataset.py` using `np.random.default_rng(2026)`.
- **Classification:** Synthetic.
- **Columns, types, units, and ranges:**
  - `rf_snr_db` (`float64`, dB): min `0.003688`, max `19.9991`, mean `10.1074` (uniform `[0, 20]`)
  - `fso_snr_db` (`float64`, dB): min `0.004757`, max `24.9983`, mean `12.4297` (uniform `[0, 25]`)
  - `atmospheric_loss_db` (`float64`, dB): min `0.004907`, max `14.9992`, mean `7.42774` (uniform `[0, 15]`)
  - `cloud_attenuation_db` (`float64`, dB): min `0.000213`, max `9.99926`, mean `4.94627` (uniform `[0, 10]`)
  - `fso_effective_snr_db` (`float64`, dB): min `-23.5746`, max `23.7863`, mean `0.055699` (`fso_snr_db - atmospheric_loss_db - cloud_attenuation_db`)
  - `selected_link` (`object`, categorical): `RF` (8,216), `FSO` (1,784); rule: `FSO` if `fso_effective_snr_db > rf_snr_db` else `RF`.
- **Intended use:** Primary training dataset and 80:20 stratified held-out benchmark (`random_state=42`, **98.05%** accuracy).

---

### 2.2 Matched RF–FSO Datasets

#### `data/matched_ml_scenarios.csv`
- **File size:** 1,017,389 bytes | **Shape:** 10,000 rows × 7 columns | **Missing:** 0 | **Duplicates:** 0
- **Provenance:** Generated by `python/step11_generate_matched_ml_dataset.py` using `np.random.default_rng(2027)` with feature ranges matching `step6_generate_dataset.py`.
- **Classification:** Synthetic.
- **Columns, types, units, and ranges:**
  - `scenario` (`int64`, 1-based index): min `1`, max `10000`, mean `5000.5`
  - `rf_snr_db` (`float64`, dB): min `0.000773`, max `19.9966`, mean `10.0326`
  - `fso_snr_db` (`float64`, dB): min `0.001095`, max `24.9933`, mean `12.438`
  - `atmospheric_loss_db` (`float64`, dB): min `0.000245`, max `15.0`, mean `7.49386`
  - `cloud_attenuation_db` (`float64`, dB): min `0.000125`, max `9.99994`, mean `4.99005`
  - `fso_effective_snr_db` (`float64`, dB): min `-23.888`, max `24.2696`, mean `-0.045888`
  - `selected_link` (`object`, categorical): `RF` (8,185), `FSO` (1,815)
- **Intended use:** Separate matched-scenario evaluation (**97.41%** accuracy) and theoretical BER comparison (`step12`–`step14`). Must not be mixed with the original 80:20 held-out test.

#### `data/matched_rf_fso_scenarios_for_ml.csv`
- **File size:** 588,582 bytes | **Shape:** 10,000 rows × 5 columns | **Missing:** 0 | **Duplicates:** 0
- **Provenance:** Earlier matched-scenario table used by `python/step10_evaluate_matched_scenarios.py`.
- **Classification:** Synthetic.
- **Columns, types, units, and ranges:**
  - `Scenario` (`int64`): min `1`, max `10000`, mean `5000.5`
  - `RF_SNR_dB` (`float64`, dB): min `0.000175`, max `14.9958`, mean `7.41239`
  - `FSO_Attenuation_dB` (`float64`, dB): min `0.001577`, max `9.99925`, mean `5.0453`
  - `FSO_Nominal_SNR_dB` (`int64`, dB): constant `10`
  - `FSO_EffectiveSNR_dB` (`float64`, dB): min `0.000752`, max `9.99842`, mean `4.9547`
- **Intended use:** Legacy/archived reference only. Lacks `cloud_attenuation_db` and has a narrower `RF_SNR_dB` range (`[0, 15]`) and constant `FSO_Nominal_SNR_dB = 10`, making it incompatible with the 4-feature Random Forest model.

---

### 2.3 Original Model and Evaluation Artifacts

- **`results/rf_fso_random_forest.joblib`** (8,661,199 bytes): Serialized dictionary `{"model": RandomForestClassifier, "features": ["rf_snr_db", "fso_snr_db", "atmospheric_loss_db", "cloud_attenuation_db"]}` trained by `python/step7_train_model.py` (`n_estimators=200`, `random_state=42`, `class_weight="balanced"`). Powers `backend/main.py` (`/api/predict`).
- **`results/ml_evaluation_metrics.json`** (1,106 bytes): Full-dataset diagnostic (`dataset_rows=10000`, `accuracy_full_dataset=0.9961`, confusion matrix `[[8210, 6], [33, 1751]]`). Explicitly noted as diagnostic only, **not** independent test performance.
- **`results/ml_link_predictions.csv`** (995,057 bytes | 10,000 × 7 | 0 missing, 0 dupes): Columns `rf_snr_db`, `fso_snr_db`, `atmospheric_loss_db`, `cloud_attenuation_db`, `fso_effective_snr_db`, `selected_link` (`RF`: 8,216, `FSO`: 1,784), `predicted_link` (`RF`: 8,243, `FSO`: 1,757). Full-dataset diagnostic predictions from `step8_evaluate_model.py`.
- **`results/strategy_comparison.csv`** (113 bytes | 3 × 3 | 0 missing, 0 dupes): Columns `Strategy` (`RF-only`, `Rule-based`, `ML-based`), `Selection_Accuracy` (`0.8215`, `1.0`, `0.9805`), `Accuracy_Percent` (`82.15`, `100.0`, `98.05`). Generated by `step9_compare_strategies.py` on the **2,000-sample 80:20 held-out test split**.
- **`results/strategy_test_predictions.csv`** (36,903 bytes | 2,000 × 5 | 0 missing, 0 dupes): Columns `Unnamed: 0` (`int64`, original row index `2..9998`), `Actual_Link` (`RF`: 1,643, `FSO`: 357), `RF_Only_Prediction` (`RF`: 2,000), `Rule_Based_Prediction` (`RF`: 1,643, `FSO`: 357), `ML_Based_Prediction` (`RF`: 1,670, `FSO`: 330).
- **`results/strategy_ml_test_report.csv`** (350 bytes | 5 × 5 | 0 missing, 0 dupes): Columns `Unnamed: 0` (`RF`, `FSO`, `accuracy`, `macro avg`, `weighted avg`), `precision`, `recall`, `f1-score`, `support`. Held-out 2,000-sample classification report (`accuracy = 0.9805`).

---

### 2.4 BER and Strategy Comparisons

- **`results/matched_ml_predictions.csv`** (1,094,035 bytes | 10,000 × 9 | 0 missing, 0 dupes): Evaluates `rf_fso_random_forest.joblib` on `data/matched_ml_scenarios.csv` (`step12_evaluate_matched_ml.py`). Adds `ml_predicted_link` (`RF`: 8,302, `FSO`: 1,698) and `prediction_correct` (`bool`, mean `0.9741` = 97.41%).
- **`results/step13_final_strategy_comparison.csv`** (221 bytes | 4 × 5 | 0 missing, 0 dupes): 4-strategy accuracy on `matched_ml_scenarios.csv`: `FSO-only` (`18.15%`), `RF-only` (`81.85%`), `Random Forest` (`97.41%`), `Rule-based` (`100.00%`).
- **`results/step14_ber_strategy_comparison.csv`** (468 bytes | 4 × 6 | 0 missing, 0 dupes): Theoretical coherent BPSK/AWGN BER summary on `matched_ml_scenarios.csv`:
  - `Rule-based`: mean `0.00548393`, median `1.24491e-07`, reduction vs RF `35.7038%`
  - `Random Forest`: mean `0.00561874`, median `1.29268e-07`, reduction vs RF `34.1233%`
  - `RF-only`: mean `0.00852917`, median `3.26198e-06`
  - `FSO-only`: mean `0.134608`, median `0.0806124`, reduction vs RF `-1478.21%`
- **`results/step14_per_scenario_ber.csv`** (1,325,708 bytes | 10,000 × 8 | 0 missing, 0 dupes): Per-scenario theoretical BER values (`RF_Theoretical_BER`, `FSO_Theoretical_BER`, `Rule_Based_Theoretical_BER`, `ML_Theoretical_BER`, `ML_Selected_Link`).
- **`results/final_satcom_results_summary.csv`** (626 bytes | 4 × 10 | 0 missing, 0 dupes) & **`results/final_satcom_results_report.txt`** (3,146 bytes): Merged summary of `step13` + `step14` plus `ml_evaluation_metrics.json`.
- **Step 2–4 Sweep CSVs (Simulated):**
  - `results/rf_sweep_results.csv` (88 bytes | 4 × 4): `SNR_dB` (`0..15`), `BER` (`0..0.08`), `Errors`, `TotalBits` (`10000`).
  - `results/fso_sweep_results.csv` (149 bytes | 5 × 5): `Attenuation_dB` (`0..10`), `EffectiveSNR_dB` (`0..10`), `BER` (`0..0.0817`), `Errors`, `TotalBits` (`10000`).
  - `results/hybrid_sweep_results.csv` (360 bytes | 4 × 6): `RF_SNR_dB`, `FSO_EffectiveSNR_dB`, `RF_TheoryBER`, `FSO_TheoryBER`, `SelectedLink`, `SelectedBER`.
- **Supporting text/inventory/images in `results/`:** `step16_final_ber_analysis.txt` (984 bytes), `project_inventory.csv` (1,951 bytes | 24 × 3), `06_ML_Confusion_Matrix.png`, `bpsk_awgn_validation.png`, `step13_final_strategy_comparison.png`, `step14_ber_strategy_comparison.png`, `strategy_comparison.png`, `threshold_switching.png`.

---

### 2.5 ERA5 Weather Data, Metadata, Processed Files, and Manifest

- **Pilot Raw Files (`data/weather/raw/`):**
  - `bengaluru_era5_2025-06_download.zip` (129,971 bytes), `data_stream-oper_stepType-instant.nc` (97,182 bytes), `data_stream-oper_stepType-accum.nc` (32,455 bytes). Gitignored.
- **Pilot Metadata (`data/weather/processed/bengaluru_era5_metadata.json`, 5,106 bytes):**
  - Station: Bengaluru (`12.97°N, 77.59°E`); nearest ERA5 0.25° grid point selected: `13.0°N, 77.5°E` (`10.31 km` distance).
  - Range: `2025-06-01T00:00:00+00:00` to `2025-06-07T23:00:00+00:00`, **168 continuous hourly rows**, 0 missing, 0 invalid, 0 dropped.
- **Processed Pilot Weather (`data/weather/processed/bengaluru_era5_hourly.csv`):**
  - **File size:** 33,076 bytes | **Shape:** 168 × 22 | **Missing:** 0 | **Duplicates:** 0 | **Classification:** Reanalysis (historical ERA5, not real-time/measured).
  - Variables & units: `era5_total_cloud_cover_fraction` (0.0324–1.0, mean 0.6183), `era5_total_precipitation_mm` (mm/h, 0–2.9745, mean 0.0315), `era5_total_column_cloud_liquid_water_kg_m2` (kg m⁻², 9.16e-5–0.2836, mean 0.0607), `era5_total_column_cloud_ice_water_kg_m2` (kg m⁻², 0–0.0492, mean 0.0037), `era5_temperature_2m_degC` (°C, 20.47–30.94, mean 25.39), `era5_dewpoint_temperature_2m_degC` (°C, 18.11–21.62, mean 20.00), `era5_surface_pressure_Pa` (Pa, 91,150.1–91,683.2, mean 91,418.3), `era5_total_column_water_vapour_kg_m2` (kg m⁻², 27.58–46.10, mean 35.30), `era5_relative_humidity_pct` (%, Magnus approximation, 46.34–94.46, mean 73.39), plus 9 `*_invalid` boolean flags (all `False`).
- **Raw-Units Pilot Weather (`data/weather/processed/bengaluru_era5_hourly_raw_units.csv`):**
  - **File size:** 18,868 bytes | **Shape:** 168 × 11 | **Missing:** 0 | **Duplicates:** 0. Preserves `K` for temperatures and `m` for hourly precipitation.
- **Expanded ERA5 Config & Manifest Status:**
  - `config/era5_bengaluru_expanded.json` (752 bytes) configures `2024-01-01` to `2025-12-31`, `allow_multi_year_downloads: true`.
  - Earlier V1 manifest (`data/weather/expanded/raw/retrieval_manifest.json`, 450 bytes): `completed_months: {}`, `failed_months: {"2024-01": PermissionError, "2024-02": PermissionError}` — these entries describe an earlier ingestion attempt and are **not** the current V2 manifest status.
  - Current V2 expanded ERA5 status (separate from the 168-hour June 2025 V1 pilot): **January–August 2024** are retrieved and validated (**5,856 continuous hourly records**, zero missing values); **September 2024** is submitted to CDS and remains queued/accepted (not completed); the complete January 2024–December 2025 dataset is **not** yet available.
- **Unit Test Fixture (`tests/fixtures/bengaluru_era5_hourly_synthetic_1week.csv`):**
  - **File size:** 775 bytes | **Shape:** 7 × 11 | Synthetic 7-hour fixture for unit tests only.

---

### 2.6 Optical Attenuation, Sensitivity, and Forecasting Outputs

- **`data/weather/processed/bengaluru_era5_cloud_attenuation_1550nm.csv`** (49,883 bytes | 168 × 28 | 0 missing, 0 dupes) & **`bengaluru_era5_cloud_attenuation_metadata.json`** (1,662 bytes):
  - **Classification:** Model-derived (first-order liquid-cloud optical depth at **1550 nm**, $Q_{\text{ext}}=2.0$, $\rho_{\text{water}}=1000\text{ kg/m}^3$, $r_{\text{eff}}=10\ \mu\text{m}$; slant scaling $1/\sin\theta$), **not** measured optical attenuation.
  - Added columns: `cloud_optical_depth_1550` (0.0137–42.54, mean 9.11), `cloud_attenuation_vertical_db` (0.0596–184.77 dB, mean 39.57 dB), `cloud_attenuation_30deg_db` (0.1193–369.54 dB, mean 79.15 dB), `cloud_attenuation_45deg_db` (0.0843–261.31 dB, mean 55.97 dB), `cloud_attenuation_60deg_db` (0.0689–213.36 dB, mean 45.70 dB), `cloud_attenuation_90deg_db` (identical to vertical).
- **`data/weather/processed/bengaluru_era5_optical_sensitivity.csv`** (108,783 bytes | 168 × 48 | 0 missing, 0 dupes), **`bengaluru_era5_optical_sensitivity_metadata.json`** (4,479 bytes), **`bengaluru_era5_optical_sensitivity_report.txt`** (1,507 bytes):
  - Sensitivity across $r_{\text{eff}} \in \{5, 10, 15, 20\}\ \mu\text{m}$ and $\theta \in \{30^\circ, 45^\circ, 60^\circ, 90^\circ\}$. Mean vertical attenuation ranges from `79.15 dB` (5 µm) to `19.79 dB` (20 µm).
- **Forecasting Experiment (`data/weather/forecast_experiment/`):**
  - `forecast_predictions.csv` (6,472 bytes | 58 × 6 | 0 missing, 0 dupes): Validation (29) + Test (29) next-hour `cloud_attenuation_vertical_db` predictions. Random Forest (`n_estimators=200`, `max_depth=3`, `min_samples_leaf=3`) **did not outperform persistence** on test (RF MAE `5.3314 dB`, RMSE `8.1009 dB` vs. persistence MAE `4.6733 dB`, RMSE `7.5603 dB`).
  - `link_selection_simulation.csv` (91,360 bytes | 348 × 18 | 0 missing, 0 dupes): 29 test hours × 4 elevations × 3 policies (`reactive_zero_latency`, `proactive_random_forest`, `proactive_persistence`), assumed `rf_snr_assumed_db=10.0`, `fso_clear_sky_snr_assumed_db=60.0`, `1 dB` hysteresis. Includes `rf_theoretical_log10_ber`, `fso_theoretical_log10_ber`, `selected_theoretical_log10_ber`.
  - Supporting artifacts: `evaluation_metrics.json` (14,324 bytes), `experiment_report.txt` (2,936 bytes), `forecast_test.png` (329,062 bytes), `switching_results.png` (136,522 bytes).

---

### 2.7 MATLAB / Simulink Files

- **`matlab/step1_bpsk_baseline.m`** (1,717 bytes): Simulates empirical BPSK over AWGN ($N=100{,}000$ bits, $E_b/N_0 = 0:2:14\text{ dB}$) and compares against theoretical $0.5\,\text{erfc}(\sqrt{\gamma})$. References `results/bpsk_baseline_validation.png` and `results/bpsk_baseline_validation.csv`, neither of which is currently in `results/` (only `results/bpsk_awgn_validation.png` and root `bpsk_baseline.png` exist).
- **`simulink/step2_rf_link.slx`** (23,103 bytes): Binary Simulink RF link model; no exported CSV results are present in `results/`.

---

## 3. Summary & Recommendations

### 1. Dataset Inventory Summary
- **23 CSV datasets** (0 missing values, 0 duplicate rows across all CSVs), **1 trained `.joblib` model**, **5 JSON metadata/metric files**, **3 TXT reports**, **8 PNG plots**, **1 MATLAB script**, and **1 Simulink `.slx` model** were audited.

### 2. Data Quality Issues
1. **Incompatible legacy schema:** `data/matched_rf_fso_scenarios_for_ml.csv` lacks `cloud_attenuation_db` and uses a constant `FSO_Nominal_SNR_dB = 10` and `RF_SNR_dB` in `[0, 15]`, making it incompatible with the 4-feature model.
2. **Unnamed index columns:** `results/strategy_test_predictions.csv` and `results/strategy_ml_test_report.csv` serialize pandas indices as `Unnamed: 0`.
3. **Numerical BER underflow:** `link_selection_simulation.csv` has 258 `fso_theoretical_ber == 0.0` and 256 `selected_theoretical_ber == 0.0` entries due to IEEE-754 underflow (mitigated by `*_log10_ber` columns).
4. **Earlier V1 expanded ERA5 attempt vs. current V2 status:** The `PermissionError` entries on `2024-01` and `2024-02` in `data/weather/expanded/raw/retrieval_manifest.json` reflect an earlier ingestion attempt, not current V2 status. Currently, January–August 2024 (5,856 continuous hourly records, zero missing values) are validated in V2, September 2024 remains queued/accepted on CDS (not completed), and October 2024–December 2025 remain unavailable; the June 2025 pilot (168 hours) remains separate.
5. **Missing MATLAB export:** `matlab/step1_bpsk_baseline.m` specifies `results/bpsk_baseline_validation.csv`, which is not present in `results/`.
6. **Sample size & label circularity:** Synthetic ML labels are rule-generated (`100%` rule-based accuracy), and the ERA5 pilot covers only 7 days (168 hours; 29 test hours).

### 3. Datasets That Can Directly Power the Application
- `results/rf_fso_random_forest.joblib` — Backend `/api/predict` inference.
- `results/final_satcom_results_summary.csv` & `results/strategy_comparison.csv` — Frontend evaluation/benchmark tables (with clear separation between 80:20 held-out 98.05% and matched-scenario 97.41%).
- `data/weather/processed/bengaluru_era5_hourly.csv` & `bengaluru_era5_cloud_attenuation_1550nm.csv` — Direct 168-hour Bengaluru weather & model-derived 1550 nm attenuation playback/scenario feed.
- `data/weather/forecast_experiment/forecast_predictions.csv` & `link_selection_simulation.csv` — Direct pilot forecast vs. persistence and proactive switching comparison views.

### 4. Datasets That Need Preprocessing
- `data/matched_rf_fso_scenarios_for_ml.csv` — Do not use directly with the 4-feature model; superseded by `matched_ml_scenarios.csv`.
- `results/strategy_test_predictions.csv` & `results/strategy_ml_test_report.csv` — Rename `Unnamed: 0` if ingested by an API/UI.
- `config/era5_bengaluru_expanded.json` — Requires valid CDS credentials and successful download/processing before any multi-year dataset exists.

### 5. Recommended Unified Data Schema
For platform integration (combining weather/channel state, model inference, and link evaluation):
- **Core Channel & Inference Record:** `timestamp_utc` (ISO-8601 UTC, nullable for static synthetic scenarios), `dataset_source` (`synthetic_original` | `synthetic_matched` | `era5_pilot_derived`), `rf_snr_db` (`float64`, dB), `fso_snr_db` (`float64`, dB), `atmospheric_loss_db` (`float64`, dB), `cloud_attenuation_db` (`float64`, dB), `fso_effective_snr_db` (`float64`, dB), `elevation_deg` (`float64`, deg, nullable), `selected_link` (`RF` | `FSO`), `predicted_link` (`RF` | `FSO`), `theoretical_log10_ber` (`float64`).

### 6. Safe Next Implementation Phase
- **Phase 2 — Read-Only Backend Dataset & Telemetry Endpoints:** Expose the audited pilot weather (`bengaluru_era5_hourly.csv`), model-derived 1550 nm attenuation (`bengaluru_era5_cloud_attenuation_1550nm.csv`), and separated benchmark metrics (`98.05%` held-out vs. `97.41%` matched) through read-only FastAPI endpoints with explicit provenance/limitation metadata, without modifying existing trained models or regenerating datasets.
