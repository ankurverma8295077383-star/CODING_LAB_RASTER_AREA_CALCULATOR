"""Core raster inspection, reclassification, RAT building, and area calculation."""

from collections import defaultdict
from dataclasses import dataclass, field
import os
from typing import Dict, List, Optional, Tuple

import numpy as np

from .presets import UNIT_BY_KEY, compute_area_from_count

try:
    from osgeo import gdal, osr  # type: ignore

    gdal.UseExceptions()
    HAS_GDAL = True
except ImportError:  # pragma: no cover - covered in QGIS runtime
    gdal = None
    osr = None
    HAS_GDAL = False


@dataclass
class ReclassRule:
    """Single range rule for custom reclassification: [min_val, max_val] -> new_val."""

    min_val: float
    max_val: float
    new_val: int
    label: str = ""


@dataclass
class RasterInfo:
    """Metadata and RAT status of an input raster band."""

    path: str
    band_index: int
    width: int
    height: int
    band_count: int
    data_type: str
    is_float: bool
    nodata: Optional[float]
    pixel_size_x: Optional[float]
    pixel_size_y: Optional[float]
    crs_unit_is_meters: bool
    has_rat: bool
    has_count_field: bool
    count_field_name: Optional[str]
    value_field_name: Optional[str]
    rat_row_count: int


@dataclass
class ClassAreaRow:
    """Area calculation result for a single raster class/value."""

    class_value: int
    label: str
    count: int
    percent: float
    areas: Dict[str, float] = field(default_factory=dict)


@dataclass
class AreaCalculationResult:
    """Complete result returned by the area calculation pipeline."""

    rows: List[ClassAreaRow]
    total_pixels: int
    total_areas: Dict[str, float]
    pixel_area_m2: float
    used_existing_rat: bool
    reclassified: bool
    rat_built: bool
    output_raster_path: Optional[str] = None


def _require_gdal() -> None:
    if not HAS_GDAL:
        raise RuntimeError(
            "GDAL (osgeo.gdal) is required for raster file operations. "
            "Run this plugin inside QGIS."
        )


def _find_rat_columns(rat) -> Tuple[Optional[int], Optional[str], Optional[int], Optional[str]]:
    """Return (value_col_idx, value_col_name, count_col_idx, count_col_name)."""
    if rat is None:
        return None, None, None, None

    val_idx, val_name = None, None
    cnt_idx, cnt_name = None, None

    col_count = rat.GetColumnCount()
    for idx in range(col_count):
        name = rat.GetNameOfCol(idx)
        lower = name.strip().lower()
        usage = rat.GetUsageOfCol(idx)

        if cnt_idx is None and (
            lower in ("count", "pixel_count", "histogram", "cnt")
            or (HAS_GDAL and usage == gdal.GFU_PixelCount)
        ):
            cnt_idx, cnt_name = idx, name

        if val_idx is None and (
            lower in ("value", "val", "class", "class_id", "dn", "min")
            or (HAS_GDAL and usage == gdal.GFU_MinMax)
        ):
            val_idx, val_name = idx, name

    return val_idx, val_name, cnt_idx, cnt_name


def inspect_raster(raster_path: str, band_index: int = 1) -> RasterInfo:
    """Inspect a raster file/band for CRS, pixel size, data type, and RAT Count field."""
    _require_gdal()
    if not os.path.exists(raster_path):
        raise FileNotFoundError(f"Raster file not found: {raster_path}")

    ds = gdal.Open(raster_path, gdal.GA_ReadOnly)
    if ds is None:
        raise RuntimeError(f"Could not open raster with GDAL: {raster_path}")

    try:
        band_count = ds.RasterCount
        if band_index < 1 or band_index > band_count:
            raise ValueError(f"Band {band_index} out of range (1..{band_count})")

        band = ds.GetRasterBand(band_index)
        dtype_name = gdal.GetDataTypeName(band.DataType)
        is_float = band.DataType in (gdal.GDT_Float32, gdal.GDT_Float64, gdal.GDT_CFloat32, gdal.GDT_CFloat64)
        nodata = band.GetNoDataValue()

        gt = ds.GetGeoTransform(can_return_null=True)
        px_x = abs(gt[1]) if gt is not None else None
        px_y = abs(gt[5]) if gt is not None else None

        crs_is_meters = False
        proj_wkt = ds.GetProjection()
        if proj_wkt:
            srs = osr.SpatialReference()
            srs.ImportFromWkt(proj_wkt)
            if srs.IsProjected():
                unit_name = (srs.GetLinearUnitsName() or "").lower()
                if "metre" in unit_name or "meter" in unit_name or unit_name == "m":
                    crs_is_meters = True

        rat = band.GetDefaultRAT()
        has_rat = rat is not None and rat.GetRowCount() > 0
        _, val_name, _, cnt_name = _find_rat_columns(rat)

        return RasterInfo(
            path=raster_path,
            band_index=band_index,
            width=ds.RasterXSize,
            height=ds.RasterYSize,
            band_count=band_count,
            data_type=dtype_name,
            is_float=is_float,
            nodata=nodata,
            pixel_size_x=px_x,
            pixel_size_y=px_y,
            crs_unit_is_meters=crs_is_meters,
            has_rat=has_rat,
            has_count_field=cnt_name is not None,
            count_field_name=cnt_name,
            value_field_name=val_name,
            rat_row_count=rat.GetRowCount() if rat is not None else 0,
        )
    finally:
        ds = None


