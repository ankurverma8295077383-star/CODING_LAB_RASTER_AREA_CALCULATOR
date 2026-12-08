"""Unit tests for satellite presets, area conversions, and reclassification logic."""

import os
import sys
import unittest

import numpy as np

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from raster_area_calculator.core.batch_master import (
    BatchJobItem,
    BatchJobResult,
    build_master_csv,
    guess_year_or_label,
)
from raster_area_calculator.core.presets import PRESET_BY_KEY, compute_area_from_count
from raster_area_calculator.core.raster_processor import (
    AreaCalculationResult,
    ClassAreaRow,
    ReclassRule,
    count_unique_values,
    reclassify_array,
)


class TestPresetsAndConversions(unittest.TestCase):
    def test_landsat_30m_pixel_area(self):
        preset = PRESET_BY_KEY["landsat_30m"]
        self.assertEqual(preset.pixel_area_m2, 900.0)

    def test_sentinel2_presets(self):
        self.assertEqual(PRESET_BY_KEY["sentinel2_10m"].pixel_area_m2, 100.0)
        self.assertEqual(PRESET_BY_KEY["sentinel2_20m"].pixel_area_m2, 400.0)
        self.assertEqual(PRESET_BY_KEY["sentinel2_60m"].pixel_area_m2, 3600.0)

    def test_landsat_area_conversions(self):
        # 10,000 pixels at 30m x 30m = 9,000,000 m2 = 900 ha = 9 km2
        areas = compute_area_from_count(
            pixel_count=10_000,
            pixel_area_m2=900.0,
            unit_keys=["m2", "ha", "km2", "acre", "mi2"],
        )
        self.assertAlmostEqual(areas["m2"], 9_000_000.0, places=4)
        self.assertAlmostEqual(areas["ha"], 900.0, places=4)
        self.assertAlmostEqual(areas["km2"], 9.0, places=6)
        self.assertAlmostEqual(areas["acre"], 9_000_000.0 / 4046.86, places=4)
        self.assertAlmostEqual(areas["mi2"], 9_000_000.0 / 2_589_988.0, places=6)

    def test_sentinel_10m_conversion(self):
        # 10,000 pixels at 10m x 10m = 1,000,000 m2 = 100 ha = 1 km2
        areas = compute_area_from_count(10_000, 100.0, ["m2", "ha", "km2"])
        self.assertAlmostEqual(areas["m2"], 1_000_000.0)
        self.assertAlmostEqual(areas["ha"], 100.0)
        self.assertAlmostEqual(areas["km2"], 1.0)


class TestReclassifyAndCount(unittest.TestCase):
    def test_auto_int_rounds_float_and_preserves_nodata(self):
        arr = np.array([[1.2, 1.7, np.nan], [2.4, -999.0, 3.6]], dtype=np.float32)
        out = reclassify_array(arr, mode="auto_int", nodata=-999.0, out_nodata=-9999)
        expected = np.array([[1, 2, -9999], [2, -9999, 4]], dtype=np.int32)
        np.testing.assert_array_equal(out, expected)

        counts = count_unique_values(out, nodata=-9999)
        self.assertEqual(counts, {1: 1, 2: 2, 4: 1})

    def test_equal_interval_reclass(self):
        arr = np.array([[0.0, 2.5, 5.0], [7.5, 10.0, -1.0]], dtype=np.float32)
        breaks = [0.0, 5.0, 10.0]
        out = reclassify_array(
            arr, mode="equal_interval", nodata=-1.0, out_nodata=-9999, equal_breaks=breaks
        )
        # < 5.0 -> 1, >= 5.0 -> 2
        expected = np.array([[1, 1, 2], [2, 2, -9999]], dtype=np.int32)
        np.testing.assert_array_equal(out, expected)

    def test_custom_table_reclass(self):
        arr = np.array([[0.1, 0.4], [0.7, 0.9]], dtype=np.float32)
        rules = [
            ReclassRule(min_val=0.0, max_val=0.5, new_val=1, label="Low"),
            ReclassRule(min_val=0.5001, max_val=1.0, new_val=2, label="High"),
        ]
        out = reclassify_array(arr, mode="custom_table", out_nodata=-9999, custom_rules=rules)
        expected = np.array([[1, 1], [2, 2]], dtype=np.int32)
        np.testing.assert_array_equal(out, expected)


class TestBatchMasterCSV(unittest.TestCase):
    def test_guess_year_or_label(self):
        self.assertEqual(guess_year_or_label("D:/data/lulc_2020_clip.tif"), "2020")
        self.assertEqual(guess_year_or_label("D:/data/forest_map.tif"), "forest_map")

    def test_build_master_csv_sections_and_changes(self):
        import tempfile

        r1 = AreaCalculationResult(
            rows=[
                ClassAreaRow(1, "Forest", 1000, 50.0, {"km2": 0.9}),
                ClassAreaRow(2, "Urban", 1000, 50.0, {"km2": 0.9}),
            ],
            total_pixels=2000,
            total_areas={"km2": 1.8},
            pixel_area_m2=900.0,
            used_existing_rat=True,
            reclassified=False,
            rat_built=False,
        )
        r2 = AreaCalculationResult(
            rows=[
                ClassAreaRow(1, "Forest", 800, 40.0, {"km2": 0.72}),
                ClassAreaRow(2, "Urban", 1200, 60.0, {"km2": 1.08}),
            ],
            total_pixels=2000,
            total_areas={"km2": 1.8},
            pixel_area_m2=900.0,
            used_existing_rat=True,
            reclassified=False,
            rat_built=False,
        )
        jobs = [
            BatchJobResult(
                BatchJobItem("2020", "lulc_2020.tif", 1, "bnd_2020.shp", 1_800_000.0),
                r1,
            ),
            BatchJobResult(
                BatchJobItem("2025", "lulc_2025.tif", 1, "bnd_2025.shp", 1_800_000.0),
                r2,
            ),
        ]

        with tempfile.TemporaryDirectory() as tmpdir:
            csv_path = os.path.join(tmpdir, "master.csv")
            build_master_csv(jobs, ["km2"], csv_path)
            with open(csv_path, encoding="utf-8-sig") as fh:
                content = fh.read()
            self.assertIn("1. SUMMARY & BOUNDARY COMPARISON", content)
            self.assertIn("2. CLASS-WISE AREA & YEAR-OVER-YEAR CHANGE", content)
            self.assertIn("3. CLASS-WISE CHANGE MATRIX", content)
            self.assertIn("-0.180000", content)
            self.assertIn("+0.180000", content)


if __name__ == "__main__":
    unittest.main()
