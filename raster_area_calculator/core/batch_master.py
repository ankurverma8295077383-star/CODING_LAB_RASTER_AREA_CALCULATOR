"""Batch multi-year processing and Master CSV builder with change detection."""

import csv
from dataclasses import dataclass
import os
import re
from typing import Dict, List, Optional

from .presets import UNIT_BY_KEY
from .raster_processor import AreaCalculationResult, ReclassRule, calculate_raster_area


@dataclass
class BatchJobItem:
    """Single raster + optional boundary entry in a batch run."""

    label: str
    raster_path: str
    band_index: int = 1
    boundary_path: Optional[str] = None
    boundary_area_m2: Optional[float] = None


@dataclass
class BatchJobResult:
    """Result of running area calculation for one BatchJobItem."""

    job: BatchJobItem
    area_result: AreaCalculationResult


def guess_year_or_label(file_path: str, fallback_idx: int = 1) -> str:
    """Extract a 4-digit year (1970-2099) from filename if present, else filename stem."""
    stem = os.path.splitext(os.path.basename(file_path))[0]
    match = re.search(r"(19[7-9]\d|20\d{2})", stem)
    if match:
        return match.group(1)
    return stem or f"Item {fallback_idx}"


def build_master_csv(
    results: List[BatchJobResult],
    unit_keys: List[str],
    output_csv_path: str,
) -> str:
    """Write a comprehensive Master CSV with Summary, Class-Wise Details, and Change Matrix."""
    if not results:
        raise ValueError("No batch results to write to Master CSV.")
    if not unit_keys:
        raise ValueError("At least one area unit must be selected.")

    primary_key = "km2" if "km2" in unit_keys else unit_keys[0]
    primary_unit = UNIT_BY_KEY[primary_key]
    p_short = primary_unit.short_label
    p_dec = primary_unit.decimals

    # Collect all unique class values & names across all rasters
    all_classes: Dict[int, str] = {}
    per_run_class_area: List[Dict[int, float]] = []
    per_run_class_rows: List[Dict[int, object]] = []

    for br in results:
        area_map: Dict[int, float] = {}
        row_map: Dict[int, object] = {}
        for row in br.area_result.rows:
            all_classes.setdefault(row.class_value, row.label)
            area_map[row.class_value] = row.areas[primary_key]
            row_map[row.class_value] = row
        per_run_class_area.append(area_map)
        per_run_class_rows.append(row_map)

    sorted_classes = sorted(all_classes.keys())

    with open(output_csv_path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)

        # SECTION 1: Summary & Boundary Comparison
        writer.writerow([f"=== 1. SUMMARY & BOUNDARY COMPARISON (Primary Unit: {p_short}) ==="])
        summary_headers = [
            "Year / Label",
            "Raster File",
            "Total Pixels",
            f"Raster Total Area ({p_short})",
            "Boundary File",
            f"Boundary Area ({p_short})",
            f"Diff vs Boundary ({p_short})",
            "Diff vs Boundary (%)",
            f"Change vs Previous ({p_short})",
            "Change vs Previous (%)",
        ]
        writer.writerow(summary_headers)

        prev_total: Optional[float] = None
        for br in results:
            r_total = br.area_result.total_areas[primary_key]
            bnd_name = os.path.basename(br.job.boundary_path) if br.job.boundary_path else "-"
            if br.job.boundary_area_m2 and br.job.boundary_area_m2 > 0:
                bnd_val = primary_unit.from_m2(br.job.boundary_area_m2)
                bnd_str = f"{bnd_val:.{p_dec}f}"
                diff_bnd = r_total - bnd_val
                diff_bnd_pct = (diff_bnd / bnd_val) * 100.0
                diff_bnd_str = f"{diff_bnd:+.{p_dec}f}"
                diff_bnd_pct_str = f"{diff_bnd_pct:+.2f}%"
            else:
                bnd_str = "-"
                diff_bnd_str = "-"
                diff_bnd_pct_str = "-"

            if prev_total is not None:
                chg = r_total - prev_total
                chg_pct = (chg / prev_total * 100.0) if prev_total > 0 else 0.0
                chg_str = f"{chg:+.{p_dec}f}"
                chg_pct_str = f"{chg_pct:+.2f}%"
            else:
                chg_str = "-"
                chg_pct_str = "-"

            writer.writerow([
                br.job.label,
                os.path.basename(br.job.raster_path),
                br.area_result.total_pixels,
                f"{r_total:.{p_dec}f}",
                bnd_name,
                bnd_str,
                diff_bnd_str,
                diff_bnd_pct_str,
                chg_str,
                chg_pct_str,
            ])
            prev_total = r_total

        writer.writerow([])

        # SECTION 2: Class-Wise Area & Year-over-Year Change
        writer.writerow(["=== 2. CLASS-WISE AREA & YEAR-OVER-YEAR CHANGE ==="])
        detail_headers = ["Year / Label", "Class Value", "Class Name", "Count (Pixels)", "Percent (%)"]
        for uk in unit_keys:
            detail_headers.append(f"Area ({UNIT_BY_KEY[uk].short_label})")
        detail_headers.extend([f"Change vs Prev ({p_short})", "Change vs Prev (%)"])
        writer.writerow(detail_headers)

        for idx, br in enumerate(results):
            prev_map = per_run_class_area[idx - 1] if idx > 0 else None
            for row in br.area_result.rows:
                vals = [
                    br.job.label,
                    row.class_value,
                    row.label,
                    row.count,
                    f"{row.percent:.2f}",
                ]
                for uk in unit_keys:
                    dec = UNIT_BY_KEY[uk].decimals
                    vals.append(f"{row.areas[uk]:.{dec}f}")

                if prev_map is not None:
                    prev_a = prev_map.get(row.class_value, 0.0)
                    curr_a = row.areas[primary_key]
                    chg = curr_a - prev_a
                    chg_pct_str = f"{(chg / prev_a * 100.0):+.2f}%" if prev_a > 0 else "N/A"
                    vals.extend([f"{chg:+.{p_dec}f}", chg_pct_str])
                else:
                    vals.extend(["-", "-"])

                writer.writerow(vals)

        writer.writerow([])

        # SECTION 3: Class-Wise Change Matrix (Pivot across Years + Net Change First -> Last)
        writer.writerow([f"=== 3. CLASS-WISE CHANGE MATRIX ({p_short}) ==="])
        first_lbl = results[0].job.label
        last_lbl = results[-1].job.label
        matrix_headers = ["Class Value", "Class Name"]
        for br in results:
            matrix_headers.append(f"{br.job.label} ({p_short})")
        if len(results) >= 2:
            matrix_headers.extend([
                f"Net Change ({first_lbl} -> {last_lbl}) ({p_short})",
                "Net Change (%)",
            ])
        writer.writerow(matrix_headers)

        for cls_val in sorted_classes:
            row_out = [cls_val, all_classes[cls_val]]
            for idx in range(len(results)):
                a = per_run_class_area[idx].get(cls_val, 0.0)
                row_out.append(f"{a:.{p_dec}f}")
            if len(results) >= 2:
                first_a = per_run_class_area[0].get(cls_val, 0.0)
                last_a = per_run_class_area[-1].get(cls_val, 0.0)
                net = last_a - first_a
                net_pct = f"{(net / first_a * 100.0):+.2f}%" if first_a > 0 else "N/A"
                row_out.extend([f"{net:+.{p_dec}f}", net_pct])
            writer.writerow(row_out)

        # Total row in Matrix
        total_out = ["TOTAL", "All Classes"]
        for br in results:
            total_out.append(f"{br.area_result.total_areas[primary_key]:.{p_dec}f}")
        if len(results) >= 2:
            t_first = results[0].area_result.total_areas[primary_key]
            t_last = results[-1].area_result.total_areas[primary_key]
            t_net = t_last - t_first
            t_net_pct = f"{(t_net / t_first * 100.0):+.2f}%" if t_first > 0 else "N/A"
            total_out.extend([f"{t_net:+.{p_dec}f}", t_net_pct])
        writer.writerow(total_out)

    return output_csv_path


