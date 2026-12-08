"""QGIS Plugin entry point for Raster Area Calculator."""


def classFactory(iface):
    """Load RasterAreaCalculatorPlugin class from file raster_area_plugin."""
    from .raster_area_plugin import RasterAreaCalculatorPlugin

    return RasterAreaCalculatorPlugin(iface)
