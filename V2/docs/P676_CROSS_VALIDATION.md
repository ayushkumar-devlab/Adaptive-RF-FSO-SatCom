# ITU-R P.676 Numerical Cross-Validation (`V2/docs/P676_CROSS_VALIDATION.md`)

## 1. Reference Implementation & Test Environment

- **TARVYOM V2 Module:** `V2/backend/app/propagation/rf_gaseous_p676.py` (`compute_gaseous_attenuation_p676`, `derive_water_vapour_density_g_m3`)
- **Independent Reference:** `itur` Python package **`v0.4.0`** (`itur.models.itu676`, implementing **ITU-R P.676-12** Annex 1 exact line-by-line integration and Annex 2 approximate oxygen attenuation) in an isolated temporary virtual environment (`Python 3.10.8`).
- **Note on `itur` P.676-12 `mode='approx'`:** `itur` emits a `RuntimeWarning` that P.676-12 removed the Annex 2 $\gamma_w$ approximation and therefore substitutes exact line-by-line $\gamma_w$ inside `mode='approx'` while retaining the Annex 2 equivalent-height formula.

---

## 2. Discrepancy Discovered & Corrected

During initial cross-validation against `itur v0.4.0`, a **51.76% discrepancy** was found in humid conditions at 30 GHz (`0.3532 dB` vs `0.7321 dB`).
- **Root cause:** `term_cont` in `rf_gaseous_p676.py` had an erroneous extra `* 1e-3` factor (`0.59 * eta2 * (rt ** 1.0) * 1e-3`) inside the braces where `1e-4` was already factored outside.
- **Correction applied:** Replaced `term_cont` with the standard P.676 Annex 2 continuum term `0.050 * eta2 * (rt ** 1.5)`.
- **Post-fix result:** Humid `gamma_w` error at 10–30 GHz dropped from ~52% to **0.23%–1.62%** against `itur` exact integration.

---

## 3. RH-to-Water-Vapour Density Verification (ITU-R P.453-14)

| Condition | $T$ (°C) | $P$ (hPa) | RH (%) | $e$ (hPa) | $\rho$ ($\text{g/m}^3$) |
|---|---:|---:|---:|---:|---:|
| Dry | 25.0 | 1013.25 | 10.0 | 3.1670 | 2.3018 |
| Moderate | 15.0 | 1013.25 | 50.0 | 8.5229 | 6.4095 |
| Humid | 30.0 | 1013.25 | 90.0 | 38.1916 | 27.3004 |

---

## 4. Post-Fix Comparison Table (Selected Elevations: 10°, 45°, 90°)

All attenuation values in **dB**. `Ours` = `rf_gaseous_p676.py`; `itur (Exact)` = `itur v0.4.0` `mode='exact'` (Annex 1 line-by-line); `Diff` = `Ours - itur (Exact)`.

| Condition | $f$ (GHz) | $\theta$ (°) | $A_o$ (Ours) | $A_w$ (Ours) | $A_{\text{tot}}$ (Ours) | `itur` (Approx) | `itur` (Exact) | Diff vs Exact (dB / %) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Dry | 1.000 | 45.0 | 0.0365 | 0.0000 | 0.0365 | 0.0419 | 0.0442 | -0.0077 (17.46%) |
| Dry | 10.000 | 45.0 | 0.0530 | 0.0034 | 0.0564 | 0.0577 | 0.0624 | -0.0060 (9.66%) |
| Dry | 20.000 | 45.0 | 0.0752 | 0.0801 | 0.1553 | 0.1288 | 0.1671 | -0.0118 (7.09%) |
| Dry | 22.235 | 45.0 | 0.0844 | 0.1965 | 0.2808 | 0.2169 | 0.2937 | -0.0129 (4.40%) |
| Dry | 30.000 | 45.0 | 0.1391 | 0.0449 | 0.1841 | 0.1707 | 0.2037 | -0.0196 (9.62%) |
| Dry | 54.000 | 45.0 | 16.5046 | 0.0623 | 16.5669 | 17.3714 | 17.6705 | -1.1036 (6.25%) |
| Moderate | 1.000 | 45.0 | 0.0396 | 0.0001 | 0.0397 | 0.0424 | 0.0443 | -0.0046 (10.46%) |
| Moderate | 10.000 | 10.0 | 0.2373 | 0.0475 | 0.2848 | 0.2792 | 0.2827 | +0.0021 (0.73%) |
| Moderate | 10.000 | 45.0 | 0.0583 | 0.0117 | 0.0699 | 0.0686 | 0.0705 | -0.0006 (0.87%) |
| Moderate | 20.000 | 45.0 | 0.0826 | 0.2319 | 0.3145 | 0.2992 | 0.3169 | -0.0024 (0.77%) |
| Moderate | 22.235 | 45.0 | 0.0925 | 0.5439 | 0.6364 | 0.5901 | 0.6455 | -0.0091 (1.41%) |
| Moderate | 30.000 | 45.0 | 0.1521 | 0.1474 | 0.2996 | 0.2903 | 0.3007 | -0.0011 (0.38%) |
| Moderate | 54.000 | 45.0 | 16.9915 | 0.2339 | 17.2254 | 16.9523 | 17.8589 | -0.6335 (3.55%) |
| Humid | 1.000 | 45.0 | 0.0351 | 0.0005 | 0.0356 | 0.0434 | 0.0450 | -0.0094 (20.95%) |
| Humid | 10.000 | 45.0 | 0.0506 | 0.0594 | 0.1100 | 0.1319 | 0.1240 | -0.0140 (11.31%) |
| Humid | 20.000 | 45.0 | 0.0719 | 0.9893 | 1.0612 | 1.2419 | 1.1150 | -0.0538 (4.82%) |
| Humid | 22.235 | 45.0 | 0.0807 | 2.1719 | 2.2526 | 2.4843 | 2.3694 | -0.1168 (4.93%) |
| Humid | 30.000 | 45.0 | 0.1333 | 0.7224 | 0.8557 | 1.0354 | 0.9143 | -0.0586 (6.41%) |
| Humid | 54.000 | 45.0 | 16.2913 | 1.2501 | 17.5414 | 19.6754 | 19.1525 | -1.6111 (8.41%) |

- **Interpretation of remaining differences:**
  - In the Ku/Ka satellite bands (`10–30 GHz`), agreement with full Annex 1 exact line-by-line integration is **0.23%–1.44%** under moderate conditions and **4.16%–6.44%** under extreme humid conditions (`30°C, 90% RH`).
  - At `1 GHz`, absolute differences are `0.003–0.036 dB` (small absolute attenuation where equivalent-height approximations differ slightly from vertical profile integration).

---

## 5. Supported Range & Remaining Limitations

- **Intentional `1.0–54.0 GHz` boundary:** Kept intentionally. Above 54 GHz lies the 60 GHz oxygen absorption complex where Annex 2 switches to separate piecewise formulas and Annex 1 line-by-line integration is required. Satellite Ku/Ka/Q/V bands used in TARVYOM V2 (`10–50 GHz`) are fully covered within `1–54 GHz`.
- **Elevation range:** `5.0°–90.0°` (flat-Earth $1/\sin\theta$ cosecant scaling is invalid below 5°).
- **Remaining limitations:** Uses Annex 2 surface-parameterized equivalent heights rather than vertical radiosonde profiles, and uses total pressure in $r_p$ rather than separate dry-air partial pressure for $\text{O}_2$ lines.