def run_batch_and_build_master(
    jobs: List[BatchJobItem],
    pixel_area_m2: float,
    unit_keys: List[str],
    output_csv_path: str,
    reclass_mode: str = "auto_int",
    build_rat_if_missing: bool = True,
    write_area_to_rat: bool = True,
    equal_classes: int = 5,
    custom_rules: Optional[List[ReclassRule]] = None,
    clip_to_boundary: bool = True,
    exclude_values: Optional[List[int]] = None,
    progress_callback=None,
) -> List[BatchJobResult]:
    """Execute area calculation across all batch items and export the Master CSV."""
    batch_results: List[BatchJobResult] = []
    total = len(jobs)

    for idx, job in enumerate(jobs):
        if progress_callback:
            progress_callback(idx, total, f"Processing {job.label}...")

        area_res = calculate_raster_area(
            raster_path=job.raster_path,
            pixel_area_m2=pixel_area_m2,
            unit_keys=unit_keys,
            band_index=job.band_index,
            reclass_mode=reclass_mode,
            build_rat_if_missing=build_rat_if_missing,
            write_area_to_rat=write_area_to_rat,
            equal_classes=equal_classes,
            custom_rules=custom_rules,
            boundary_path=job.boundary_path,
            clip_to_boundary=clip_to_boundary and bool(job.boundary_path),
            exclude_values=exclude_values,
        )
        batch_results.append(BatchJobResult(job=job, area_result=area_res))

    if progress_callback:
        progress_callback(total, total, "Writing Master CSV...")

    build_master_csv(batch_results, unit_keys, output_csv_path)
    return batch_results
