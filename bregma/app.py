"""Bregma - a desktop GUI for planning stereotaxic injections on the Allen CCF.

Pick a target structure, type in the bregma-lambda distance you measured on
the animal, and read off scaled stereotaxic coordinates. Hovering anywhere on
the slice names the structure under the cursor.
"""

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pyqtgraph as pg
from PySide6 import QtCore, QtGui, QtWidgets

from . import APP_NAME, __version__
from . import store
from .atlas_io import Atlas
from .transform import (
    DEFAULT_BL_REFERENCE_MM,
    DEFAULT_BREGMA_AP_UM,
    DEFAULT_BREGMA_DV_UM,
    StereotaxicFrame,
)

pg.setConfigOptions(imageAxisOrder="row-major", antialias=True)

ACCENT = "#2bb3a3"
MASK_RGB = (255, 170, 60)
SITE_COLUMNS = [
    "label",
    "structure",
    "ap_bregma_mm",
    "ap_lambda_mm",
    "ml_mm",
    "ml_side",
    "dv_surface_mm",
    "dv_bregma_mm",
    "bregma_lambda_mm",
]


def _mask_to_rgba(mask: np.ndarray, alpha: int = 110) -> np.ndarray:
    rgba = np.zeros((*mask.shape, 4), dtype=np.uint8)
    rgba[mask, 0], rgba[mask, 1], rgba[mask, 2] = MASK_RGB
    rgba[mask, 3] = alpha
    return rgba


class SliceView(QtWidgets.QWidget):
    """One grayscale slice with a structure overlay, a marker and hover reporting."""

    hovered = QtCore.Signal(int, int)  # (col, row) in voxel indices
    clicked = QtCore.Signal(int, int)

    def __init__(self, title: str):
        super().__init__()
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        caption = QtWidgets.QLabel(title)
        caption.setStyleSheet("font-weight: 600; color: #ddd; padding: 2px 4px;")
        layout.addWidget(caption)

        self.glw = pg.GraphicsLayoutWidget()
        self.view = self.glw.addViewBox(lockAspect=True, enableMenu=False)
        self.view.invertY(True)
        self.view.setMouseEnabled(x=True, y=True)

        self.image = pg.ImageItem()
        self.overlay = pg.ImageItem()
        self.view.addItem(self.image)
        self.view.addItem(self.overlay)

        self.marker = pg.ScatterPlotItem(
            size=13,
            pen=pg.mkPen("#ffffff", width=2),
            brush=pg.mkBrush(255, 70, 70, 220),
            symbol="+",
        )
        self.view.addItem(self.marker)

        self.track = pg.PlotDataItem(pen=pg.mkPen("#ff4646", width=2, style=QtCore.Qt.DashLine))
        self.view.addItem(self.track)

        layout.addWidget(self.glw)

        self.glw.scene().sigMouseMoved.connect(self._on_move)
        self.glw.scene().sigMouseClicked.connect(self._on_click)

    def _to_voxel(self, scene_pos) -> tuple[int, int] | None:
        if not self.view.sceneBoundingRect().contains(scene_pos):
            return None
        p = self.view.mapSceneToView(scene_pos)
        img = self.image.image
        if img is None:
            return None
        col, row = int(np.floor(p.x())), int(np.floor(p.y()))
        if 0 <= row < img.shape[0] and 0 <= col < img.shape[1]:
            return col, row
        return None

    def _on_move(self, pos):
        v = self._to_voxel(pos)
        if v:
            self.hovered.emit(*v)

    def _on_click(self, event):
        if event.button() != QtCore.Qt.LeftButton:
            return
        v = self._to_voxel(event.scenePos())
        if v:
            self.clicked.emit(*v)

    def set_slice(self, grayscale: np.ndarray, mask: np.ndarray | None):
        self.image.setImage(grayscale, levels=(0.0, 1.0), autoLevels=False)
        if mask is None or not mask.any():
            self.overlay.clear()
        else:
            self.overlay.setImage(_mask_to_rgba(mask))

    def set_marker(self, col: float | None, row: float | None):
        if col is None or row is None:
            self.marker.setData([], [])
        else:
            self.marker.setData([col + 0.5], [row + 0.5])

    def set_track(self, cols, rows):
        if cols is None:
            self.track.setData([], [])
        else:
            self.track.setData(cols, rows)

    def fit(self):
        self.view.autoRange(padding=0.02)


