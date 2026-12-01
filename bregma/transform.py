"""Allen CCF voxel space <-> stereotaxic coordinates.

Geometry notes
--------------
BrainGlobe's ``allen_mouse_*`` atlases use the ``asr`` orientation, so the
annotation array is indexed ``[ap, dv, ml]`` with

* axis 0 index 0 at the anterior-most slice, increasing posteriorly
* axis 1 index 0 at the dorsal-most plane, increasing ventrally
* axis 2 index 0 on one lateral edge, increasing to the other

Stereotaxic output follows the usual surgical convention:

* ``ap``  positive anterior to the reference point, negative posterior
* ``ml``  reported as a magnitude plus a side label, so the sign convention
  of the atlas array never leaks into the numbers you dial in
* ``dv``  negative below the reference plane (brain surface or bregma)

The bregma position in CCF space is an approximation: the Allen CCF is an
averaged template with no skull, so bregma is not a landmark in it. The
defaults below are the values in common use (as in SHARP-Track), but they
carry a few hundred microns of uncertainty and are editable in the app.
Treat the output as a starting point to pilot, not ground truth.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Literal

# CCF position of bregma, in microns along each CCF axis.
DEFAULT_BREGMA_AP_UM = 5400.0
# Dorsal-ventral position of the brain surface at bregma in the CCF template.
DEFAULT_BREGMA_DV_UM = 332.0
# Reference bregma-lambda distance of the adult mouse skull the atlas
# approximates (Paxinos & Franklin / Allen CCF convention).
DEFAULT_BL_REFERENCE_MM = 4.21

Side = Literal["left", "right"]


@dataclass
class StereotaxicFrame:
    """Maps CCF micron coordinates to stereotaxic coordinates.

    Parameters
    ----------
    bregma_ap_um, bregma_dv_um
        Position of bregma along the CCF AP and DV axes, in microns.
    midline_ml_um
        Position of the midline along the CCF ML axis, in microns. Defaults
        to the centre of the volume, which is correct for the Allen template.
    bl_reference_mm
        Bregma-lambda distance the atlas corresponds to.
    bl_measured_mm
        Bregma-lambda distance measured on this animal's skull.
    scale_ml_dv
        If True, the AP scale factor is also applied to ML and DV. Off by
        default: skull length and brain width do not covary tightly, and
        scaling depth tends to do more harm than good.
    """

    midline_ml_um: float
    bregma_ap_um: float = DEFAULT_BREGMA_AP_UM
    bregma_dv_um: float = DEFAULT_BREGMA_DV_UM
    bl_reference_mm: float = DEFAULT_BL_REFERENCE_MM
    bl_measured_mm: float = DEFAULT_BL_REFERENCE_MM
    scale_ml_dv: bool = False
    ml_increases_to: Side = "left"

    # ------------------------------------------------------------------ #
    # scaling
    # ------------------------------------------------------------------ #
    @property
    def scale(self) -> float:
        """Linear AP scale factor from the measured bregma-lambda distance."""
        if self.bl_reference_mm <= 0:
            raise ValueError("bl_reference_mm must be positive")
        if self.bl_measured_mm <= 0:
            raise ValueError("bl_measured_mm must be positive")
        return self.bl_measured_mm / self.bl_reference_mm

    @property
    def lateral_scale(self) -> float:
        return self.scale if self.scale_ml_dv else 1.0

    # ------------------------------------------------------------------ #
    # CCF -> stereotaxic
    # ------------------------------------------------------------------ #
    def ap_from_bregma(self, ap_um: float) -> float:
        """AP in mm relative to bregma; positive anterior."""
        return (self.bregma_ap_um - ap_um) / 1000.0 * self.scale

    def ap_from_lambda(self, ap_um: float) -> float:
        """AP in mm relative to lambda; positive anterior."""
        return self.ap_from_bregma(ap_um) + self.bl_measured_mm

    def ml_from_midline(self, ml_um: float) -> tuple[float, Side]:
        """Absolute ML in mm plus the side of the midline it falls on."""
        delta = (ml_um - self.midline_ml_um) * self.lateral_scale
        if delta >= 0:
            side: Side = self.ml_increases_to
        else:
            side = "right" if self.ml_increases_to == "left" else "left"
        return abs(delta) / 1000.0, side

    def dv_from_bregma(self, dv_um: float) -> float:
        """DV in mm relative to the brain surface at bregma; negative below."""
        return -(dv_um - self.bregma_dv_um) / 1000.0 * self.lateral_scale

    def dv_from_surface(self, dv_um: float, surface_dv_um: float) -> float:
        """DV in mm relative to the brain surface directly above the target.

        This is the number to dial in when you zero the pipette on the dura
        at the craniotomy, which is the more reliable way to hit a structure
        a short distance below a sloping skull.
        """
        return -(dv_um - surface_dv_um) / 1000.0 * self.lateral_scale

    def describe(
        self,
        ap_um: float,
        dv_um: float,
        ml_um: float,
        surface_dv_um: float | None = None,
    ) -> dict:
        """Full stereotaxic description of one CCF point."""
        ml_mm, side = self.ml_from_midline(ml_um)
        out = {
            "ap_bregma_mm": round(self.ap_from_bregma(ap_um), 3),
            "ap_lambda_mm": round(self.ap_from_lambda(ap_um), 3),
            "ml_mm": round(ml_mm, 3),
            "ml_side": side,
            "dv_bregma_mm": round(self.dv_from_bregma(dv_um), 3),
            "dv_surface_mm": None,
            "scale": round(self.scale, 4),
        }
        if surface_dv_um is not None:
            out["dv_surface_mm"] = round(
                self.dv_from_surface(dv_um, surface_dv_um), 3
            )
        return out

    # ------------------------------------------------------------------ #
    # stereotaxic -> CCF
    # ------------------------------------------------------------------ #
    def ap_um_from_bregma_mm(self, ap_mm: float) -> float:
        """Inverse of :meth:`ap_from_bregma`."""
        return self.bregma_ap_um - ap_mm * 1000.0 / self.scale

    def ml_um_from_mm(self, ml_mm: float, side: Side) -> float:
        """Inverse of :meth:`ml_from_midline`."""
        signed = abs(ml_mm) if side == self.ml_increases_to else -abs(ml_mm)
        return self.midline_ml_um + signed * 1000.0 / self.lateral_scale

    def dv_um_from_surface_mm(self, dv_mm: float, surface_dv_um: float) -> float:
        """Inverse of :meth:`dv_from_surface`: where a typed depth lands."""
        return surface_dv_um - dv_mm * 1000.0 / self.lateral_scale

    def dv_um_from_bregma_mm(self, dv_mm: float) -> float:
        """Inverse of :meth:`dv_from_bregma`."""
        return self.bregma_dv_um - dv_mm * 1000.0 / self.lateral_scale

    def to_dict(self) -> dict:
        return asdict(self)
