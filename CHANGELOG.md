# Changelog

## [1.0.0] - 2026-12-08
### Added
- Satellite sensor presets: Landsat (30m), Sentinel-2 (10m/20m/60m), MODIS (250m/500m), Auto-CRS, and Custom pixel size.
- Automatic Raster Attribute Table (RAT) inspection and builder (`Value`, `Class_Name`, `Count`, `Area_*`) with block-wise reclassification (`Auto Integer`, `Equal Interval`, `Custom Table`).
- Area unit conversions: `m²`, `Hectare (ha)`, `km²`, `Acre`, `Square Mile (mi²)`, and `%` of total.
- Vector Boundary clipping (`gdal.Warp` cutline), background `0` exclusion, and ellipsoidal boundary area comparison.
- Multi-Year Batch processor & **Build Master CSV** exporter (Summary & Boundary Comparison, Class-Wise Year-over-Year Change, and Pivot Change Matrix).
- Geospatial Coding Lab header branding and About tab.