class MainWindow(QtWidgets.QMainWindow):
    def __init__(self, atlas: Atlas):
        super().__init__()
        self.atlas = atlas
        self.frame = StereotaxicFrame(midline_ml_um=atlas.midline_ml_um)

        self.structure: str | None = None
        self.ap_i = atlas.n_ap // 2
        self.dv_i = atlas.n_dv // 3
        self.ml_i = int(atlas.n_ml * 0.62)
        self.sites: list[dict] = store.load_sites(store.sites_path())
        self._syncing = False       # set while fields are written programmatically

        self.setWindowTitle(f"{APP_NAME} {__version__}  -  {atlas.name}")
        self.resize(1480, 940)
        self._build_ui()
        self._refresh_slices()
        self._refresh_readout()
        self._rebuild_site_table()
        QtCore.QTimer.singleShot(60, self._fit_views)

    # ------------------------------------------------------------------ #
    # construction
    # ------------------------------------------------------------------ #
    def _build_ui(self):
        splitter = QtWidgets.QSplitter(QtCore.Qt.Horizontal)
        splitter.addWidget(self._build_left_panel())
        splitter.addWidget(self._build_center_panel())
        splitter.addWidget(self._build_right_panel())
        splitter.setSizes([280, 760, 420])
        self.setCentralWidget(splitter)

        self.status = self.statusBar()
        self.hover_label = QtWidgets.QLabel("Move the cursor over a slice")
        self.status.addWidget(self.hover_label, 1)

    def _build_left_panel(self) -> QtWidgets.QWidget:
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)

        layout.addWidget(QtWidgets.QLabel("<b>Target structure</b>"))
        self.search_box = QtWidgets.QLineEdit()
        self.search_box.setPlaceholderText("e.g. SUB, subiculum, SCs")
        self.search_box.textChanged.connect(self._on_search)
        layout.addWidget(self.search_box)

        self.structure_list = QtWidgets.QListWidget()
        self.structure_list.itemSelectionChanged.connect(self._on_structure_chosen)
        layout.addWidget(self.structure_list, 1)

        hemi_row = QtWidgets.QHBoxLayout()
        hemi_row.addWidget(QtWidgets.QLabel("Hemisphere"))
        self.hemi_combo = QtWidgets.QComboBox()
        self.hemi_combo.addItems(["left", "right"])
        self.hemi_combo.currentTextChanged.connect(lambda _: self._jump_to_structure())
        hemi_row.addWidget(self.hemi_combo, 1)
        layout.addLayout(hemi_row)

        self.extent_label = QtWidgets.QLabel("-")
        self.extent_label.setWordWrap(True)
        self.extent_label.setStyleSheet("color: #aaa;")
        layout.addWidget(self.extent_label)

        self._populate_structures("")
        return panel

    def _build_center_panel(self) -> QtWidgets.QWidget:
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)

        self.coronal = SliceView("Coronal  -  hover to identify, click to place the site")
        self.coronal.hovered.connect(self._hover_coronal)
        self.coronal.clicked.connect(self._click_coronal)
        layout.addWidget(self.coronal, 3)

        ap_row = QtWidgets.QHBoxLayout()
        ap_row.addWidget(QtWidgets.QLabel("AP slice"))
        self.ap_slider = QtWidgets.QSlider(QtCore.Qt.Horizontal)
        self.ap_slider.setRange(0, self.atlas.n_ap - 1)
        self.ap_slider.setValue(self.ap_i)
        self.ap_slider.valueChanged.connect(self._on_ap_slider)
        ap_row.addWidget(self.ap_slider, 1)
        self.ap_slice_label = QtWidgets.QLabel()
        self.ap_slice_label.setMinimumWidth(170)
        ap_row.addWidget(self.ap_slice_label)
        layout.addLayout(ap_row)

        self.sagittal = SliceView("Sagittal at the current ML  -  check the track")
        self.sagittal.hovered.connect(self._hover_sagittal)
        layout.addWidget(self.sagittal, 2)

        return panel

    def _build_right_panel(self) -> QtWidgets.QWidget:
        panel = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(panel)

        # --- skull measurement ---------------------------------------- #
        skull = QtWidgets.QGroupBox("This animal's skull")
        form = QtWidgets.QFormLayout(skull)
        self.bl_spin = QtWidgets.QDoubleSpinBox()
        self.bl_spin.setRange(2.5, 6.0)
        self.bl_spin.setSingleStep(0.05)
        self.bl_spin.setDecimals(2)
        self.bl_spin.setValue(DEFAULT_BL_REFERENCE_MM)
        self.bl_spin.setSuffix(" mm")
        self.bl_spin.valueChanged.connect(self._on_frame_changed)
        form.addRow("Bregma-lambda measured", self.bl_spin)

        self.bl_ref_spin = QtWidgets.QDoubleSpinBox()
        self.bl_ref_spin.setRange(2.5, 6.0)
        self.bl_ref_spin.setSingleStep(0.01)
        self.bl_ref_spin.setDecimals(2)
        self.bl_ref_spin.setValue(DEFAULT_BL_REFERENCE_MM)
        self.bl_ref_spin.setSuffix(" mm")
        self.bl_ref_spin.valueChanged.connect(self._on_frame_changed)
        form.addRow("Atlas reference B-L", self.bl_ref_spin)

        self.scale_check = QtWidgets.QCheckBox("Apply the scale to ML and DV too")
        self.scale_check.stateChanged.connect(self._on_frame_changed)
        form.addRow(self.scale_check)
        layout.addWidget(skull)

        # --- bregma position in the atlas ----------------------------- #
        origin = QtWidgets.QGroupBox("Bregma in atlas space (approximate)")
        oform = QtWidgets.QFormLayout(origin)
        self.bregma_ap_spin = QtWidgets.QDoubleSpinBox()
        self.bregma_ap_spin.setRange(0, self.atlas.n_ap * self.atlas.res_ap)
        self.bregma_ap_spin.setDecimals(0)
        self.bregma_ap_spin.setSingleStep(25)
        self.bregma_ap_spin.setValue(DEFAULT_BREGMA_AP_UM)
        self.bregma_ap_spin.setSuffix(" um")
        self.bregma_ap_spin.valueChanged.connect(self._on_frame_changed)
        oform.addRow("AP of bregma", self.bregma_ap_spin)

        self.bregma_dv_spin = QtWidgets.QDoubleSpinBox()
        self.bregma_dv_spin.setRange(0, self.atlas.n_dv * self.atlas.res_dv)
        self.bregma_dv_spin.setDecimals(0)
        self.bregma_dv_spin.setSingleStep(25)
        self.bregma_dv_spin.setValue(DEFAULT_BREGMA_DV_UM)
        self.bregma_dv_spin.setSuffix(" um")
        self.bregma_dv_spin.valueChanged.connect(self._on_frame_changed)
        oform.addRow("DV of brain surface at bregma", self.bregma_dv_spin)
        layout.addWidget(origin)

        # --- readout --------------------------------------------------- #
        read = QtWidgets.QGroupBox("Injection coordinates")
        rlay = QtWidgets.QVBoxLayout(read)

        self.here_label = QtWidgets.QLabel("-")
        self.here_label.setWordWrap(True)
        self.here_label.setStyleSheet(f"color: {ACCENT}; font-weight: 600;")
        rlay.addWidget(self.here_label)

        # Each field is one way of naming the same voxel: type into any of
        # them and the marker moves, the rest follow.
        grid = QtWidgets.QFormLayout()
        self.f_ap_bregma = self._coord_spin(-10, 10)
        self.f_ap_lambda = self._coord_spin(-10, 10)
        self.f_ml = self._coord_spin(0, 8)
        self.f_dv_surface = self._coord_spin(-12, 2)
        self.f_dv_bregma = self._coord_spin(-12, 2)

        self.side_combo = QtWidgets.QComboBox()
        self.side_combo.addItems(["left", "right"])
        self.side_combo.currentTextChanged.connect(self._on_field_edited)

        ml_row = QtWidgets.QWidget()
        ml_lay = QtWidgets.QHBoxLayout(ml_row)
        ml_lay.setContentsMargins(0, 0, 0, 0)
        ml_lay.addWidget(self.f_ml, 1)
        ml_lay.addWidget(self.side_combo)

        grid.addRow("AP from bregma", self.f_ap_bregma)
        grid.addRow("AP from lambda", self.f_ap_lambda)
        grid.addRow("ML from midline", ml_row)
        grid.addRow("DV from dura", self.f_dv_surface)
        grid.addRow("DV from bregma", self.f_dv_bregma)
        self.scale_label = QtWidgets.QLabel("1.000")
        self.scale_label.setStyleSheet("color: #999;")
        grid.addRow("AP scale", self.scale_label)
        rlay.addLayout(grid)

        label_row = QtWidgets.QHBoxLayout()
        self.site_label_edit = QtWidgets.QLineEdit()
        self.site_label_edit.setPlaceholderText("label, e.g. m14 left")
        label_row.addWidget(self.site_label_edit, 1)
        add_btn = QtWidgets.QPushButton("Save site")
        add_btn.clicked.connect(self._add_site)
        label_row.addWidget(add_btn)
        rlay.addLayout(label_row)

        btn_row = QtWidgets.QHBoxLayout()
        for text, slot in (
            ("Copy", self._copy_coords),
            ("Copy link", self._copy_link),
        ):
            b = QtWidgets.QPushButton(text)
            b.clicked.connect(slot)
            btn_row.addWidget(b)
        rlay.addLayout(btn_row)
        layout.addWidget(read)

        # --- pipette track --------------------------------------------- #
        track = QtWidgets.QGroupBox("Vertical track from the dura")
        tlay = QtWidgets.QVBoxLayout(track)
        self.track_list = QtWidgets.QTextEdit()
        self.track_list.setReadOnly(True)
        self.track_list.setMaximumHeight(130)
        tlay.addWidget(self.track_list)
        layout.addWidget(track)

        # --- planned sites --------------------------------------------- #
        sites = QtWidgets.QGroupBox("Planned sites")
        slay = QtWidgets.QVBoxLayout(sites)
        self.site_table = QtWidgets.QTableWidget(0, 5)
        self.site_table.setHorizontalHeaderLabels(
            ["Label", "AP (breg)", "AP (lam)", "ML", "DV (surf)"]
        )
        self.site_table.horizontalHeader().setSectionResizeMode(
            QtWidgets.QHeaderView.Stretch
        )
        self.site_table.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectRows)
        self.site_table.cellClicked.connect(self._goto_site)
        slay.addWidget(self.site_table)
        srow = QtWidgets.QHBoxLayout()
        rm_btn = QtWidgets.QPushButton("Remove selected")
        rm_btn.clicked.connect(self._remove_site)
        srow.addWidget(rm_btn)
        exp_btn = QtWidgets.QPushButton("Export CSV")
        exp_btn.clicked.connect(self._export_csv)
        srow.addWidget(exp_btn)
        copy_all_btn = QtWidgets.QPushButton("Copy all")
        copy_all_btn.clicked.connect(self._copy_all)
        srow.addWidget(copy_all_btn)
        slay.addLayout(srow)
        layout.addWidget(sites, 1)

        return panel

    # ------------------------------------------------------------------ #
    # structure list
    # ------------------------------------------------------------------ #
    def _populate_structures(self, query: str):
        self.structure_list.blockSignals(True)
        self.structure_list.clear()
        for hit in self.atlas.search(query):
            item = QtWidgets.QListWidgetItem(f"{hit.acronym}  -  {hit.name}")
            item.setData(QtCore.Qt.UserRole, hit.acronym)
            self.structure_list.addItem(item)
        self.structure_list.blockSignals(False)

    def _on_search(self, text: str):
        self._populate_structures(text)

    def _on_structure_chosen(self):
        items = self.structure_list.selectedItems()
        if not items:
            return
        self.structure = items[0].data(QtCore.Qt.UserRole)
        self._jump_to_structure()

    def _jump_to_structure(self):
        if not self.structure:
            return
        QtWidgets.QApplication.setOverrideCursor(QtCore.Qt.WaitCursor)
        try:
            best = self.atlas.best_slice(self.structure)
            if best is None:
                self.extent_label.setText("Not present in this atlas volume.")
                return
            self.ap_i = best
            prefer_high = self.hemi_combo.currentText() == self.frame.ml_increases_to
            centroid = self.atlas.hemisphere_centroid(
                self.structure, self.ap_i, prefer_high
            )
            if centroid:
                self.dv_i, self.ml_i = centroid
            self._update_extent_label()
        finally:
            QtWidgets.QApplication.restoreOverrideCursor()

        self.ap_slider.blockSignals(True)
        self.ap_slider.setValue(self.ap_i)
        self.ap_slider.blockSignals(False)
        self._refresh_slices()
        self._refresh_readout()
        self._fit_views()

    def _update_extent_label(self):
        extent = self.atlas.ap_extent_um(self.structure)
        if not extent:
            self.extent_label.setText("-")
            return
        a = self.frame.ap_from_bregma(extent[0])
        b = self.frame.ap_from_bregma(extent[1])
        self.extent_label.setText(
            f"<b>{self.structure}</b> spans AP {b:+.2f} to {a:+.2f} mm from bregma. "
            "Scroll the AP slider to pick the part you want; the overlay shows it."
        )

    # ------------------------------------------------------------------ #
    # slices and readout
    # ------------------------------------------------------------------ #
    def _refresh_slices(self):
        mask = (
            self.atlas.slice_mask(self.structure, self.ap_i)
            if self.structure
            else None
        )
        self.coronal.set_slice(self.atlas.display[self.ap_i], mask)
        self.coronal.set_marker(self.ml_i, self.dv_i)

        surface = self.atlas.surface_dv_um(self.ap_i, self.ml_i)
        if surface is not None:
            s_row = surface / self.atlas.res_dv
            self.coronal.set_track(
                [self.ml_i + 0.5, self.ml_i + 0.5], [s_row, self.dv_i + 0.5]
            )
        else:
            self.coronal.set_track(None, None)

        sag_mask = (
            self.atlas.sagittal_mask(self.structure, self.ml_i).T
            if self.structure
            else None
        )
        self.sagittal.set_slice(self.atlas.display[:, :, self.ml_i].T, sag_mask)
        self.sagittal.set_marker(self.ap_i, self.dv_i)

        ap_mm = self.frame.ap_from_bregma(self.ap_i * self.atlas.res_ap)
        self.ap_slice_label.setText(f"#{self.ap_i}   AP {ap_mm:+.2f} mm")

    def _coord_spin(self, lo: float, hi: float) -> QtWidgets.QDoubleSpinBox:
        box = QtWidgets.QDoubleSpinBox()
        box.setRange(lo, hi)
        box.setDecimals(2)
        box.setSingleStep(0.05)
        box.setSuffix(" mm")
        box.setKeyboardTracking(False)      # wait for Enter or focus-out
        box.editingFinished.connect(self._on_field_edited)
        return box

    def _set_fields(self, d: dict):
        """Write the computed values back without retriggering the handlers."""
        self._syncing = True
        try:
            self.f_ap_bregma.setValue(d["ap_bregma_mm"])
            self.f_ap_lambda.setValue(d["ap_lambda_mm"])
            self.f_ml.setValue(d["ml_mm"])
            self.side_combo.setCurrentText(d["ml_side"])
            if d["dv_surface_mm"] is not None:
                self.f_dv_surface.setValue(d["dv_surface_mm"])
            self.f_dv_surface.setEnabled(d["dv_surface_mm"] is not None)
            self.f_dv_bregma.setValue(d["dv_bregma_mm"])
            self.scale_label.setText(f"{d['scale']:.3f}")
        finally:
            self._syncing = False

    def _on_field_edited(self, *_):
        """Move the marker to whichever coordinate the person just typed."""
        if self._syncing:
            return
        sender = self.sender()
        res = self.atlas

        if sender is self.f_ap_bregma:
            self.ap_i = round(
                self.frame.ap_um_from_bregma_mm(self.f_ap_bregma.value())
                / res.res_ap
            )
        elif sender is self.f_ap_lambda:
            ap_mm = self.f_ap_lambda.value() - self.frame.bl_measured_mm
            self.ap_i = round(
                self.frame.ap_um_from_bregma_mm(ap_mm) / res.res_ap
            )
        elif sender in (self.f_ml, self.side_combo):
            self.ml_i = round(
                self.frame.ml_um_from_mm(
                    abs(self.f_ml.value()), self.side_combo.currentText()
                )
                / res.res_ml
            )
        elif sender is self.f_dv_surface:
            surface = self.atlas.surface_dv_um(self.ap_i, self.ml_i)
            if surface is None:
                return
            self.dv_i = round(
                self.frame.dv_um_from_surface_mm(
                    self.f_dv_surface.value(), surface
                )
                / res.res_dv
            )
        elif sender is self.f_dv_bregma:
            self.dv_i = round(
                self.frame.dv_um_from_bregma_mm(self.f_dv_bregma.value())
                / res.res_dv
            )
        else:
            return

        self._clamp()
        self.ap_slider.blockSignals(True)
        self.ap_slider.setValue(self.ap_i)
        self.ap_slider.blockSignals(False)
        self._refresh_slices()
        self._refresh_readout()

    def _clamp(self):
        self.ap_i = max(0, min(self.atlas.n_ap - 1, self.ap_i))
        self.dv_i = max(0, min(self.atlas.n_dv - 1, self.dv_i))
        self.ml_i = max(0, min(self.atlas.n_ml - 1, self.ml_i))

    def _refresh_readout(self):
        ap_um, dv_um, ml_um = self.atlas.index_to_um(self.ap_i, self.dv_i, self.ml_i)
        surface = self.atlas.surface_dv_um(self.ap_i, self.ml_i)
        d = self.frame.describe(ap_um, dv_um, ml_um, surface)
        here = self.atlas.at_index(self.ap_i, self.dv_i, self.ml_i)

        self.here_label.setText(here.label)
        self._set_fields(d)
        self._refresh_track()

    def _refresh_track(self):
        rows = self.atlas.path_structures(self.ap_i, self.ml_i, self.dv_i)
        if not rows:
            self.track_list.setPlainText("The track does not enter the brain here.")
            return
        lines = [
            f"{thick:>5.2f} mm   {hit.acronym} - {hit.name}"
            for hit, thick in rows
            if hit.id != 0
        ]
        self.track_list.setPlainText("\n".join(lines))

    # ------------------------------------------------------------------ #
    # interaction
    # ------------------------------------------------------------------ #
    def _on_ap_slider(self, value: int):
        self.ap_i = value
        self._refresh_slices()
        self._refresh_readout()

    def _on_frame_changed(self, *_):
        self.frame.bl_measured_mm = self.bl_spin.value()
        self.frame.bl_reference_mm = self.bl_ref_spin.value()
        self.frame.bregma_ap_um = self.bregma_ap_spin.value()
        self.frame.bregma_dv_um = self.bregma_dv_spin.value()
        self.frame.scale_ml_dv = self.scale_check.isChecked()
        if self.structure:
            self._update_extent_label()
        self._refresh_slices()
        self._refresh_readout()
        self._recompute_sites()

    def _hover_coronal(self, col: int, row: int):
        hit = self.atlas.at_index(self.ap_i, row, col)
        ap_um, dv_um, ml_um = self.atlas.index_to_um(self.ap_i, row, col)
        self._set_hover_text(hit, ap_um, dv_um, ml_um)

    def _hover_sagittal(self, col: int, row: int):
        hit = self.atlas.at_index(col, row, self.ml_i)
        ap_um, dv_um, ml_um = self.atlas.index_to_um(col, row, self.ml_i)
        self._set_hover_text(hit, ap_um, dv_um, ml_um)

    def _set_hover_text(self, hit, ap_um, dv_um, ml_um):
        ap = self.frame.ap_from_bregma(ap_um)
        lam = self.frame.ap_from_lambda(ap_um)
        ml, side = self.frame.ml_from_midline(ml_um)
        dv = self.frame.dv_from_bregma(dv_um)
        self.hover_label.setText(
            f"{hit.label}      AP {ap:+.2f} (lambda {lam:+.2f})   "
            f"ML {ml:.2f} {side}   DV {dv:+.2f} from bregma"
        )

    def _click_coronal(self, col: int, row: int):
        self.ml_i, self.dv_i = col, row
        self._refresh_slices()
        self._refresh_readout()

    def _fit_views(self):
        self.coronal.fit()
        self.sagittal.fit()

    # ------------------------------------------------------------------ #
    # sites
    # ------------------------------------------------------------------ #
    def _site_dict(
        self,
        ap_i: int | None = None,
        dv_i: int | None = None,
        ml_i: int | None = None,
        label: str | None = None,
    ) -> dict:
        """Freeze the current position into a record, as the web viewer does."""
        ap_i = self.ap_i if ap_i is None else ap_i
        dv_i = self.dv_i if dv_i is None else dv_i
        ml_i = self.ml_i if ml_i is None else ml_i

        ap_um, dv_um, ml_um = self.atlas.index_to_um(ap_i, dv_i, ml_i)
        surface = self.atlas.surface_dv_um(ap_i, ml_i)
        d = self.frame.describe(ap_um, dv_um, ml_um, surface)
        here = self.atlas.at_index(ap_i, dv_i, ml_i)
        chosen = label if label is not None else self.site_label_edit.text().strip()

        return {
            "label": chosen or self.structure or here.acronym,
            "structure": here.acronym,
            "ap": ap_i,
            "dv": dv_i,
            "ml": ml_i,
            "ap_bregma_mm": d["ap_bregma_mm"],
            "ap_lambda_mm": d["ap_lambda_mm"],
            "ml_mm": d["ml_mm"],
            "ml_side": d["ml_side"],
            "dv_surface_mm": d["dv_surface_mm"],
            "dv_bregma_mm": d["dv_bregma_mm"],
            "bregma_lambda_mm": round(self.frame.bl_measured_mm, 2),
            "saved": datetime.now().strftime("%Y-%m-%d %H:%M"),
        }

    def _copy_coords(self):
        QtGui.QGuiApplication.clipboard().setText(
            store.to_text([self._site_dict()])
        )
        self.status.showMessage("Coordinates copied", 2500)

    def _copy_link(self):
        """A link that reopens the browser version on this exact voxel."""
        link = store.share_link(self._site_dict())
        QtGui.QGuiApplication.clipboard().setText(link)
        self.status.showMessage("Link copied - opens the web version here", 4000)

    def _copy_all(self):
        if not self.sites:
            return
        QtGui.QGuiApplication.clipboard().setText(store.to_text(self.sites))
        self.status.showMessage(f"Copied {len(self.sites)} site(s)", 3000)

    def _persist(self):
        if not store.save_sites(store.sites_path(), self.sites):
            self.status.showMessage("Could not save the site list to disk", 5000)
        self._rebuild_site_table()

    def _add_site(self):
        self.sites.append(self._site_dict())
        self.site_label_edit.clear()
        self._persist()

    def _recompute_sites(self):
        """Nothing to do: saved sites are frozen as planned, like the web app."""
        self._rebuild_site_table()

    def _rebuild_site_table(self):
        self.site_table.setRowCount(0)
        for d in self.sites:
            r = self.site_table.rowCount()
            self.site_table.insertRow(r)
            for c, key in enumerate(
                ["label", "ap_bregma_mm", "ap_lambda_mm", "ml_mm", "dv_surface_mm"]
            ):
                value = d.get(key)
                if isinstance(value, float):
                    text = f"{value:+.2f}"
                elif value is None:
                    text = "n/a"
                else:
                    text = str(value)
                self.site_table.setItem(r, c, QtWidgets.QTableWidgetItem(text))

    def _remove_site(self):
        rows = sorted({i.row() for i in self.site_table.selectedIndexes()}, reverse=True)
        for r in rows:
            del self.sites[r]
        self._persist()

    def _goto_site(self, row: int, _column: int = 0):
        if 0 <= row < len(self.sites):
            s = self.sites[row]
            # bring the structure's highlight back with the position
            acronym = s.get("structure")
            if acronym and self.atlas.has_structure(acronym):
                self.structure = acronym
                self._update_extent_label()
            self.ap_i, self.dv_i, self.ml_i = s["ap"], s["dv"], s["ml"]
            self._clamp()
            self.ap_slider.blockSignals(True)
            self.ap_slider.setValue(self.ap_i)
            self.ap_slider.blockSignals(False)
            self._refresh_slices()
            self._refresh_readout()

    def _export_csv(self):
        if not self.sites:
            QtWidgets.QMessageBox.information(self, APP_NAME, "No sites saved yet.")
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(
            self, "Export sites", "injection_sites.csv", "CSV (*.csv)"
        )
        if not path:
            return
        Path(path).write_text(store.to_csv(self.sites))
        self.status.showMessage(f"Saved {Path(path).name}", 4000)


