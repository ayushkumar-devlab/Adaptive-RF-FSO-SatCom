# Optical Cloud Attenuation Sensitivity Results (`V2/docs/OPTICAL_SENSITIVITY_RESULTS.md`)

## 1. Investigation of Previous Command Failure

During Milestone 4.1, the initial sensitivity command exited with code `1` due to PowerShell parsing unescaped pipe characters (`|`) inside a double-quoted `python -c "..."` string (`Expressions are only allowed as the first element of a pipeline`), before Python executed. The immediately following command (without `|`) exited with code `0` and evaluated all 20 combinations.

---

## 2. Equations, Constants, and Units

Implemented in `V2/backend/app/propagation/optical.py` (`compute_liquid_cloud_attenuation`, `run_optical_sensitivity_experiment`):

- **Wavelength:** $\lambda = 1550\text{ nm}$
- **Extinction efficiency:** $Q_{\text{ext}} = 2.0$ (geometric-optics limit for $r_{\text{eff}} \gg \lambda$)
- **Liquid water density:** $\rho_{\text{water}} = 1000.0\text{ kg/m}^3$
- **Optical depth:**
  $$\tau_{\text{cloud}} = \frac{3\,Q_{\text{ext}}\,\text{LWP}}{4\,\rho_{\text{water}}\,r_{\text{eff}}}$$
  where $\text{LWP}$ is in $\text{kg/m}^2$ and $r_{\text{eff}}$ is in $\text{m}$.
- **Beer–Lambert dB conversion:**
  $$A_{\text{vertical}}\text{ (dB)} = \frac{10}{\ln(10)}\,\tau_{\text{cloud}} \approx 4.3429448\,\tau_{\text{cloud}}$$
- **Slant-path scaling:**
  $$A_{\text{slant}}\text{ (dB)} = \frac{A_{\text{vertical}}}{\sin(\theta)}$$
  for elevation $\theta \in (0^\circ, 90^\circ]$.

---

## 3. Complete 20-Combination Sensitivity Matrix ($\theta = 90^\circ$)

| LWP ($\text{kg/m}^2$) | $r_{\text{eff}}$ ($\mu\text{m}$) | $\tau_{\text{cloud}}$ | $A_{\text{vertical}}$ (dB) | Multiple-Scattering Warning ($\tau > 5$) |
|---:|---:|---:|---:|---|
| 0.001 | 5.0 | 0.300000 | 1.3029 | No |
| 0.001 | 10.0 | 0.150000 | 0.6514 | No |
| 0.001 | 15.0 | 0.100000 | 0.4343 | No |
| 0.001 | 20.0 | 0.075000 | 0.3257 | No |
| 0.010 | 5.0 | 3.000000 | 13.0288 | No |
| 0.010 | 10.0 | 1.500000 | 6.5144 | No |
| 0.010 | 15.0 | 1.000000 | 4.3429 | No |
| 0.010 | 20.0 | 0.750000 | 3.2572 | No |
| 0.050 | 5.0 | 15.000000 | 65.1442 | **Yes** |
| 0.050 | 10.0 | 7.500000 | 32.5721 | **Yes** |
| 0.050 | 15.0 | 5.000000 | 21.7147 | No (`tau == 5.0`, boundary) |
| 0.050 | 20.0 | 3.750000 | 16.2860 | No |
| 0.100 | 5.0 | 30.000000 | 130.2883 | **Yes** |
| 0.100 | 10.0 | 15.000000 | 65.1442 | **Yes** |
| 0.100 | 15.0 | 10.000000 | 43.4294 | **Yes** |
| 0.100 | 20.0 | 7.500000 | 32.5721 | **Yes** |
| 0.250 | 5.0 | 75.000000 | 325.7209 | **Yes** |
| 0.250 | 10.0 | 37.500000 | 162.8604 | **Yes** |
| 0.250 | 15.0 | 25.000000 | 108.5736 | **Yes** |
| 0.250 | 20.0 | 18.750000 | 81.4302 | **Yes** |

---

## 4. Mathematical Output vs. Physical Validity

- **No arbitrary capping:** Attenuation is never capped; the table above reports the exact Beer–Lambert mathematical output.
- **Multiple-scattering warning ($\tau > 5$):** When $\tau_{\text{cloud}} > 5$, single-scattering Beer–Lambert attenuation can overestimate optical link loss because multiple forward-scattered photons remain within the receiver field of view. This flag is a **validity warning**, not a validated physical correction factor.
- **Excluded physics:** Ice-cloud extinction, aerosols, fog, rain, atmospheric turbulence scintillation, and pointing jitter are not modelled here.

---

## 5. Exact Reproduction Command

Run from `D:\SATCom_Project`:

```powershell
.\.venv\Scripts\python.exe -c "import sys; sys.path.insert(0, 'V2/backend'); from app.propagation.optical import run_optical_sensitivity_experiment; [print(r) for r in run_optical_sensitivity_experiment()]"
```
