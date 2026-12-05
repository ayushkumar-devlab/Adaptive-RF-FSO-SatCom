"""ITU-R P.838-3 specific rain attenuation model for RF satellite links.

Separated strictly from optical attenuation.
Equations:
  gamma_R = k * (R ** alpha)                     [dB/km]  (ITU-R P.838-3)
  L_s = max(0, (h_R - h_s) / sin(elevation))     [km]     (slant path below rain height)
  A_rain = gamma_R * L_s                         [dB]

Required inputs:
- rain_rate_mm_h (R >= 0, mm/h)
- frequency_ghz (1..50 GHz; tabulated ITU-R P.838-3 coefficients interpolated in log-freq)
- elevation_deg (5..90 deg)
- polarization ('H', 'V', or 'C' circular)
- latitude_deg (used for approximate 0-deg isotherm / rain height h_R per ITU-R P.839-4)

Limitations:
- Hourly reanalysis precipitation (mm/h) smooths convective peak rain rates.
- Uses simplified slant path L_s without ITU-R P.618 horizontal path reduction factor.
- Never invents RF attenuation when rain_rate_mm_h is None.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

# ITU-R P.838-3 Table 1 coefficients: freq_ghz -> (kH, alphaH, kV, alphaV)
_P838_COEFFICIENTS: list[tuple[float, float, float, float, float]] = [
    (1.0, 0.0000259, 0.9691, 0.0000308, 0.8592),
    (2.0, 0.0000847, 1.0664, 0.0000998, 0.9490),
    (4.0, 0.0001071, 1.6009, 0.0002461, 1.2476),
    (6.0, 0.0007056, 1.5900, 0.0004878, 1.5728),
    (8.0, 0.004115, 1.3905, 0.003450, 1.3797),
    (10.0, 0.01217, 1.2571, 0.01129, 1.2156),
    (12.0, 0.02386, 1.1825, 0.02455, 1.1216),
    (14.0, 0.0375, 1.132, 0.0398, 1.077),
    (15.0, 0.04481, 1.1233, 0.05008, 1.0440),
    (20.0, 0.09164, 1.0568, 0.09611, 0.9847),
    (25.0, 0.1571, 0.9991, 0.1533, 0.9491),
    (30.0, 0.2403, 0.9485, 0.2291, 0.9129),
    (35.0, 0.3374, 0.9047, 0.3224, 0.8761),
    (40.0, 0.4431, 0.8673, 0.4274, 0.8421),
    (50.0, 0.6600, 0.8084, 0.6472, 0.7871),
]


@dataclass(frozen=True)
class RfRainAttenuationResult:
    attenuation_db: float
    specific_attenuation_db_km: float
    slant_path_km: float
    rain_height_km: float
    k: float
    alpha: float


def _interpolate_p838(
    frequency_ghz: float,
    elevation_deg: float,
    polarization: Literal["H", "V", "C"],
) -> tuple[float, float]:
    """Interpolate k and alpha from ITU-R P.838-3 table (log-log for k, linear-log for alpha)."""
    if frequency_ghz < 1.0 or frequency_ghz > 50.0:
        raise ValueError("frequency_ghz must be between 1.0 and 50.0 GHz.")

    table = _P838_COEFFICIENTS
    idx = 0
    while idx < len(table) - 2 and table[idx + 1][0] < frequency_ghz:
        idx += 1

    f1, kH1, aH1, kV1, aV1 = table[idx]
    f2, kH2, aH2, kV2, aV2 = table[idx + 1]
    if f1 == frequency_ghz:
        kH, aH, kV, aV = kH1, aH1, kV1, aV1
    elif f2 == frequency_ghz:
        kH, aH, kV, aV = kH2, aH2, kV2, aV2
    else:
        t = (math.log10(frequency_ghz) - math.log10(f1)) / (math.log10(f2) - math.log10(f1))
        kH = 10.0 ** (math.log10(kH1) + t * (math.log10(kH2) - math.log10(kH1)))
        kV = 10.0 ** (math.log10(kV1) + t * (math.log10(kV2) - math.log10(kV1)))
        aH = aH1 + t * (aH2 - aH1)
        aV = aV1 + t * (aV2 - aV1)

    if polarization == "H":
        return kH, aH
    if polarization == "V":
        return kV, aV

    # Circular / general polarization per ITU-R P.838-3 Eq. (4)-(5) with tau=45 deg
    theta = math.radians(elevation_deg)
    cos2_theta = math.cos(theta) ** 2
    # For tau = 45 deg, cos(2*tau) = 0, so k = (kH + kV)/2 and alpha = (kH*aH + kV*aV)/(2*k)
    _ = cos2_theta
    k = 0.5 * (kH + kV)
    alpha = (kH * aH + kV * aV) / (2.0 * k)
    return k, alpha


def estimate_rain_height_km(latitude_deg: float) -> float:
    """Approximate ITU-R P.839-4 mean rain height h_R = h_0 + 0.36 km."""
    abs_lat = abs(latitude_deg)
    if abs_lat <= 23.0:
        h0 = 5.0
    else:
        h0 = max(0.5, 5.0 - 0.075 * (abs_lat - 23.0))
    return round(h0 + 0.36, 3)


def compute_rf_rain_attenuation(
    rain_rate_mm_h: float | None,
    frequency_ghz: float,
    elevation_deg: float,
    latitude_deg: float = 12.97,
    station_altitude_km: float = 0.92,
    polarization: Literal["H", "V", "C"] = "C",
) -> RfRainAttenuationResult | None:
    """Compute ITU-R P.838-3 rain attenuation (dB), or None if rain_rate_mm_h is missing."""
    if rain_rate_mm_h is None:
        return None
    if not math.isfinite(rain_rate_mm_h) or rain_rate_mm_h < 0.0:
        raise ValueError("rain_rate_mm_h must be a finite non-negative number.")
    if not math.isfinite(elevation_deg) or elevation_deg < 5.0 or elevation_deg > 90.0:
        raise ValueError("elevation_deg must be in [5, 90] degrees.")

    k, alpha = _interpolate_p838(frequency_ghz, elevation_deg, polarization)
    gamma_r = k * (rain_rate_mm_h ** alpha)
    h_r = estimate_rain_height_km(latitude_deg)
    slant_km = max(0.0, (h_r - station_altitude_km) / math.sin(math.radians(elevation_deg)))
    atten_db = gamma_r * slant_km

    return RfRainAttenuationResult(
        attenuation_db=round(atten_db, 4),
        specific_attenuation_db_km=round(gamma_r, 6),
        slant_path_km=round(slant_km, 4),
        rain_height_km=h_r,
        k=round(k, 6),
        alpha=round(alpha, 4),
    )
