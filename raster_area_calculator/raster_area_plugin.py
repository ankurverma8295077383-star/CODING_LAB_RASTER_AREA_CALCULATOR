"""QGIS Plugin registration and toolbar/menu integration."""

import os
from typing import Optional

from qgis.PyQt.QtGui import QIcon
from qgis.PyQt.QtWidgets import QAction

from .ui.main_dialog import RasterAreaDialog


class RasterAreaCalculatorPlugin:
    """Main QGIS plugin controller."""

    def __init__(self, iface) -> None:
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)
        self.action: Optional[QAction] = None
        self.dialog: Optional[RasterAreaDialog] = None
        self.menu = "&Coding Lab Raster Area Calculator"

    def initGui(self) -> None:
        icon_path = os.path.join(self.plugin_dir, "icon.svg")
        icon = QIcon(icon_path) if os.path.exists(icon_path) else QIcon()

        self.action = QAction(icon, "Coding Lab Raster Area Calculator", self.iface.mainWindow())
        self.action.setStatusTip("Calculate raster class areas, build RAT, and export Multi-Year Master CSV")
        self.action.triggered.connect(self.run)

        self.iface.addToolBarIcon(self.action)
        self.iface.addPluginToRasterMenu(self.menu, self.action)

    def unload(self) -> None:
        if self.action is not None:
            self.iface.removePluginRasterMenu(self.menu, self.action)
            self.iface.removeToolBarIcon(self.action)
            self.action = None

    def run(self) -> None:
        if self.dialog is None:
            self.dialog = RasterAreaDialog(self.iface, parent=self.iface.mainWindow())
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()