def read_counts_from_rat(raster_path: str, band_index: int = 1) -> List[Tuple[int, str, int]]:
    """Read (class_value, label, count) rows from an existing RAT."""
    _require_gdal()
    ds = gdal.Open(raster_path, gdal.GA_ReadOnly)
    if ds is None:
        raise RuntimeError(f"Could not open raster: {raster_path}")

    try:
        band = ds.GetRasterBand(band_index)
        rat = band.GetDefaultRAT()
        if rat is None:
            raise ValueError("Raster band does not have an Attribute Table.")

        val_idx, _, cnt_idx, _ = _find_rat_columns(rat)
        if cnt_idx is None:
            raise ValueError("Raster Attribute Table does not have a Count column.")

        label_idx = None
        for idx in range(rat.GetColumnCount()):
            if rat.GetNameOfCol(idx).strip().lower() in ("class_name", "label", "name", "descr", "description"):
                label_idx = idx
                break

        rows: List[Tuple[int, str, int]] = []
        for r in range(rat.GetRowCount()):
            count_val = int(round(rat.GetValueAsDouble(r, cnt_idx)))
            if count_val <= 0:
                continue
            class_val = int(round(rat.GetValueAsDouble(r, val_idx))) if val_idx is not None else r
            label = str(rat.GetValueAsString(r, label_idx)) if label_idx is not None else f"Class {class_val}"
            rows.append((class_val, label, count_val))
        return rows
    finally:
        ds = None


def reclassify_array(
    arr: np.ndarray,
    mode: str,
    nodata: Optional[float] = None,
    out_nodata: int = -9999,
    equal_breaks: Optional[List[float]] = None,
    custom_rules: Optional[List[ReclassRule]] = None,
) -> np.ndarray:
    """Reclassify a 2D numpy array into Int32 discrete class IDs.

    Modes:
      - 'none' / 'auto_int': casts/rounds valid pixels to Int32.
      - 'equal_interval': maps pixels into 1..N using equal_breaks edges.
      - 'custom_table': applies ReclassRule intervals [min_val, max_val] -> new_val.
    """
    out = np.full(arr.shape, out_nodata, dtype=np.int32)

    valid_mask = np.ones(arr.shape, dtype=bool)
    if np.issubdtype(arr.dtype, np.floating):
        valid_mask &= ~np.isnan(arr)
    if nodata is not None and not (isinstance(nodata, float) and np.isnan(nodata)):
        valid_mask &= arr != nodata

    if not np.any(valid_mask):
        return out

    valid_vals = arr[valid_mask]

    if mode in ("none", "auto_int"):
        if np.issubdtype(arr.dtype, np.floating):
            out[valid_mask] = np.rint(valid_vals).astype(np.int32)
        else:
            out[valid_mask] = valid_vals.astype(np.int32)
        return out

    if mode == "equal_interval":
        if not equal_breaks or len(equal_breaks) < 2:
            raise ValueError("equal_breaks with at least 2 edges is required for equal_interval mode.")
        # np.digitize returns 1..len(breaks)-1 for values inside [breaks[0], breaks[-1]]
        inner_edges = equal_breaks[1:-1]
        classes = np.digitize(valid_vals, bins=inner_edges, right=False) + 1
        out[valid_mask] = classes.astype(np.int32)
        return out

    if mode == "custom_table":
        if not custom_rules:
            raise ValueError("custom_rules cannot be empty for custom_table mode.")
        classified = np.full(valid_vals.shape, out_nodata, dtype=np.int32)
        for rule in custom_rules:
            hit = (valid_vals >= rule.min_val) & (valid_vals <= rule.max_val)
            classified[hit] = int(rule.new_val)
        out[valid_mask] = classified
        return out

    raise ValueError(f"Unsupported reclassification mode: {mode}")


