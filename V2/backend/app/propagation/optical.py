"""First-order 1550 nm liquid-cloud optical attenuation model.

Equations:
  tau_cloud = (3 * Q_ext * LWP) / (4 * rho_water * r_eff)
  A_vertical_dB = (10 / ln(10)) * tau_cloud   [~ 4.342945 * tau_cloud]
  A_slant_dB = A_vertical_dB / sin(elevation_rad)

Explicit limitations:
- Modelled from grid-mean liquid water path (LWP), NOT measured optical attenuation.
- Assumes plane-parallel, horizontally uniform liquid-water cloud layer.
- Geometric-optics limit (Q_ext = 2.0) assumes r_eff >> lambda (1.55 um).
- Single-scattering Beer-Lambert attenuation overestimates loss in optically thick
  clouds (tau_cloud > 5) where multiple forward scattering becomes significant.
- Does NOT include ice-cloud extinction, aerosols, fog, rain, turbulence, or pointing losses.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

WAVELENGTH_NM = 1550
Q_EXT = 2.0
WATER_DENSITY_KG_M3 = 1000.0
EFFECTIVE_DROPLET_RADIUS_M = 10e-6
DB_PER_NEPER = 10.0 / math.log(10.0)


@dataclass(frozen=True)
class OpticalCloudResult:
    optical_depth: float
    vertical_attenuation_db: float
    slant_attenuation_db: float
    multiple_scattering_regime: bool


def compute_liquid_cloud_attenuation(
    lwp_kg_m2: float,
    elevation_deg: float,
    effective_radius_m: float = EFFECTIVE_DROPLET_RADIUS_M,
) -> OpticalCloudResult:
    """Compute first-order 1550 nm liquid-cloud optical depth and slant attenuation (dB)."""
    if not math.isfinite(lwp_kg_m2) or lwp_kg_m2 < 0.0:
        raise ValueError("lwp_kg_m2 must be a finite non-negative number.")
    if not math.isfinite(elevation_deg) or elevation_deg <= 0.0 or elevation_deg > 90.0:
        raise ValueError("elevation_deg must be in (0, 90].")
    if not math.isfinite(effective_radius_m) or effective_radius_m <= 0.0:
        raise ValueError("effective_radius_m must be positive.")

    tau = (3.0 * Q_EXT * lwp_kg_m2) / (4.0 * WATER_DENSITY_KG_M3 * effective_radius_m)
    vertical_db = DB_PER_NEPER * tau
    slant_db = vertical_db / math.sin(math.radians(elevation_deg))
    return OpticalCloudResult(
        optical_depth=round(tau, 6),
        vertical_attenuation_db=round(vertical_db, 4),
        slant_attenuation_db=round(slant_db, 4),
        multiple_scattering_regime=tau > 5.0,
    )


def run_optical_sensitivity_experiment(
    lwp_values_kg_m2: tuple[float, ...] = (0.001, 0.01, 0.05, 0.10, 0.25),
    radii_um: tuple[float, ...] = (5.0, 10.0, 15.0, 20.0),
    elevation_deg: float = 90.0,
) -> list[dict[str, float | bool]]:
    """Evaluate sensitivity of tau_cloud and attenuation across droplet radii and LWP."""
    rows: list[dict[str, float | bool]] = []
    for lwp in lwp_values_kg_m2:
        for r_um in radii_um:
            res = compute_liquid_cloud_attenuation(
                lwp_kg_m2=lwp,
                elevation_deg=elevation_deg,
                effective_radius_m=r_um * 1e-6,
            )
            rows.append(
                {
                    "lwp_kg_m2": lwp,
                    "effective_radius_um": r_um,
                    "elevation_deg": elevation_deg,
                    "optical_depth": res.optical_depth,
                    "slant_attenuation_db": res.slant_attenuation_db,
                    "multiple_scattering_regime": res.multiple_scattering_regime,
                }
            )
    return rows