# ---------------------------------------------------------------------- #
# entry point
# ---------------------------------------------------------------------- #
def _dark_palette(app: QtWidgets.QApplication):
    app.setStyle("Fusion")
    p = QtGui.QPalette()
    bg = QtGui.QColor("#232629")
    base = QtGui.QColor("#1b1d1f")
    text = QtGui.QColor("#e6e6e6")
    p.setColor(QtGui.QPalette.Window, bg)
    p.setColor(QtGui.QPalette.Base, base)
    p.setColor(QtGui.QPalette.AlternateBase, bg)
    p.setColor(QtGui.QPalette.Button, bg)
    p.setColor(QtGui.QPalette.WindowText, text)
    p.setColor(QtGui.QPalette.Text, text)
    p.setColor(QtGui.QPalette.ButtonText, text)
    p.setColor(QtGui.QPalette.Highlight, QtGui.QColor(ACCENT))
    p.setColor(QtGui.QPalette.HighlightedText, QtGui.QColor("#101010"))
    app.setPalette(p)


def _icon_candidates() -> list[Path]:
    """Where the icon may live: inside a frozen bundle, or in the repo."""
    here = Path(__file__).resolve().parent
    roots = [here.parent]
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        roots.insert(0, Path(bundle))
    return [root / "assets" / "bregma.png" for root in roots]