def count_unique_values(arr: np.ndarray, nodata: Optional[int] = None) -> Dict[int, int]:
    """Count occurrences of each integer class in an array, excluding nodata."""
    if nodata is not None:
        arr = arr[arr != nodata]
    if arr.size == 0:
        return {}
    unique_vals, counts = np.unique(arr, return_counts=True)
    return {int(v): int(c) for v, c in zip(unique_vals, counts)}


def compute_raster_min_max(raster_path: str, band_index: int = 1) -> Tuple[float, float]:
    """Compute min and max of valid pixels across a raster band."""
    _require_gdal()
    ds = gdal.Open(raster_path, gdal.GA_ReadOnly)
    if ds is None:
        raise RuntimeError(f"Could not open raster: {raster_path}")
    try:
        band = ds.GetRasterBand(band_index)
        stats = band.ComputeStatistics(False)
        return float(stats[0]), float(stats[1])
    finally:
        ds = None


def build_gdal_rat(
    counts_by_class: Dict[int, int],
    pixel_area_m2: float,
    unit_keys: List[str],
    class_labels: Optional[Dict[int, str]] = None,
):
    """Create a populated GDAL RasterAttributeTable with Value, Count, and Area columns."""
    _require_gdal()
    rat = gdal.RasterAttributeTable()
    rat.CreateColumn("Value", gdal.GFT_Integer, gdal.GFU_MinMax)
    rat.CreateColumn("Class_Name", gdal.GFT_String, gdal.GFU_Name)
    rat.CreateColumn("Count", gdal.GFT_Integer, gdal.GFU_PixelCount)

    for u_key in unit_keys:
        unit = UNIT_BY_KEY[u_key]
        col_name = f"Area_{u_key}"
        rat.CreateColumn(col_name, gdal.GFT_Real, gdal.GFU_Generic)

    sorted_classes = sorted(counts_by_class.keys())
    rat.SetRowCount(len(sorted_classes))

    for row_idx, cls_val in enumerate(sorted_classes):
        cnt = counts_by_class[cls_val]
        label = (class_labels or {}).get(cls_val, f"Class {cls_val}")
        rat.SetValueAsInt(row_idx, 0, int(cls_val))
        rat.SetValueAsString(row_idx, 1, label)
        rat.SetValueAsInt(row_idx, 2, int(cnt))

        areas = compute_area_from_count(cnt, pixel_area_m2, unit_keys)
        for u_offset, u_key in enumerate(unit_keys):
            rat.SetValueAsDouble(row_idx, 3 + u_offset, round(areas[u_key], 6))

    return rat


def _iter_blocks(width: int, height: int, block_size: int = 1024):
    """Yield (xoff, yoff, xsize, ysize) tiles covering a raster."""
    for yoff in range(0, height, block_size):
        ysize = min(block_size, height - yoff)
        for xoff in range(0, width, block_size):
            xsize = min(block_size, width - xoff)
            yield xoff, yoff, xsize, ysize


