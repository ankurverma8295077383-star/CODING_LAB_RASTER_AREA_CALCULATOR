# Satellite Raster Area Calculator & RAT Builder

A **QGIS 3.x** plugin by **Geospatial Coding Lab** that calculates class-wise area from satellite rasters, automatically reclassifies and builds a **Raster Attribute Table (RAT)** when the `Count` field is missing, clips and compares rasters against vector boundaries, and exports multi-year **Master CSV** change detection reports.

---

## Key Features

- **Satellite Sensor Presets**
  - **Landsat 4/5/7/8/9 (30m × 30m)** → `1 pixel = 900 m²`
  - **Sentinel-2 (10m × 10m — Bands 2, 3, 4, 8)** → `1 pixel = 100 m²`
  - **Sentinel-2 (20m × 20m — Bands 5, 6, 7, 8A, 11, 12)** → `1 pixel = 400 m²`
  - **Sentinel-2 (60m × 60m — Bands 1, 9, 10)** → `1 pixel = 3,600 m²`
  - **MODIS (250m × 250m / 500m × 500m)**
  - **Auto-detect from Raster CRS / Metadata** & **Custom Pixel Size (m)**

- **Automatic RAT Inspection, Reclassification & Builder**
  - Checks whether the raster band already contains a `Count` column in its Raster Attribute Table.
  - If missing, reclassifies/counts valid pixels block-by-block (`Auto Integer`, `Equal Interval Classes`, or `Custom Min–Max Table`) and writes a GDAL RAT (`Value`, `Class_Name`, `Count`, and `Area_<unit>` columns).

- **Vector Boundary Clip & Area Comparison**
  - Clip any raster to a polygon boundary (`.shp`, `.gpkg`, `.geojson`), exclude background `0` pixels, automatically add the clipped/reclassified layer to QGIS, and compare Raster Total Area vs. Ellipsoidal Boundary Area.

- **Batch & Build Master CSV (Multi-Year Change Analysis)**
  - Process multiple years/rasters and boundaries in one click and export a structured **Master CSV** with:
    1. **Summary & Boundary Comparison**
    2. **Class-Wise Area & Year-over-Year Change**
    3. **Class-Wise Pivot Change Matrix (First → Last Net Change)**

---

## Area Conversion Formulas

| Unit | Formula |
|---|---|
| **Square Meter (`m²`)** | `Count × Pixel Area (m²)` |
| **Hectare (`ha`)** | `Count × Pixel Area (m²) ÷ 10,000` |
| **Square Kilometer (`km²`)** | `Count × Pixel Area (m²) ÷ 1,000,000` |
| **Acre** | `Count × Pixel Area (m²) ÷ 4,046.86` |
| **Square Mile (`mi²`)** | `Count × Pixel Area (m²) ÷ 2,589,988` |

---

## Installation in QGIS

1. Download `raster_area_calculator.zip` (or build it with `python build_zip.py`).
2. Open **QGIS → Plugins → Manage and Install Plugins… → Install from ZIP**.
3. Select `raster_area_calculator.zip` and click **Install Plugin**.
4. Open from **Raster → Raster Area Calculator → Satellite Raster Area Calculator** or the toolbar icon.

---

## Development & Tests

```bash
python -m unittest discover -s tests -v
python build_zip.py
```

---

## Author & License

- **Author:** **Ankur Verma** — **GeoSpatial Coding Lab**
- **Website:** https://ankurverma8295077383-star.github.io/_GIS_SOURCE_SITE_ANKUR_VERMA/
- **LinkedIn:** https://www.linkedin.com/in/ankur-verma-748449376
- **YouTube:** https://youtube.com/@ankur77383?si=Mbk6wqpp8KsIzXIE
- **Email:** ankurverma7496824037@gmail.com
- **License:** [MIT License](LICENSE)