def selftest(atlas_name: str = "allen_mouse_100um") -> int:
    """Load an atlas and exit, without starting the interface.

    A frozen build can be missing a library that is only reached at run time -
    wasmtime's DLL, loaded through ngff-zarr and itkwasm, is one such - and
    the failure then surfaces as "Could not load the atlas" on a user's
    machine. CI runs the built app with this flag so that gap fails the build
    instead. A small atlas keeps the download quick.
    """
    try:
        import wasmtime

        wasmtime.Engine()                       # forces the dynamic library
        atlas = Atlas(atlas_name)
        print(f"selftest ok: {atlas.name} {atlas.annotation.shape}")
        return 0
    except Exception as exc:  # noqa: BLE001 - the point is to report anything
        print(f"selftest FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(prog="bregma", description=__doc__)
    parser.add_argument(
        "--atlas",
        default="allen_mouse_25um",
        help="BrainGlobe atlas name (allen_mouse_10um / 25um / 50um)",
    )
    parser.add_argument(
        "--selftest",
        action="store_true",
        help="load a small atlas and exit; used by the build to check the bundle",
    )
    args = parser.parse_args(argv)

    if args.selftest:
        return selftest()

    app = QtWidgets.QApplication(sys.argv[:1])
    _dark_palette(app)
    for icon_path in _icon_candidates():
        if icon_path.exists():
            app.setWindowIcon(QtGui.QIcon(str(icon_path)))
            break

    splash = QtWidgets.QLabel(
        f"\n  Loading {args.atlas} ...\n  The first run downloads the atlas, "
        "which takes a few minutes.  \n"
    )
    splash.setStyleSheet("background:#232629; color:#e6e6e6; font-size:15px;")
    splash.setWindowFlags(QtCore.Qt.SplashScreen)
    splash.show()
    app.processEvents()

    try:
        atlas = Atlas(args.atlas)
    except Exception as exc:  # noqa: BLE001 - surface the reason to the user
        splash.close()
        QtWidgets.QMessageBox.critical(
            None, APP_NAME, f"Could not load the atlas:\n\n{exc}"
        )
        return 1

    splash.close()
    window = MainWindow(atlas)
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