def _write_reclassified_and_count(
    src_path: str,
    band_index: int,
    mode: str,
    output_path: Optional[str],
    equal_classes: int = 5,
    custom_rules: Optional[List[ReclassRule]] = None,
) -> Tuple[Dict[int, int], Dict[int, str], Optional[str]]:
    """Reclassify/round raster block-by-block, optionally write GeoTIFF, and count pixels."""
    _require_gdal()
    src_ds = gdal.Open(src_path, gdal.GA_ReadOnly)
    if src_ds is None:
        raise RuntimeError(f"Could not open raster: {src_path}")

    try:
        src_band = src_ds.GetRasterBand(band_index)
        width, height = src_ds.RasterXSize, src_ds.RasterYSize
        nodata = src_band.GetNoDataValue()
        out_nodata = -9999

        equal_breaks: Optional[List[float]] = None
        class_labels: Dict[int, str] = {}

        if mode == "equal_interval":
            rmin, rmax = compute_raster_min_max(src_path, band_index)
            equal_breaks = list(np.linspace(rmin, rmax, equal_classes + 1))
            for i in range(equal_classes):
                class_labels[i + 1] = f"{equal_breaks[i]:.3f} – {equal_breaks[i + 1]:.3f}"
        elif mode == "custom_table" and custom_rules:
            for rule in custom_rules:
                class_labels[rule.new_val] = rule.label or f"{rule.min_val} – {rule.max_val}"

        out_ds = None
        out_band = None
        if output_path:
            driver = gdal.GetDriverByName("GTiff")
            out_ds = driver.Create(
                output_path,
                width,
                height,
                1,
                gdal.GDT_Int32,
                options=["COMPRESS=LZW", "TILED=YES"],
            )
            if out_ds is None:
                raise RuntimeError(f"Failed to create output raster: {output_path}")
            out_ds.SetGeoTransform(src_ds.GetGeoTransform())
            out_ds.SetProjection(src_ds.GetProjection())
            out_band = out_ds.GetRasterBand(1)
            out_band.SetNoDataValue(out_nodata)

        totals: Dict[int, int] = defaultdict(int)
        for xoff, yoff, xsize, ysize in _iter_blocks(width, height):
            block = src_band.ReadAsArray(xoff, yoff, xsize, ysize)
            reclassed = reclassify_array(
                block,
                mode=mode,
                nodata=nodata,
                out_nodata=out_nodata,
                equal_breaks=equal_breaks,
                custom_rules=custom_rules,
            )
            if out_band is not None:
                out_band.WriteArray(reclassed, xoff, yoff)

            block_counts = count_unique_values(reclassed, nodata=out_nodata)
            for k, v in block_counts.items():
                totals[k] += v

        if out_ds is not None:
            out_band.FlushCache()
            out_ds.FlushCache()
            out_ds = None

        return dict(totals), class_labels, output_path
    finally:
        src_ds = None


def attach_rat_to_raster(
    raster_path: str,
    band_index: int,
    counts_by_class: Dict[int, int],
    pixel_area_m2: float,
    unit_keys: List[str],
    class_labels: Optional[Dict[int, str]] = None,
) -> None:
    """Write a GDAL RAT (Value, Class_Name, Count, Area_*) onto a raster band."""
    _require_gdal()
    rat = build_gdal_rat(counts_by_class, pixel_area_m2, unit_keys, class_labels)
    ds = gdal.Open(raster_path, gdal.GA_Update)
    if ds is None:
        # Fallback: try read-only so GDAL writes sidecar .aux.xml if format is read-only
        ds = gdal.Open(raster_path, gdal.GA_ReadOnly)
    if ds is None:
        raise RuntimeError(f"Could not open raster to attach RAT: {raster_path}")

    try:
        band = ds.GetRasterBand(band_index)
        err = band.SetDefaultRAT(rat)
        if err != 0:
            raise RuntimeError(f"GDAL SetDefaultRAT failed with error code {err}")
        band.FlushCache()
        ds.FlushCache()
    finally:
        ds = None


def clip_raster_by_boundary(
    src_path: str,
    boundary_path: str,
    output_path: str,
    dst_nodata: float = -9999.0,
) -> str:
    """Clip a raster to a vector boundary polygon using GDAL Warp cutline."""
    _require_gdal()
    if not os.path.exists(boundary_path):
        raise FileNotFoundError(f"Boundary file not found: {boundary_path}")

    warp_options = gdal.WarpOptions(
        format="GTiff",
        cutlineDSName=boundary_path,
        cropToCutline=True,
        dstNodata=dst_nodata,
        creationOptions=["COMPRESS=LZW", "TILED=YES"],
    )
    out_ds = gdal.Warp(output_path, src_path, options=warp_options)
    if out_ds is None:
        raise RuntimeError(f"Failed to clip raster '{src_path}' with boundary '{boundary_path}'.")
    out_ds.FlushCache()
    out_ds = None
    return output_path


