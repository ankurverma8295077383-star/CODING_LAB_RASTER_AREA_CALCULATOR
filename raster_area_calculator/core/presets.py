"""Satellite resolution presets and area unit conversion definitions."""

from dataclasses import dataclass
from typing import Dict, List


@dataclass(frozen=True)
class SatellitePreset:
    """Represents a satellite sensor preset with default pixel dimensions in meters."""

    key: str
    label: str
    pixel_width_m: float
    pixel_height_m: float
    description: str

    @property
    def pixel_area_m2(self) -> float:
        """Return single pixel area in square meters."""
        return self.pixel_width_m * self.pixel_height_m


@dataclass(frozen=True)
class AreaUnit:
    """Represents an area unit and its divisor relative to square meters."""

    key: str
    label: str
    short_label: str
    m2_divisor: float
    decimals: int = 4

    def from_m2(self, area_m2: float) -> float:
        """Convert area in square meters to this unit."""
        return area_m2 / self.m2_divisor


SATELLITE_PRESETS: List[SatellitePreset] = [
    SatellitePreset(
        key="landsat_30m",
        label="Landsat 4/5/7/8/9 (30m × 30m)",
        pixel_width_m=30.0,
        pixel_height_m=30.0,
        description="1 pixel = 900 m² (Multispectral / LULC)",
    ),
    SatellitePreset(
        key="sentinel2_10m",
        label="Sentinel-2 (10m × 10m — Bands 2, 3, 4, 8)",
        pixel_width_m=10.0,
        pixel_height_m=10.0,
        description="1 pixel = 100 m² (RGB & NIR)",
    ),
    SatellitePreset(
        key="sentinel2_20m",
        label="Sentinel-2 (20m × 20m — Bands 5, 6, 7, 8A, 11, 12)",
        pixel_width_m=20.0,
        pixel_height_m=20.0,
        description="1 pixel = 400 m² (Red Edge & SWIR)",
    ),
    SatellitePreset(
        key="sentinel2_60m",
        label="Sentinel-2 (60m × 60m — Bands 1, 9, 10)",
        pixel_width_m=60.0,
        pixel_height_m=60.0,
        description="1 pixel = 3,600 m² (Coastal / Cirrus)",
    ),
    SatellitePreset(
        key="modis_250m",
        label="MODIS (250m × 250m)",
        pixel_width_m=250.0,
        pixel_height_m=250.0,
        description="1 pixel = 62,500 m²",
    ),
    SatellitePreset(
        key="modis_500m",
        label="MODIS (500m × 500m)",
        pixel_width_m=500.0,
        pixel_height_m=500.0,
        description="1 pixel = 250,000 m²",
    ),
    SatellitePreset(
        key="auto",
        label="Auto-detect from Raster CRS / Metadata",
        pixel_width_m=0.0,
        pixel_height_m=0.0,
        description="Reads pixel size directly from projected raster CRS",
    ),
    SatellitePreset(
        key="custom",
        label="Custom Pixel Size (meters)",
        pixel_width_m=30.0,
        pixel_height_m=30.0,
        description="Enter custom pixel width × height in meters",
    ),
]

PRESET_BY_KEY: Dict[str, SatellitePreset] = {p.key: p for p in SATELLITE_PRESETS}


AREA_UNITS: List[AreaUnit] = [
    AreaUnit(
        key="m2",
        label="Square Meter (m²)",
        short_label="m²",
        m2_divisor=1.0,
        decimals=2,
    ),
    AreaUnit(
        key="ha",
        label="Hectare (ha)",
        short_label="ha",
        m2_divisor=10_000.0,
        decimals=4,
    ),
    AreaUnit(
        key="km2",
        label="Square Kilometer (km²)",
        short_label="km²",
        m2_divisor=1_000_000.0,
        decimals=6,
    ),
    AreaUnit(
        key="acre",
        label="Acre",
        short_label="acre",
        m2_divisor=4_046.86,
        decimals=4,
    ),
    AreaUnit(
        key="mi2",
        label="Square Mile (mi²)",
        short_label="mi²",
        m2_divisor=2_589_988.0,
        decimals=6,
    ),
]

UNIT_BY_KEY: Dict[str, AreaUnit] = {u.key: u for u in AREA_UNITS}


def compute_area_from_count(
    pixel_count: int,
    pixel_area_m2: float,
    unit_keys: List[str],
) -> Dict[str, float]:
    """Compute area in all requested units for a given pixel count."""
    if pixel_count < 0:
        raise ValueError("pixel_count must be non-negative")
    if pixel_area_m2 <= 0:
        raise ValueError("pixel_area_m2 must be positive")

    total_m2 = float(pixel_count) * float(pixel_area_m2)
    results: Dict[str, float] = {}
    for key in unit_keys:
        unit = UNIT_BY_KEY.get(key)
        if unit is None:
            raise ValueError(f"Unknown area unit key: {key}")
        results[key] = unit.from_m2(total_m2)
    return results
