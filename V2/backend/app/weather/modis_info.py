"""Documented NASA MODIS cloud product assessment for TARVYOM V2."""

from app.schemas import DataProvenance
from app.weather.schemas import WeatherSourceId, WeatherSourceInfo


def get_all_weather_sources() -> list[WeatherSourceInfo]:
    """Return metadata for connected and assessed weather sources."""
    return [
        WeatherSourceInfo(
            id=WeatherSourceId.NASA_POWER,
            name="NASA POWER Hourly Meteorology",
            provenance=DataProvenance.REANALYSIS,
            status="connected_live",
            temporal_resolution="Hourly (UTC)",
            spatial_resolution="0.5 deg x 0.625 deg (MERRA-2 / GEOS-IT)",
            available_variables=[
                "T2M (degC)",
                "RH2M (%)",
                "PRECTOTCORR (mm/h)",
                "WS10M (m/s)",
                "PS (Pa)",
                "ALLSKY_SFC_SW_DWN (W/m^2)",
            ],
            access_requirements="Public REST API; no API key required.",
            limitations=[
                "Reanalysis-derived grid values, not point weather-station measurements.",
                "Does not provide cloud liquid water path (LWP) for optical cloud-depth modelling.",
            ],
        ),
        WeatherSourceInfo(
            id=WeatherSourceId.ERA5_PILOT,
            name="ERA5 Reanalysis Pilot (Bengaluru)",
            provenance=DataProvenance.REANALYSIS,
            status="local_pilot_only",
            temporal_resolution="Hourly (UTC), 2025-06-01 to 2025-06-07 (168 hours)",
            spatial_resolution="0.25 deg x 0.25 deg (nearest point 13.0N, 77.5E)",
            available_variables=[
                "total_cloud_cover (fraction)",
                "total_column_cloud_liquid_water (kg/m^2)",
                "total_column_cloud_ice_water (kg/m^2)",
                "total_precipitation (mm/h)",
                "total_column_water_vapour (kg/m^2)",
                "2m_temperature (degC)",
                "relative_humidity (%)",
                "surface_pressure (Pa)",
            ],
            access_requirements="Local pilot CSV present; full CDS archive requires Copernicus CDS token.",
            limitations=[
                "Only 7 days (168 hours) for Bengaluru are locally available; expanded 2024-2025 ERA5 is not downloaded.",
                "Grid-mean LWP is not a direct measurement of narrow-beam optical attenuation.",
            ],
        ),
        WeatherSourceInfo(
            id="nasa_modis",
            name="NASA MODIS Cloud Products (MOD06_L2 / MYD06_L2 / MOD35_L2)",
            provenance=DataProvenance.SATELLITE_DERIVED,
            status="assessed_not_connected",
            temporal_resolution="1-2 daytime overpasses per day (Terra/Aqua sun-synchronous)",
            spatial_resolution="1 km (cloud mask, optical thickness, effective radius, phase) / 5 km (cloud fraction)",
            available_variables=[
                "Cloud_Mask_1km (MOD35_L2)",
                "Cloud_Fraction (MOD06_L2)",
                "Cloud_Optical_Thickness (MOD06_L2)",
                "Cloud_Effective_Radius (MOD06_L2)",
                "Cloud_Phase_Optical_Properties (MOD06_L2)",
            ],
            access_requirements="Requires NASA Earthdata Login bearer token and LAADS DAAC / OPeNDAP HDF-EOS4 retrieval.",
            limitations=[
                "Not continuous hourly data (only 1-2 swaths/day per satellite).",
                "Optical thickness and effective radius retrievals require solar illumination (daytime only).",
                "Assessed for future Satellite-derived integration; not a blocking dependency for Milestone 4.",
            ],
        ),
    ]