def calculate_raster_area(
    raster_path: str,
    pixel_area_m2: float,
    unit_keys: List[str],
    band_index: int = 1,
    reclass_mode: str = "auto_int",
    force_rebuild_rat: bool = False,
    build_rat_if_missing: bool = True,
    write_area_to_rat: bool = True,
    equal_classes: int = 5,
    custom_rules: Optional[List[ReclassRule]] = None,
    output_raster_path: Optional[str] = None,
    boundary_path: Optional[str] = None,
    clip_to_boundary: bool = False,
    exclude_values: Optional[List[int]] = None,
) -> AreaCalculationResult:
    """Run the full Raster Area Calculation pipeline.

    1. Optionally clips the raster to a vector boundary polygon.
    2. Inspects the raster for an existing RAT & Count field.
    3. If Count exists and no reclassification/rebuild is requested, reads counts directly.
    4. Otherwise, reclassifies/counts pixels and builds the Raster Attribute Table.
    5. Excludes any specified background values (e.g. [0]) and converts counts to area units.
    """
    if not unit_keys:
        raise ValueError("Select at least one area unit.")
    if pixel_area_m2 <= 0:
        raise ValueError("Pixel area in m² must be greater than 0.")

    working_raster = raster_path
    clipped_path: Optional[str] = None
    if clip_to_boundary and boundary_path:
        base, _ = os.path.splitext(raster_path)
        clip_target = output_raster_path or f"{base}_clipped.tif"
        clipped_path = clip_raster_by_boundary(raster_path, boundary_path, clip_target)
        working_raster = clipped_path
        band_index = 1

    info = inspect_raster(working_raster, band_index)

    use_existing = (
        info.has_count_field
        and not force_rebuild_rat
        and reclass_mode == "none"
    )

    used_existing_rat = False
    reclassified = False
    rat_built = False
    saved_path: Optional[str] = clipped_path
    class_labels: Dict[int, str] = {}

    if use_existing:
        raw_rows = read_counts_from_rat(working_raster, band_index)
        counts_by_class = {val: cnt for val, _, cnt in raw_rows}
        class_labels = {val: lbl for val, lbl, _ in raw_rows}
        used_existing_rat = True
        if write_area_to_rat:
            attach_rat_to_raster(
                working_raster, band_index, counts_by_class, pixel_area_m2, unit_keys, class_labels
            )
            rat_built = True
    else:
        effective_mode = reclass_mode
        if effective_mode == "none":
            effective_mode = "auto_int"

        need_reclass = (
            effective_mode in ("equal_interval", "custom_table")
            or (effective_mode == "auto_int" and info.is_float)
        )
        reclassified = need_reclass

        target_out_path = output_raster_path if not clipped_path else None
        if need_reclass and not target_out_path and build_rat_if_missing:
            base, _ = os.path.splitext(working_raster)
            target_out_path = f"{base}_reclass.tif"

        counts_by_class, class_labels, reclass_saved_path = _write_reclassified_and_count(
            src_path=working_raster,
            band_index=band_index,
            mode=effective_mode,
            output_path=target_out_path,
            equal_classes=equal_classes,
            custom_rules=custom_rules,
        )
        if reclass_saved_path:
            saved_path = reclass_saved_path

        if build_rat_if_missing or write_area_to_rat:
            rat_target = saved_path if saved_path else working_raster
            rat_band = 1 if saved_path else band_index
            attach_rat_to_raster(
                rat_target, rat_band, counts_by_class, pixel_area_m2, unit_keys, class_labels
            )
            rat_built = True

    if exclude_values:
        excl_set = set(exclude_values)
        counts_by_class = {k: v for k, v in counts_by_class.items() if k not in excl_set}

    total_pixels = sum(counts_by_class.values())
    rows: List[ClassAreaRow] = []
    total_areas: Dict[str, float] = {k: 0.0 for k in unit_keys}

    for cls_val in sorted(counts_by_class.keys()):
        cnt = counts_by_class[cls_val]
        pct = (cnt / total_pixels * 100.0) if total_pixels > 0 else 0.0
        areas = compute_area_from_count(cnt, pixel_area_m2, unit_keys)
        for k, v in areas.items():
            total_areas[k] += v
        rows.append(
            ClassAreaRow(
                class_value=cls_val,
                label=class_labels.get(cls_val, f"Class {cls_val}"),
                count=cnt,
                percent=pct,
                areas=areas,
            )
        )

    return AreaCalculationResult(
        rows=rows,
        total_pixels=total_pixels,
        total_areas=total_areas,
        pixel_area_m2=pixel_area_m2,
        used_existing_rat=used_existing_rat,
        reclassified=reclassified,
        rat_built=rat_built,
        output_raster_path=saved_path,
    )
