"""ITU-R P.676-13 Annex 2 approximate instantaneous gaseous attenuation model.

Reference:
  Recommendation ITU-R P.676-13 (08/2022), Annex 2: Approximate estimation of
  gaseous attenuation in the frequency range 1-350 GHz (this module restricts
  support to 1-54 GHz below the 60 GHz oxygen absorption band).

Surface water-vapour density derivation:
  Recommendation ITU-R P.453-14:
    e_s(t) = 6.1121 * exp(17.502 * t / (t + 240.97))   [hPa, over liquid water]
    e      = (RH / 100) * e_s(t)                       [hPa]
    rho    = 216.7 * e / (t + 273.15)                  [g/m^3]

Important distinctions & limitations:
- Uses Annex 2 approximate analytical formulas, NOT Annex 1 line-by-line
  spectroscopic integration over vertical atmospheric profiles.
- Uses surface meteorological variables (T, P, RH); never treats ERA5
  total-column water vapour (kg/m^2) as surface water-vapour density (g/m^3).
- Missing temperature, pressure, or relative humidity returns None (never 0).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

METHOD_NAME = "ITU-R P.676-13 Annex 2 (Approximate Slant-Path Method, 1-54 GHz)"
MIN_FREQ_GHZ = 1.0
MAX_FREQ_GHZ = 54.0
MIN_ELEVATION_DEG = 5.0
MAX_ELEVATION_DEG = 90.0


@dataclass(frozen=True)
class GaseousAttenuationResult:
    method: str
    is_approximate: bool
    frequency_ghz: float
    elevation_deg: float
    temperature_c: float
    pressure_hpa: float
    relative_humidity_pct: float
    water_vapour_density_g_m3: float
    specific_oxygen_db_km: float
    specific_water_vapour_db_km: float
    oxygen_attenuation_db: float
    water_vapour_attenuation_db: float
    total_gaseous_attenuation_db: float


def _phi(rp: float, rt: float, a: float, b: float, c: float, d: float) -> float:
    return (rp ** a) * (rt ** b) * math.exp(c * (1.0 - rp) + d * (1.0 - rt))


def derive_water_vapour_density_g_m3(
    temperature_c: float,
    relative_humidity_pct: float,
) -> tuple[float, float]:
    """Derive partial vapour pressure (hPa) and density (g/m^3) via ITU-R P.453-14."""
    if not math.isfinite(temperature_c) or temperature_c < -80.0 or temperature_c > 60.0:
        raise ValueError("temperature_c must be in [-80, 60] degC.")
    if not math.isfinite(relative_humidity_pct) or relative_humidity_pct < 0.0 or relative_humidity_pct > 100.0:
        raise ValueError("relative_humidity_pct must be in [0, 100] %.")

    e_sat_hpa = 6.1121 * math.exp((17.502 * temperature_c) / (temperature_c + 240.97))
    e_hpa = (relative_humidity_pct / 100.0) * e_sat_hpa
    rho_g_m3 = (216.7 * e_hpa) / (temperature_c + 273.15)
    return e_hpa, rho_g_m3


def compute_gaseous_attenuation_p676(
    frequency_ghz: float,
    elevation_deg: float,
    temperature_c: float | None,
    surface_pressure_pa: float | None,
    relative_humidity_pct: float | None,
) -> GaseousAttenuationResult | None:
    """Compute approximate instantaneous gaseous attenuation (O2 + H2O) per ITU-R P.676-13 Annex 2.

    Returns None if any required meteorological input is missing.
    Raises ValueError for unsupported frequency or elevation angle.
    """
    if not math.isfinite(frequency_ghz) or frequency_ghz < MIN_FREQ_GHZ or frequency_ghz > MAX_FREQ_GHZ:
        raise ValueError(
            f"frequency_ghz must be in [{MIN_FREQ_GHZ}, {MAX_FREQ_GHZ}] GHz for this Annex 2 implementation."
        )
    if not math.isfinite(elevation_deg) or elevation_deg < MIN_ELEVATION_DEG or elevation_deg > MAX_ELEVATION_DEG:
        raise ValueError(
            f"elevation_deg must be in [{MIN_ELEVATION_DEG}, {MAX_ELEVATION_DEG}] degrees."
        )

    if temperature_c is None or surface_pressure_pa is None or relative_humidity_pct is None:
        return None

    if not math.isfinite(surface_pressure_pa) or surface_pressure_pa <= 0.0:
        raise ValueError("surface_pressure_pa must be a positive finite number.")

    pressure_hpa = surface_pressure_pa / 100.0
    _, rho = derive_water_vapour_density_g_m3(temperature_c, relative_humidity_pct)

    rp = pressure_hpa / 1013.25
    rt = 288.0 / (temperature_c + 273.15)
    f = frequency_ghz

    # Specific oxygen attenuation gamma_o (dB/km) for f <= 54 GHz (P.676-13 Annex 2 Eq. 22a)
    xi1 = _phi(rp, rt, 0.0717, -1.8132, 0.0156, -1.6515)
    xi2 = _phi(rp, rt, 0.5146, -4.6368, -0.1921, -5.7416)
    xi3 = _phi(rp, rt, 0.3414, -6.5851, 0.2130, -8.5854)

    gamma_o = (
        (7.2 * (rt ** 2.8)) / (f ** 2 + 0.34 * (rp ** 2) * (rt ** 1.6))
        + (0.62 * xi3) / (((54.0 - f) ** (1.16 * xi1)) + 0.83 * xi2)
    ) * (f ** 2) * (rp ** 2) * 1e-3

    # Specific water-vapour attenuation gamma_w (dB/km) (P.676-13 Annex 2 Eq. 23)
    eta1 = 0.955 * rp * (rt ** 0.68) + 0.006 * rho
    eta2 = 0.735 * rp * (rt ** 0.5) + 0.0353 * (rt ** 4) * rho

    def _g(f_val: float, f_i: float) -> float:
        return 1.0 + ((f_val - f_i) / (f_val + f_i)) ** 2

    term_22 = (3.98 * eta1 * math.exp(2.23 * (1.0 - rt))) / ((f - 22.235) ** 2 + 9.42 * (eta1 ** 2)) * _g(f, 22.235)
    term_183 = (11.96 * eta1 * math.exp(0.7 * (1.0 - rt))) / ((f - 183.31) ** 2 + 11.14 * (eta1 ** 2))
    term_325 = (0.081 * eta1 * math.exp(6.44 * (1.0 - rt))) / ((f - 325.153) ** 2 + 28.13 * (eta1 ** 2))
    term_380 = (3.66 * eta1 * math.exp(1.6 * (1.0 - rt))) / ((f - 380.0) ** 2 + 9.6 * (eta1 ** 2))
    term_cont = 0.050 * eta2 * (rt ** 1.5)

    gamma_w = (term_22 + term_183 + term_325 + term_380 + term_cont) * (f ** 2) * (rt ** 2.5) * rho * 1e-4

    # Equivalent heights (km) per P.676-13 Annex 2
    t1 = (4.64 / (1.0 + 0.066 * (rp ** -2.3))) * math.exp(-(((f - 59.7) / (2.87 + 12.4 * math.exp(-7.9 * rp))) ** 2))
    t2 = (0.14 * math.exp(2.12 * rp)) / ((f - 118.75) ** 2 + 0.031 * math.exp(2.2 * rp))
    t3 = (0.0114 / (1.0 + 0.14 * (rp ** -2.6))) * f * ((-0.0247 + 0.0001 * f + 1.61e-6 * (f ** 2)) / (1.0 - 0.0169 * f + 4.1e-5 * (f ** 2) + 3.2e-7 * (f ** 3)))
    ho = (6.1 / (1.0 + 0.17 * (rp ** -1.1))) * (1.0 + t1 + t2 + t3)
    ho = min(ho, 10.7 * (rp ** 0.3)) if f < 70.0 else ho

    sigma_w = 1.013 / (1.0 + math.exp(-8.6 * (rp - 0.57)))
    hw = 1.66 * (1.0 + (1.39 * sigma_w) / ((f - 22.235) ** 2 + 2.56 * sigma_w) + (3.37 * sigma_w) / ((f - 183.31) ** 2 + 4.69 * sigma_w))

    sin_el = math.sin(math.radians(elevation_deg))
    a_o = (gamma_o * ho) / sin_el
    a_w = (gamma_w * hw) / sin_el
    a_total = a_o + a_w

    return GaseousAttenuationResult(
        method=METHOD_NAME,
        is_approximate=True,
        frequency_ghz=round(f, 4),
        elevation_deg=round(elevation_deg, 2),
        temperature_c=round(temperature_c, 3),
        pressure_hpa=round(pressure_hpa, 3),
        relative_humidity_pct=round(relative_humidity_pct, 2),
        water_vapour_density_g_m3=round(rho, 4),
        specific_oxygen_db_km=round(gamma_o, 6),
        specific_water_vapour_db_km=round(gamma_w, 6),
        oxygen_attenuation_db=round(a_o, 4),
        water_vapour_attenuation_db=round(a_w, 4),
        total_gaseous_attenuation_db=round(a_total, 4),
    )
