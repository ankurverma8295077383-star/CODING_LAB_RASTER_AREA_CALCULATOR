"""Main PyQt5 dialog for the Raster Area Calculator QGIS plugin."""

import csv
import os
from typing import List, Optional
import webbrowser

from qgis.core import (
    QgsDistanceArea,
    QgsMapLayerProxyModel,
    QgsProject,
    QgsRasterLayer,
    QgsVectorLayer,
)
from qgis.gui import QgsMapLayerComboBox
from qgis.PyQt.QtCore import Qt, QUrl
from qgis.PyQt.QtGui import QFont, QIcon, QPixmap
from qgis.PyQt.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from ..core.batch_master import (
    BatchJobItem,
    guess_year_or_label,
    run_batch_and_build_master,
)
from ..core.presets import AREA_UNITS, PRESET_BY_KEY, SATELLITE_PRESETS, UNIT_BY_KEY
from ..core.raster_processor import (
    AreaCalculationResult,
    RasterInfo,
    ReclassRule,
    calculate_raster_area,
    inspect_raster,
)


class RasterAreaDialog(QDialog):
    """Interactive dialog for satellite raster area calculation & RAT building."""

    def __init__(self, iface, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.iface = iface
        self._current_info: Optional[RasterInfo] = None
        self._last_result: Optional[AreaCalculationResult] = None

        self.setWindowTitle("CODING LAB RASTER AREA CALCULATOR")
        self.setMinimumSize(580, 440)
        self.resize(800, 640)
        self._build_ui()
        self._connect_signals()
        self._on_preset_changed()
        self._on_reclass_mode_changed()
        self._on_tab_changed(0)
        self._refresh_raster_info()

    def _build_ui(self) -> None:
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(10, 8, 10, 8)
        outer_layout.setSpacing(6)

        # Clean Header Bar: Title on Left, GeoSpatial Coding Lab Logo on Upper Right
        header_row = QHBoxLayout()
        title_lbl = QLabel("CODING LAB RASTER AREA CALCULATOR")
        title_font = QFont()
        title_font.setPointSize(12)
        title_font.setBold(True)
        title_lbl.setFont(title_font)
        title_lbl.setStyleSheet("color: #0f172a;")
        header_row.addWidget(title_lbl, stretch=1)

        assets_dir = os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "assets")
        )
        logo_png = os.path.join(assets_dir, "logo.png")
        self.logo_label = QLabel()
        self.logo_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        if os.path.exists(logo_png):
            pix = QPixmap(logo_png).scaled(48, 48, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            self.logo_label.setPixmap(pix)
        else:
            self.logo_label.setText("GeoSpatial Coding Lab")
            self.logo_label.setStyleSheet("font-weight: bold; color: #1e3a8a;")
        self.logo_label.setToolTip("GeoSpatial Coding Lab — Ankur Verma")
        header_row.addWidget(self.logo_label)
        outer_layout.addLayout(header_row)

        # Scrollable body so everything stays accessible & adjustable on any screen size
        scroll_area = QScrollArea()
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.NoFrame)
        scroll_content = QWidget()
        main_layout = QVBoxLayout(scroll_content)
        main_layout.setContentsMargins(0, 0, 4, 0)
        main_layout.setSpacing(6)

        self.tabs = QTabWidget()
        self.tabs.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Maximum)
        single_tab = QWidget()
        single_layout = QVBoxLayout(single_tab)
        single_layout.setContentsMargins(6, 6, 6, 6)
        single_layout.setSpacing(6)

        # Input Raster & Boundary (Compact)
        input_group = QGroupBox("Input Raster & Boundary")
        input_layout = QFormLayout(input_group)
        input_layout.setVerticalSpacing(5)

        layer_row = QHBoxLayout()
        self.layer_combo = QgsMapLayerComboBox()
        self.layer_combo.setFilters(QgsMapLayerProxyModel.RasterLayer)
        self.browse_btn = QPushButton("Browse...")
        self.band_spin = QSpinBox()
        self.band_spin.setRange(1, 99)
        self.band_spin.setValue(1)
        self.band_spin.setPrefix("Band ")
        layer_row.addWidget(self.layer_combo, stretch=1)
        layer_row.addWidget(self.browse_btn)
        layer_row.addWidget(self.band_spin)
        input_layout.addRow("Raster:", layer_row)

        self.file_path_edit = QLineEdit()
        self.file_path_edit.setPlaceholderText("Raster file path (.tif, .img)...")
        input_layout.addRow("File Path:", self.file_path_edit)

        self.info_label = QLabel("Select a raster layer to inspect.")
        self.info_label.setWordWrap(True)
        self.info_label.setStyleSheet(
            "padding: 4px 6px; border-radius: 4px; background-color: #f3f4f6; color: #1f2937; font-size: 11px;"
        )
        input_layout.addRow("Status:", self.info_label)

        bnd_row = QHBoxLayout()
        self.boundary_combo = QgsMapLayerComboBox()
        self.boundary_combo.setFilters(QgsMapLayerProxyModel.PolygonLayer)
        self.boundary_combo.setAllowEmptyLayer(True)
        self.boundary_combo.setCurrentIndex(0)
        self.boundary_browse_btn = QPushButton("Browse...")
        bnd_row.addWidget(self.boundary_combo, stretch=1)
        bnd_row.addWidget(self.boundary_browse_btn)
        input_layout.addRow("Boundary:", bnd_row)

        self.boundary_path_edit = QLineEdit()
        self.boundary_path_edit.setPlaceholderText("Optional boundary polygon (.shp, .gpkg)...")
        input_layout.addRow("Boundary Path:", self.boundary_path_edit)

        bnd_opts = QHBoxLayout()
        self.clip_boundary_chk = QCheckBox("Clip to Boundary")
        self.clip_boundary_chk.setChecked(False)
        self.exclude_zero_chk = QCheckBox("Exclude Value 0 (Background)")
        self.exclude_zero_chk.setChecked(True)
        bnd_opts.addWidget(self.clip_boundary_chk)
        bnd_opts.addWidget(self.exclude_zero_chk)
        bnd_opts.addStretch()
        input_layout.addRow("Options:", bnd_opts)

        single_layout.addWidget(input_group)
        self.tabs.addTab(single_tab, "Single Raster")

        # Tab 2: Batch & Build Master CSV
        batch_tab = QWidget()
        batch_layout = QVBoxLayout(batch_tab)
        batch_layout.setSpacing(6)

        batch_btn_row = QHBoxLayout()
        self.batch_add_rasters_btn = QPushButton("+ Add Raster(s)...")
        self.batch_add_qgis_btn = QPushButton("+ Add Open QGIS Rasters")
        self.batch_set_bnd_btn = QPushButton("Set Boundary for Row...")
        self.batch_apply_all_bnd_btn = QPushButton("Apply 1 Boundary to All...")
        self.batch_remove_btn = QPushButton("Remove Row")
        self.batch_clear_btn = QPushButton("Clear")
        batch_btn_row.addWidget(self.batch_add_rasters_btn)
        batch_btn_row.addWidget(self.batch_add_qgis_btn)
        batch_btn_row.addWidget(self.batch_set_bnd_btn)
        batch_btn_row.addWidget(self.batch_apply_all_bnd_btn)
        batch_btn_row.addWidget(self.batch_remove_btn)
        batch_btn_row.addWidget(self.batch_clear_btn)
        batch_layout.addLayout(batch_btn_row)

        self.batch_table = QTableWidget(0, 4)
        self.batch_table.setHorizontalHeaderLabels(["Year / Label (editable)", "Raster File", "Band", "Boundary File (Optional)"])
        self.batch_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.batch_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.batch_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeToContents)
        self.batch_table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.batch_table.setMinimumHeight(140)
        batch_layout.addWidget(self.batch_table)

        batch_opt_row = QHBoxLayout()
        self.batch_clip_chk = QCheckBox("Clip each raster to its Boundary (if set)")
        self.batch_clip_chk.setChecked(True)
        self.batch_exclude_zero_chk = QCheckBox("Exclude Value 0 (Background)")
        self.batch_exclude_zero_chk.setChecked(True)
        batch_opt_row.addWidget(self.batch_clip_chk)
        batch_opt_row.addWidget(self.batch_exclude_zero_chk)
        batch_opt_row.addStretch()
        batch_layout.addLayout(batch_opt_row)

        master_out_row = QHBoxLayout()
        master_out_row.addWidget(QLabel("Master CSV Output:"))
        self.master_csv_edit = QLineEdit()
        self.master_csv_edit.setPlaceholderText("Choose where to save Master_Area_Change.csv...")
        self.master_csv_browse_btn = QPushButton("Save As...")
        master_out_row.addWidget(self.master_csv_edit, stretch=1)
        master_out_row.addWidget(self.master_csv_browse_btn)
        batch_layout.addLayout(master_out_row)

        batch_run_row = QHBoxLayout()
        self.batch_run_btn = QPushButton("Run Batch & Build Master CSV")
        self.batch_run_btn.setMinimumHeight(32)
        self.batch_run_btn.setStyleSheet(
            "QPushButton { background-color: #059669; color: white; font-weight: bold; padding: 6px 16px; border-radius: 4px; }"
            "QPushButton:hover { background-color: #047857; }"
        )
        self.batch_progress = QProgressBar()
        self.batch_progress.setValue(0)
        self.batch_progress.setVisible(False)
        batch_run_row.addWidget(self.batch_run_btn)
        batch_run_row.addWidget(self.batch_progress, stretch=1)
        batch_layout.addLayout(batch_run_row)

        self.tabs.addTab(batch_tab, "Batch & Build Master CSV (Multi-Year)")

        # Tab 3: About (GeoSpatial Coding Lab — Ankur Verma)
        about_tab = QWidget()
        about_layout = QVBoxLayout(about_tab)
        about_layout.setContentsMargins(14, 10, 14, 10)
        about_layout.setSpacing(10)

        card = QFrame()
        card.setStyleSheet("""
            QFrame {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffffff, stop:1 #f8fafc);
                border: 1px solid #cbd5e1;
                border-radius: 10px;
                padding: 10px;
            }
        """)
        c_layout = QVBoxLayout(card)
        c_layout.setSpacing(6)
        c_layout.setAlignment(Qt.AlignCenter)

        photo_path = os.path.join(assets_dir, "author_avatar.png")
        if not os.path.exists(photo_path):
            photo_path = os.path.join(assets_dir, "author_photo.jpg")
        if os.path.exists(photo_path):
            photo_lbl = QLabel()
            photo_pix = QPixmap(photo_path).scaled(92, 92, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            photo_lbl.setPixmap(photo_pix)
            photo_lbl.setAlignment(Qt.AlignCenter)
            photo_lbl.setStyleSheet("border: none; background: transparent;")
            c_layout.addWidget(photo_lbl)

        name_lbl = QLabel("Ankur Verma")
        name_lbl.setStyleSheet("font-size: 15px; font-weight: 800; color: #0f172a; border: none; background: transparent;")
        name_lbl.setAlignment(Qt.AlignCenter)
        c_layout.addWidget(name_lbl)

        org_lbl = QLabel("GeoSpatial Coding Lab  •  v1.0.0 (MIT License)")
        org_lbl.setStyleSheet("font-size: 11px; font-weight: bold; color: #2563eb; border: none; background: transparent;")
        org_lbl.setAlignment(Qt.AlignCenter)
        c_layout.addWidget(org_lbl)

        desc_lbl = QLabel(
            "Dedicated to GIS automation, Python for geospatial workflows, and smart mapping tools.\n"
            "Email: ankurverma7496824037@gmail.com"
        )
        desc_lbl.setStyleSheet("font-size: 11px; color: #475569; border: none; background: transparent;")
        desc_lbl.setWordWrap(True)
        desc_lbl.setAlignment(Qt.AlignCenter)
        c_layout.addWidget(desc_lbl)

        about_layout.addWidget(card)

        links_label = QLabel("Connect & Follow GeoSpatial Coding Lab:")
        links_label.setStyleSheet("font-size: 11px; font-weight: bold; color: #334155;")
        about_layout.addWidget(links_label)

        def open_url(url: str) -> None:
            try:
                webbrowser.open_new_tab(url)
            except Exception:
                from qgis.PyQt.QtGui import QDesktopServices
                QDesktopServices.openUrl(QUrl(url))

        links_layout = QHBoxLayout()
        links_layout.setSpacing(8)

        yt_btn = QPushButton(" YouTube")
        yt_icon = os.path.join(assets_dir, "icon_youtube.png")
        if os.path.exists(yt_icon):
            yt_btn.setIcon(QIcon(yt_icon))
        yt_btn.setMinimumHeight(34)
        yt_btn.setCursor(Qt.PointingHandCursor)
        yt_btn.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ef4444, stop:1 #dc2626);
                color: white; font-weight: bold; font-size: 11px;
                border: 1px solid #b91c1c; border-bottom: 3px solid #991b1b;
                border-radius: 6px; padding: 4px 10px;
            }
            QPushButton:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #f87171, stop:1 #ef4444); }
        """)
        yt_btn.clicked.connect(lambda: open_url("https://youtube.com/@ankur77383?si=Mbk6wqpp8KsIzXIE"))
        links_layout.addWidget(yt_btn)

        li_btn = QPushButton(" LinkedIn")
        li_icon = os.path.join(assets_dir, "icon_linkedin.png")
        if os.path.exists(li_icon):
            li_btn.setIcon(QIcon(li_icon))
        li_btn.setMinimumHeight(34)
        li_btn.setCursor(Qt.PointingHandCursor)
        li_btn.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #0284c7, stop:1 #0369a1);
                color: white; font-weight: bold; font-size: 11px;
                border: 1px solid #075985; border-bottom: 3px solid #0c4a6e;
                border-radius: 6px; padding: 4px 10px;
            }
            QPushButton:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #38bdf8, stop:1 #0284c7); }
        """)
        li_btn.clicked.connect(lambda: open_url("https://www.linkedin.com/in/ankur-verma-748449376"))
        links_layout.addWidget(li_btn)

        web_btn = QPushButton(" Website")
        web_icon = os.path.join(assets_dir, "icon_web.png")
        if os.path.exists(web_icon):
            web_btn.setIcon(QIcon(web_icon))
        web_btn.setMinimumHeight(34)
        web_btn.setCursor(Qt.PointingHandCursor)
        web_btn.setStyleSheet("""
            QPushButton {
                background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #10b981, stop:1 #059669);
                color: white; font-weight: bold; font-size: 11px;
                border: 1px solid #047857; border-bottom: 3px solid #065f46;
                border-radius: 6px; padding: 4px 10px;
            }
            QPushButton:hover { background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #34d399, stop:1 #10b981); }
        """)
        web_btn.clicked.connect(lambda: open_url("https://ankurverma8295077383-star.github.io/_GIS_SOURCE_SITE_ANKUR_VERMA/"))
        links_layout.addWidget(web_btn)

        about_layout.addLayout(links_layout)
        self.tabs.addTab(about_tab, "About — GeoSpatial Coding Lab")

        main_layout.addWidget(self.tabs)

        # Satellite & Pixel Resolution Group
        self.sat_group = QGroupBox("Satellite & Pixel Size")
        sat_layout = QFormLayout(self.sat_group)
        sat_layout.setVerticalSpacing(5)

        self.preset_combo = QComboBox()
        for preset in SATELLITE_PRESETS:
            self.preset_combo.addItem(preset.label, preset.key)
        sat_layout.addRow("Satellite Preset:", self.preset_combo)

        px_row = QHBoxLayout()
        self.px_width_spin = QDoubleSpinBox()
        self.px_width_spin.setRange(0.01, 100000.0)
        self.px_width_spin.setDecimals(3)
        self.px_width_spin.setSuffix(" m")

        self.px_height_spin = QDoubleSpinBox()
        self.px_height_spin.setRange(0.01, 100000.0)
        self.px_height_spin.setDecimals(3)
        self.px_height_spin.setSuffix(" m")

        self.px_area_label = QLabel("1 pixel = 900.00 m²")
        font = QFont()
        font.setBold(True)
        self.px_area_label.setFont(font)

        px_row.addWidget(QLabel("Width:"))
        px_row.addWidget(self.px_width_spin)
        px_row.addWidget(QLabel("Height:"))
        px_row.addWidget(self.px_height_spin)
        px_row.addWidget(self.px_area_label)
        px_row.addStretch()
        sat_layout.addRow("Pixel Size:", px_row)
        main_layout.addWidget(self.sat_group)

        # Reclassification & RAT Options Group
        self.rat_group = QGroupBox("Reclassify & Raster Attribute Table (RAT)")
        rat_layout = QVBoxLayout(self.rat_group)
        rat_layout.setSpacing(5)

        mode_row = QHBoxLayout()
        mode_row.addWidget(QLabel("Reclassify Mode:"))
        self.reclass_combo = QComboBox()
        self.reclass_combo.addItem("Auto (use Count if present; else round/int & build RAT)", "auto_int")
        self.reclass_combo.addItem("None (read existing Count field only)", "none")
        self.reclass_combo.addItem("Equal Interval Classes", "equal_interval")
        self.reclass_combo.addItem("Custom Min–Max Table", "custom_table")
        mode_row.addWidget(self.reclass_combo, stretch=1)

        self.equal_classes_label = QLabel("Classes:")
        self.equal_classes_spin = QSpinBox()
        self.equal_classes_spin.setRange(2, 256)
        self.equal_classes_spin.setValue(5)
        mode_row.addWidget(self.equal_classes_label)
        mode_row.addWidget(self.equal_classes_spin)
        rat_layout.addLayout(mode_row)

        # Custom Reclassify Table (hidden unless custom_table selected)
        self.custom_widget = QWidget()
        custom_layout = QVBoxLayout(self.custom_widget)
        custom_layout.setContentsMargins(0, 4, 0, 4)
        self.custom_table = QTableWidget(2, 4)
        self.custom_table.setHorizontalHeaderLabels(["Min Value", "Max Value", "New Class ID", "Class Name"])
        self.custom_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.custom_table.setMaximumHeight(120)
        self._populate_default_custom_rows()
        custom_layout.addWidget(self.custom_table)

        custom_btn_row = QHBoxLayout()
        self.add_rule_btn = QPushButton("+ Add Rule")
        self.del_rule_btn = QPushButton("- Remove Selected")
        custom_btn_row.addWidget(self.add_rule_btn)
        custom_btn_row.addWidget(self.del_rule_btn)
        custom_btn_row.addStretch()
        custom_layout.addLayout(custom_btn_row)
        rat_layout.addWidget(self.custom_widget)

        chk_row = QHBoxLayout()
        self.build_rat_chk = QCheckBox("Build RAT (Value & Count) if missing")
        self.build_rat_chk.setChecked(True)
        self.write_area_rat_chk = QCheckBox("Write Area columns to RAT")
        self.write_area_rat_chk.setChecked(True)
        self.add_to_map_chk = QCheckBox("Add new/clipped/reclassified raster to QGIS Layers")
        self.add_to_map_chk.setChecked(True)
        chk_row.addWidget(self.build_rat_chk)
        chk_row.addWidget(self.write_area_rat_chk)
        chk_row.addWidget(self.add_to_map_chk)
        rat_layout.addLayout(chk_row)

        out_row = QHBoxLayout()
        out_row.addWidget(QLabel("Output Reclassified Raster (optional):"))
        self.out_path_edit = QLineEdit()
        self.out_path_edit.setPlaceholderText("Auto (<input>_reclass.tif) when reclassifying")
        self.out_browse_btn = QPushButton("Save As...")
        out_row.addWidget(self.out_path_edit, stretch=1)
        out_row.addWidget(self.out_browse_btn)
        rat_layout.addLayout(out_row)
        main_layout.addWidget(self.rat_group)

        # Area Units Group
        self.unit_group = QGroupBox("Area Units")
        unit_layout = QHBoxLayout(self.unit_group)
        self.unit_checks = {}
        for unit in AREA_UNITS:
            chk = QCheckBox(unit.label)
            if unit.key in ("km2", "ha"):
                chk.setChecked(True)
            self.unit_checks[unit.key] = chk
            unit_layout.addWidget(chk)

        self.pct_chk = QCheckBox("Include %")
        self.pct_chk.setChecked(True)
        unit_layout.addWidget(self.pct_chk)
        main_layout.addWidget(self.unit_group)

        # Results Table
        self.res_group = QGroupBox("Results")
        res_layout = QVBoxLayout(self.res_group)
        self.result_table = QTableWidget(0, 4)
        self.result_table.setAlternatingRowColors(True)
        self.result_table.setEditTriggers(QTableWidget.NoEditTriggers)
        self.result_table.setMinimumHeight(140)
        self.result_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        res_layout.addWidget(self.result_table)

        self.compare_label = QLabel("")
        self.compare_label.setWordWrap(True)
        self.compare_label.setVisible(False)
        self.compare_label.setStyleSheet(
            "padding: 6px 8px; border-radius: 4px; background-color: #eff6ff; "
            "border: 1px solid #bfdbfe; color: #1e3a8a; font-weight: bold;"
        )
        res_layout.addWidget(self.compare_label)
        main_layout.addWidget(self.res_group, stretch=1)

        scroll_area.setWidget(scroll_content)
        outer_layout.addWidget(scroll_area, stretch=1)

        # Pinned Bottom Action Buttons (always visible)
        btn_row = QHBoxLayout()
        self.calc_btn = QPushButton("Calculate Area")
        self.calc_btn.setMinimumHeight(34)
        self.calc_btn.setStyleSheet(
            "QPushButton { background-color: #2563eb; color: white; font-weight: bold; padding: 6px 16px; border-radius: 4px; }"
            "QPushButton:hover { background-color: #1d4ed8; }"
        )
        self.export_csv_btn = QPushButton("Export CSV...")
        self.export_csv_btn.setEnabled(False)
        self.copy_btn = QPushButton("Copy Table")
        self.copy_btn.setEnabled(False)
        self.close_btn = QPushButton("Close")

        btn_row.addWidget(self.calc_btn)
        btn_row.addWidget(self.export_csv_btn)
        btn_row.addWidget(self.copy_btn)
        btn_row.addStretch()
        btn_row.addWidget(self.close_btn)
        outer_layout.addLayout(btn_row)

    def _populate_default_custom_rows(self) -> None:
        defaults = [
            ("0", "10", "1", "Class 1"),
            ("11", "50", "2", "Class 2"),
        ]
        for r, row_vals in enumerate(defaults):
            for c, val in enumerate(row_vals):
                self.custom_table.setItem(r, c, QTableWidgetItem(val))

    def _connect_signals(self) -> None:
        self.layer_combo.layerChanged.connect(self._on_layer_combo_changed)
        self.browse_btn.clicked.connect(self._on_browse_input)
        self.band_spin.valueChanged.connect(self._refresh_raster_info)
        self.file_path_edit.editingFinished.connect(self._refresh_raster_info)

        self.boundary_combo.layerChanged.connect(self._on_boundary_combo_changed)
        self.boundary_browse_btn.clicked.connect(self._on_browse_boundary)

        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        self.px_width_spin.valueChanged.connect(self._update_pixel_area_label)
        self.px_height_spin.valueChanged.connect(self._update_pixel_area_label)

        self.reclass_combo.currentIndexChanged.connect(self._on_reclass_mode_changed)
        self.add_rule_btn.clicked.connect(self._on_add_rule)
        self.del_rule_btn.clicked.connect(self._on_remove_rule)
        self.out_browse_btn.clicked.connect(self._on_browse_output)

        self.calc_btn.clicked.connect(self._on_calculate)
        self.export_csv_btn.clicked.connect(self._on_export_csv)
        self.copy_btn.clicked.connect(self._on_copy_table)
        self.close_btn.clicked.connect(self.close)

        # Batch tab signals
        self.batch_add_rasters_btn.clicked.connect(self._on_batch_add_rasters)
        self.batch_add_qgis_btn.clicked.connect(self._on_batch_add_qgis)
        self.batch_set_bnd_btn.clicked.connect(self._on_batch_set_boundary)
        self.batch_apply_all_bnd_btn.clicked.connect(self._on_batch_apply_all_boundary)
        self.batch_remove_btn.clicked.connect(self._on_batch_remove)
        self.batch_clear_btn.clicked.connect(self._on_batch_clear)
        self.master_csv_browse_btn.clicked.connect(self._on_browse_master_csv)
        self.batch_run_btn.clicked.connect(self._on_run_batch)
        self.tabs.currentChanged.connect(self._on_tab_changed)

    def _on_tab_changed(self, idx: int) -> None:
        is_about = idx == 2
        self.sat_group.setVisible(not is_about)
        self.rat_group.setVisible(not is_about)
        self.unit_group.setVisible(not is_about)
        self.res_group.setVisible(not is_about)
        self.calc_btn.setVisible(idx == 0)
        self.export_csv_btn.setVisible(not is_about)
        self.copy_btn.setVisible(not is_about)

        # Keep QTabWidget height tight to the active tab so no blank gap appears
        current_widget = self.tabs.widget(idx)
        if current_widget is not None:
            tab_bar_h = self.tabs.tabBar().sizeHint().height()
            content_h = current_widget.sizeHint().height()
            self.tabs.setMaximumHeight(tab_bar_h + content_h + 14)

    def _on_layer_combo_changed(self, layer) -> None:
        if layer is not None:
            self.file_path_edit.setText(layer.source().split("|")[0])
        self._refresh_raster_info()

    def _on_boundary_combo_changed(self, layer) -> None:
        if layer is not None:
            self.boundary_path_edit.setText(layer.source().split("|")[0])
            self.clip_boundary_chk.setChecked(True)
        else:
            self.boundary_path_edit.clear()
            self.clip_boundary_chk.setChecked(False)

    def _on_browse_boundary(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Boundary Polygon File",
            "",
            "Vector Files (*.shp *.gpkg *.geojson *.kml);;All Files (*)",
        )
        if path:
            self.boundary_path_edit.setText(path)
            self.clip_boundary_chk.setChecked(True)

    def _on_browse_input(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Raster File",
            "",
            "Raster Files (*.tif *.tiff *.img *.vrt *.asc);;All Files (*)",
        )
        if path:
            self.file_path_edit.setText(path)
            self._refresh_raster_info()

    def _on_browse_output(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Reclassified Raster",
            "",
            "GeoTIFF (*.tif)",
        )
        if path:
            self.out_path_edit.setText(path)

    def _refresh_raster_info(self) -> None:
        path = self.file_path_edit.text().strip()
        if not path:
            layer = self.layer_combo.currentLayer()
            if layer is not None:
                path = layer.source().split("|")[0]
                self.file_path_edit.setText(path)

        if not path or not os.path.exists(path):
            self._current_info = None
            self.info_label.setText("No valid raster file selected.")
            return

        try:
            info = inspect_raster(path, self.band_spin.value())
            self._current_info = info
            self.band_spin.setMaximum(max(1, info.band_count))

            rat_msg = (
                f"RAT Count field found ('{info.count_field_name}', {info.rat_row_count} rows)"
                if info.has_count_field
                else "Count field MISSING — will Reclassify/Count & Build RAT"
            )
            px_msg = (
                f"{info.pixel_size_x:.2f} × {info.pixel_size_y:.2f} {'m' if info.crs_unit_is_meters else 'deg/unit'}"
                if info.pixel_size_x and info.pixel_size_y
                else "Unknown"
            )
            self.info_label.setText(
                f"Size: {info.width}×{info.height} px | Type: {info.data_type} | "
                f"CRS Pixel: {px_msg}\nRAT Status: {rat_msg}"
            )
            if self.preset_combo.currentData() == "auto":
                self._apply_auto_pixel_size()
        except Exception as exc:
            self._current_info = None
            self.info_label.setText(f"Error inspecting raster: {exc}")

    def _apply_auto_pixel_size(self) -> None:
        if self._current_info and self._current_info.crs_unit_is_meters:
            if self._current_info.pixel_size_x and self._current_info.pixel_size_y:
                self.px_width_spin.setValue(self._current_info.pixel_size_x)
                self.px_height_spin.setValue(self._current_info.pixel_size_y)

    def _on_preset_changed(self) -> None:
        key = self.preset_combo.currentData()
        preset = PRESET_BY_KEY.get(key)
        if not preset:
            return

        is_editable = key in ("custom", "auto")
        self.px_width_spin.setEnabled(key == "custom")
        self.px_height_spin.setEnabled(key == "custom")

        if key == "auto":
            self._apply_auto_pixel_size()
        elif not is_editable:
            self.px_width_spin.setValue(preset.pixel_width_m)
            self.px_height_spin.setValue(preset.pixel_height_m)
        self._update_pixel_area_label()

    def _update_pixel_area_label(self) -> None:
        area_m2 = self.px_width_spin.value() * self.px_height_spin.value()
        self.px_area_label.setText(f"1 pixel = {area_m2:,.2f} m²")

    def _on_reclass_mode_changed(self) -> None:
        mode = self.reclass_combo.currentData()
        self.equal_classes_label.setVisible(mode == "equal_interval")
        self.equal_classes_spin.setVisible(mode == "equal_interval")
        self.custom_widget.setVisible(mode == "custom_table")

    def _on_add_rule(self) -> None:
        r = self.custom_table.rowCount()
        self.custom_table.insertRow(r)
        self.custom_table.setItem(r, 0, QTableWidgetItem("0"))
        self.custom_table.setItem(r, 1, QTableWidgetItem("0"))
        self.custom_table.setItem(r, 2, QTableWidgetItem(str(r + 1)))
        self.custom_table.setItem(r, 3, QTableWidgetItem(f"Class {r + 1}"))

    def _on_remove_rule(self) -> None:
        rows = sorted({idx.row() for idx in self.custom_table.selectedIndexes()}, reverse=True)
        for r in rows:
            self.custom_table.removeRow(r)

    def _read_custom_rules(self) -> List[ReclassRule]:
        rules: List[ReclassRule] = []
        for r in range(self.custom_table.rowCount()):
            min_item = self.custom_table.item(r, 0)
            max_item = self.custom_table.item(r, 1)
            val_item = self.custom_table.item(r, 2)
            lbl_item = self.custom_table.item(r, 3)
            if not (min_item and max_item and val_item):
                continue
            rules.append(
                ReclassRule(
                    min_val=float(min_item.text()),
                    max_val=float(max_item.text()),
                    new_val=int(val_item.text()),
                    label=lbl_item.text().strip() if lbl_item else "",
                )
            )
        return rules

    def _selected_units(self) -> List[str]:
        return [key for key, chk in self.unit_checks.items() if chk.isChecked()]

    def _on_calculate(self) -> None:
        path = self.file_path_edit.text().strip()
        if not path or not os.path.exists(path):
            QMessageBox.warning(self, "Missing Input", "Please select a valid raster file.")
            return

        unit_keys = self._selected_units()
        if not unit_keys:
            QMessageBox.warning(self, "No Unit Selected", "Please select at least one area unit.")
            return

        if self.preset_combo.currentData() == "auto" and self._current_info and not self._current_info.crs_unit_is_meters:
            QMessageBox.warning(
                self,
                "Projected CRS Required for Auto",
                "The raster CRS is not in meters (e.g. geographic lat/lon). "
                "Please select a Satellite Preset (Landsat 30m, Sentinel-2 10m, etc.) or Custom pixel size.",
            )
            return

        pixel_area_m2 = self.px_width_spin.value() * self.px_height_spin.value()
        mode = self.reclass_combo.currentData()
        custom_rules = self._read_custom_rules() if mode == "custom_table" else None
        out_path = self.out_path_edit.text().strip() or None
        boundary_path = self.boundary_path_edit.text().strip() or None
        clip_to_boundary = self.clip_boundary_chk.isChecked() and bool(boundary_path)
        exclude_values = [0] if self.exclude_zero_chk.isChecked() else None

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            result = calculate_raster_area(
                raster_path=path,
                pixel_area_m2=pixel_area_m2,
                unit_keys=unit_keys,
                band_index=self.band_spin.value(),
                reclass_mode=mode,
                build_rat_if_missing=self.build_rat_chk.isChecked(),
                write_area_to_rat=self.write_area_rat_chk.isChecked(),
                equal_classes=self.equal_classes_spin.value(),
                custom_rules=custom_rules,
                output_raster_path=out_path,
                boundary_path=boundary_path,
                clip_to_boundary=clip_to_boundary,
                exclude_values=exclude_values,
            )
        except Exception as exc:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Calculation Error", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()

        self._last_result = result
        self._populate_results_table(result, unit_keys)
        self._update_boundary_comparison(result, unit_keys, boundary_path)
        self.export_csv_btn.setEnabled(True)
        self.copy_btn.setEnabled(True)

        if result.output_raster_path and self.add_to_map_chk.isChecked():
            layer_name = os.path.splitext(os.path.basename(result.output_raster_path))[0]
            rlayer = QgsRasterLayer(result.output_raster_path, layer_name)
            if rlayer.isValid():
                QgsProject.instance().addMapLayer(rlayer)

        self._refresh_raster_info()

    def _compute_boundary_area_m2(self, boundary_path: str) -> Optional[float]:
        vlayer = self.boundary_combo.currentLayer()
        if vlayer is None or vlayer.source().split("|")[0] != boundary_path:
            vlayer = QgsVectorLayer(boundary_path, "boundary_tmp", "ogr")
        if not vlayer or not vlayer.isValid():
            return None

        da = QgsDistanceArea()
        da.setSourceCrs(vlayer.crs(), QgsProject.instance().transformContext())
        da.setEllipsoid(QgsProject.instance().ellipsoid() or "WGS84")

        total_m2 = 0.0
        for feat in vlayer.getFeatures():
            geom = feat.geometry()
            if geom and not geom.isEmpty():
                total_m2 += da.measureArea(geom)
        return total_m2

    # --- Batch & Master CSV Handlers ---

    def _append_batch_row(self, raster_path: str, band: int = 1, boundary_path: str = "") -> None:
        r = self.batch_table.rowCount()
        self.batch_table.insertRow(r)
        label = guess_year_or_label(raster_path, r + 1)
        self.batch_table.setItem(r, 0, QTableWidgetItem(label))
        r_item = QTableWidgetItem(raster_path)
        r_item.setFlags(r_item.flags() & ~Qt.ItemIsEditable)
        self.batch_table.setItem(r, 1, r_item)
        self.batch_table.setItem(r, 2, QTableWidgetItem(str(band)))
        self.batch_table.setItem(r, 3, QTableWidgetItem(boundary_path))

    def _on_batch_add_rasters(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "Select Multiple Raster Files (e.g., Multi-Year)",
            "",
            "Raster Files (*.tif *.tiff *.img *.vrt *.asc);;All Files (*)",
        )
        for p in paths:
            self._append_batch_row(p)

    def _on_batch_add_qgis(self) -> None:
        added = 0
        for layer in QgsProject.instance().mapLayers().values():
            if isinstance(layer, QgsRasterLayer):
                self._append_batch_row(layer.source().split("|")[0])
                added += 1
        if added == 0:
            QMessageBox.information(self, "No Raster Layers", "No raster layers are currently open in QGIS.")

    def _on_batch_set_boundary(self) -> None:
        rows = sorted({idx.row() for idx in self.batch_table.selectedIndexes()})
        if not rows:
            QMessageBox.information(self, "Select Row", "Please select a row in the batch table first.")
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Boundary Polygon File",
            "",
            "Vector Files (*.shp *.gpkg *.geojson *.kml);;All Files (*)",
        )
        if path:
            for r in rows:
                self.batch_table.setItem(r, 3, QTableWidgetItem(path))

    def _on_batch_apply_all_boundary(self) -> None:
        if self.batch_table.rowCount() == 0:
            QMessageBox.information(self, "Empty Table", "Add raster files to the batch table first.")
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Shared Boundary Polygon File for All Rows",
            "",
            "Vector Files (*.shp *.gpkg *.geojson *.kml);;All Files (*)",
        )
        if path:
            for r in range(self.batch_table.rowCount()):
                self.batch_table.setItem(r, 3, QTableWidgetItem(path))

    def _on_batch_remove(self) -> None:
        rows = sorted({idx.row() for idx in self.batch_table.selectedIndexes()}, reverse=True)
        for r in rows:
            self.batch_table.removeRow(r)

    def _on_batch_clear(self) -> None:
        self.batch_table.setRowCount(0)

    def _on_browse_master_csv(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Save Master CSV File",
            "Master_Area_Change.csv",
            "CSV Files (*.csv)",
        )
        if path:
            self.master_csv_edit.setText(path)

    def _on_run_batch(self) -> None:
        row_count = self.batch_table.rowCount()
        if row_count == 0:
            QMessageBox.warning(self, "No Rasters", "Add at least one raster to the batch table.")
            return

        unit_keys = self._selected_units()
        if not unit_keys:
            QMessageBox.warning(self, "No Unit Selected", "Select at least one area unit.")
            return

        master_csv = self.master_csv_edit.text().strip()
        if not master_csv:
            master_csv, _ = QFileDialog.getSaveFileName(
                self,
                "Save Master CSV File",
                "Master_Area_Change.csv",
                "CSV Files (*.csv)",
            )
            if not master_csv:
                return
            self.master_csv_edit.setText(master_csv)

        jobs: List[BatchJobItem] = []
        for r in range(row_count):
            lbl = self.batch_table.item(r, 0).text().strip() or f"Item {r + 1}"
            r_path = self.batch_table.item(r, 1).text().strip()
            band_txt = self.batch_table.item(r, 2).text().strip()
            bnd_path = self.batch_table.item(r, 3).text().strip() or None
            band_idx = int(band_txt) if band_txt.isdigit() else 1
            bnd_area_m2 = self._compute_boundary_area_m2(bnd_path) if bnd_path else None
            jobs.append(
                BatchJobItem(
                    label=lbl,
                    raster_path=r_path,
                    band_index=band_idx,
                    boundary_path=bnd_path,
                    boundary_area_m2=bnd_area_m2,
                )
            )

        pixel_area_m2 = self.px_width_spin.value() * self.px_height_spin.value()
        mode = self.reclass_combo.currentData()
        custom_rules = self._read_custom_rules() if mode == "custom_table" else None
        exclude_values = [0] if self.batch_exclude_zero_chk.isChecked() else None

        self.batch_progress.setVisible(True)
        self.batch_progress.setMaximum(len(jobs))
        self.batch_progress.setValue(0)

        def on_progress(done: int, total: int, msg: str) -> None:
            self.batch_progress.setValue(done)
            self.batch_progress.setFormat(f"{msg} (%p%)")
            QApplication.processEvents()

        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            batch_results = run_batch_and_build_master(
                jobs=jobs,
                pixel_area_m2=pixel_area_m2,
                unit_keys=unit_keys,
                output_csv_path=master_csv,
                reclass_mode=mode,
                build_rat_if_missing=self.build_rat_chk.isChecked(),
                write_area_to_rat=self.write_area_rat_chk.isChecked(),
                equal_classes=self.equal_classes_spin.value(),
                custom_rules=custom_rules,
                clip_to_boundary=self.batch_clip_chk.isChecked(),
                exclude_values=exclude_values,
                progress_callback=on_progress,
            )
        except Exception as exc:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, "Batch Error", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()

        self._populate_batch_summary_table(batch_results, unit_keys)
        if self.add_to_map_chk.isChecked():
            for br in batch_results:
                if br.area_result.output_raster_path:
                    lname = os.path.splitext(os.path.basename(br.area_result.output_raster_path))[0]
                    rlayer = QgsRasterLayer(br.area_result.output_raster_path, lname)
                    if rlayer.isValid():
                        QgsProject.instance().addMapLayer(rlayer)

        QMessageBox.information(
            self,
            "Master CSV Built",
            f"Processed {len(batch_results)} raster(s) and saved Master CSV to:\n{master_csv}",
        )

    def _populate_batch_summary_table(self, batch_results, unit_keys: List[str]) -> None:
        primary_key = "km2" if "km2" in unit_keys else unit_keys[0]
        unit = UNIT_BY_KEY[primary_key]
        headers = [
            "Year / Label",
            "Total Pixels",
            f"Raster Area ({unit.short_label})",
            f"Boundary Area ({unit.short_label})",
            f"Diff vs Boundary ({unit.short_label})",
            f"Change vs Prev ({unit.short_label})",
        ]
        self.result_table.clear()
        self.result_table.setColumnCount(len(headers))
        self.result_table.setHorizontalHeaderLabels(headers)
        self.result_table.setRowCount(len(batch_results))

        prev_val: Optional[float] = None
        for r, br in enumerate(batch_results):
            r_area = br.area_result.total_areas[primary_key]
            if br.job.boundary_area_m2 and br.job.boundary_area_m2 > 0:
                b_area = unit.from_m2(br.job.boundary_area_m2)
                b_str = f"{b_area:,.{unit.decimals}f}"
                diff_str = f"{(r_area - b_area):+,.{unit.decimals}f}"
            else:
                b_str = "-"
                diff_str = "-"

            chg_str = f"{(r_area - prev_val):+,.{unit.decimals}f}" if prev_val is not None else "-"
            prev_val = r_area

            vals = [
                br.job.label,
                f"{br.area_result.total_pixels:,}",
                f"{r_area:,.{unit.decimals}f}",
                b_str,
                diff_str,
                chg_str,
            ]
            for c, txt in enumerate(vals):
                item = QTableWidgetItem(txt)
                if c > 0:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.result_table.setItem(r, c, item)

        self.compare_label.setVisible(False)
        self.export_csv_btn.setEnabled(True)
        self.copy_btn.setEnabled(True)

    def _update_boundary_comparison(
        self,
        result: AreaCalculationResult,
        unit_keys: List[str],
        boundary_path: Optional[str],
    ) -> None:
        if not boundary_path or not os.path.exists(boundary_path):
            self.compare_label.setVisible(False)
            return

        bnd_m2 = self._compute_boundary_area_m2(boundary_path)
        if bnd_m2 is None or bnd_m2 <= 0:
            self.compare_label.setVisible(False)
            return

        primary_key = "km2" if "km2" in unit_keys else unit_keys[0]
        unit = UNIT_BY_KEY[primary_key]
        raster_val = result.total_areas[primary_key]
        bnd_val = unit.from_m2(bnd_m2)
        diff = raster_val - bnd_val
        diff_pct = (diff / bnd_val) * 100.0 if bnd_val > 0 else 0.0

        hint = ""
        if (
            self._current_info
            and self._current_info.crs_unit_is_meters
            and self.preset_combo.currentData() != "auto"
            and abs(diff_pct) > 2.0
        ):
            hint = (
                "  |  Tip: Raster CRS pixel size differs from preset; "
                "try 'Auto-detect from Raster CRS' for closer match."
            )

        self.compare_label.setText(
            f"Boundary Comparison ({unit.short_label}):  "
            f"Raster = {raster_val:,.{unit.decimals}f} {unit.short_label}  |  "
            f"Boundary = {bnd_val:,.{unit.decimals}f} {unit.short_label}  |  "
            f"Diff = {diff:+,.{unit.decimals}f} {unit.short_label} ({diff_pct:+.2f}%)"
            f"{hint}"
        )
        self.compare_label.setVisible(True)

    def _populate_results_table(self, result: AreaCalculationResult, unit_keys: List[str]) -> None:
        include_pct = self.pct_chk.isChecked()
        headers = ["Value", "Class Name", "Count (Pixels)"]
        if include_pct:
            headers.append("%")
        for uk in unit_keys:
            headers.append(f"Area ({UNIT_BY_KEY[uk].short_label})")

        self.result_table.clear()
        self.result_table.setColumnCount(len(headers))
        self.result_table.setHorizontalHeaderLabels(headers)
        self.result_table.setRowCount(len(result.rows) + 1)

        for r, row in enumerate(result.rows):
            vals = [str(row.class_value), row.label, f"{row.count:,}"]
            if include_pct:
                vals.append(f"{row.percent:.2f}%")
            for uk in unit_keys:
                dec = UNIT_BY_KEY[uk].decimals
                vals.append(f"{row.areas[uk]:,.{dec}f}")

            for c, txt in enumerate(vals):
                item = QTableWidgetItem(txt)
                if c != 1:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.result_table.setItem(r, c, item)

        # Total summary row
        total_row_idx = len(result.rows)
        bold_font = QFont()
        bold_font.setBold(True)
        total_vals = ["TOTAL", "All Classes", f"{result.total_pixels:,}"]
        if include_pct:
            total_vals.append("100.00%" if result.total_pixels > 0 else "0.00%")
        for uk in unit_keys:
            dec = UNIT_BY_KEY[uk].decimals
            total_vals.append(f"{result.total_areas[uk]:,.{dec}f}")

        for c, txt in enumerate(total_vals):
            item = QTableWidgetItem(txt)
            item.setFont(bold_font)
            if c != 1:
                item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
            self.result_table.setItem(total_row_idx, c, item)

    def _on_export_csv(self) -> None:
        if not self._last_result:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export Area Table to CSV", "", "CSV Files (*.csv)")
        if not path:
            return

        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            headers = [
                self.result_table.horizontalHeaderItem(c).text()
                for c in range(self.result_table.columnCount())
            ]
            writer.writerow(headers)
            for r in range(self.result_table.rowCount()):
                writer.writerow([
                    self.result_table.item(r, c).text()
                    for c in range(self.result_table.columnCount())
                ])
        QMessageBox.information(self, "Exported", f"Saved area table to:\n{path}")

    def _on_copy_table(self) -> None:
        if self.result_table.rowCount() == 0:
            return
        lines = []
        headers = [
            self.result_table.horizontalHeaderItem(c).text()
            for c in range(self.result_table.columnCount())
        ]
        lines.append("\t".join(headers))
        for r in range(self.result_table.rowCount()):
            lines.append(
                "\t".join(
                    self.result_table.item(r, c).text()
                    for c in range(self.result_table.columnCount())
                )
            )
        QApplication.clipboard().setText("\n".join(lines))
        QMessageBox.information(self, "Copied", "Area table copied to clipboard (ready to paste into Excel).")
