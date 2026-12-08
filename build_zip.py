"""Package the QGIS plugin folder into an installable ZIP archive."""

import os
import zipfile


def build_plugin_zip() -> str:
    root = os.path.dirname(os.path.abspath(__file__))
    plugin_dir = os.path.join(root, "raster_area_calculator")
    zip_path = os.path.join(root, "raster_area_calculator.zip")

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for dirpath, dirnames, filenames in os.walk(plugin_dir):
            dirnames[:] = [d for d in dirnames if d != "__pycache__"]
            for filename in filenames:
                if filename.endswith((".pyc", ".pyo")):
                    continue
                full_path = os.path.join(dirpath, filename)
                rel_path = os.path.relpath(full_path, root)
                zf.write(full_path, rel_path)

    return zip_path


if __name__ == "__main__":
    out = build_plugin_zip()
    print(f"Created QGIS plugin archive: {out}")
