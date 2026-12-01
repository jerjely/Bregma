"""Atlas loading and structure queries, on top of brainglobe-atlasapi."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

import numpy as np

SUPPORTED_ORIENTATION = "asr"


@dataclass
class StructureHit:
    """What sits at one voxel."""

    id: int
    acronym: str
    name: str

    @property
    def label(self) -> str:
        if self.id == 0:
            return "outside the brain"
        return f"{self.acronym} - {self.name}"


OUTSIDE = StructureHit(0, "-", "outside the brain")


class Atlas:
    """Thin wrapper around a BrainGlobe atlas with the queries the app needs."""

    def __init__(self, name: str = "allen_mouse_25um"):
        from brainglobe_atlasapi import BrainGlobeAtlas

        self.name = name
        self.bg = BrainGlobeAtlas(name)

        if self.bg.orientation != SUPPORTED_ORIENTATION:
            raise RuntimeError(
                f"{name} uses orientation '{self.bg.orientation}'; this app "
                f"assumes '{SUPPORTED_ORIENTATION}' (axes ap, dv, ml). Pick an "
                "allen_mouse_* atlas, or extend atlas_io to reorient."
            )

        self.annotation: np.ndarray = self.bg.annotation
        # 'reference' is a deprecated alias for 'template' in newer
        # brainglobe releases; prefer the new name where it exists
        self.reference: np.ndarray = getattr(
            self.bg, "template", None
        )
        if self.reference is None:
            self.reference = self.bg.reference
        self.res_ap, self.res_dv, self.res_ml = (
            float(r) for r in self.bg.resolution
        )
        self.n_ap, self.n_dv, self.n_ml = self.annotation.shape

        # Reference template rescaled once to 8-bit for display.
        ref = self.reference.astype(np.float32)
        hi = float(np.percentile(ref[ref > 0], 99.5)) if (ref > 0).any() else 1.0
        self.display = np.clip(ref / max(hi, 1e-6), 0, 1)

        self._structures_by_id = {
            int(s["id"]): StructureHit(
                int(s["id"]), str(s["acronym"]), str(s["name"])
            )
            for s in self.bg.structures.values()
        }

    # ------------------------------------------------------------------ #
    # geometry helpers
    # ------------------------------------------------------------------ #
    @property
    def midline_ml_um(self) -> float:
        return self.n_ml * self.res_ml / 2.0

    def um_to_index(self, ap_um: float, dv_um: float, ml_um: float):
        return (
            int(round(ap_um / self.res_ap)),
            int(round(dv_um / self.res_dv)),
            int(round(ml_um / self.res_ml)),
        )

    def index_to_um(self, ap_i: int, dv_i: int, ml_i: int):
        return (
            ap_i * self.res_ap,
            dv_i * self.res_dv,
            ml_i * self.res_ml,
        )

    def in_bounds(self, ap_i: int, dv_i: int, ml_i: int) -> bool:
        return (
            0 <= ap_i < self.n_ap
            and 0 <= dv_i < self.n_dv
            and 0 <= ml_i < self.n_ml
        )

    # ------------------------------------------------------------------ #
    # lookups
    # ------------------------------------------------------------------ #
    def at_index(self, ap_i: int, dv_i: int, ml_i: int) -> StructureHit:
        if not self.in_bounds(ap_i, dv_i, ml_i):
            return OUTSIDE
        sid = int(self.annotation[ap_i, dv_i, ml_i])
        return self._structures_by_id.get(sid, OUTSIDE)

    def surface_dv_um(self, ap_i: int, ml_i: int) -> float | None:
        """DV of the dorsal brain surface in a given AP/ML column, in microns.

        Returns None if the column never enters the brain.
        """
        if not (0 <= ap_i < self.n_ap and 0 <= ml_i < self.n_ml):
            return None
        column = self.annotation[ap_i, :, ml_i]
        hits = np.flatnonzero(column)
        if hits.size == 0:
            return None
        return float(hits[0]) * self.res_dv

    def path_structures(
        self, ap_i: int, ml_i: int, dv_i_target: int
    ) -> list[tuple[StructureHit, float]]:
        """Structures a vertical pipette passes through, with thickness in mm.

        Walks from the brain surface down to the target voxel and collapses
        consecutive identical labels, so you can see at a glance what the
        track crosses before it arrives.
        """
        surface = self.surface_dv_um(ap_i, ml_i)
        if surface is None:
            return []
        dv_i_start = int(round(surface / self.res_dv))
        out: list[tuple[StructureHit, float]] = []
        for dv_i in range(dv_i_start, min(dv_i_target, self.n_dv - 1) + 1):
            hit = self.at_index(ap_i, dv_i, ml_i)
            if out and out[-1][0].id == hit.id:
                out[-1] = (hit, out[-1][1] + self.res_dv)
            else:
                out.append((hit, self.res_dv))
        return [(h, round(t / 1000.0, 3)) for h, t in out]

    # ------------------------------------------------------------------ #
    # structures
    # ------------------------------------------------------------------ #
    def search(self, query: str, limit: int = 300) -> list[StructureHit]:
        """Case-insensitive search over acronyms and names."""
        q = query.strip().lower()
        hits = list(self._structures_by_id.values())
        if not q:
            return sorted(hits, key=lambda h: h.acronym)[:limit]

        exact = [h for h in hits if h.acronym.lower() == q]
        starts = [
            h
            for h in hits
            if h.acronym.lower().startswith(q) and h not in exact
        ]
        contains = [
            h
            for h in hits
            if q in h.name.lower() and h not in exact and h not in starts
        ]
        return (exact + starts + contains)[:limit]

    @lru_cache(maxsize=64)
    def _descendant_ids(self, acronym: str) -> tuple[int, ...]:
        ids = {int(self.bg.structures[acronym]["id"])}
        try:
            for a in self.bg.get_structure_descendants(acronym):
                ids.add(int(self.bg.structures[a]["id"]))
        except KeyError:
            pass
        return tuple(sorted(ids))

    def has_structure(self, acronym: str) -> bool:
        """Whether this atlas knows the acronym, without reaching inside it."""
        try:
            return bool(self._descendant_ids(acronym))
        except (KeyError, AttributeError):
            return False

    def slice_mask(self, acronym: str, ap_i: int) -> np.ndarray:
        """Boolean mask of a structure (with descendants) on one AP slice."""
        ids = np.asarray(self._descendant_ids(acronym))
        return np.isin(self.annotation[ap_i], ids)

    def sagittal_mask(self, acronym: str, ml_i: int) -> np.ndarray:
        ids = np.asarray(self._descendant_ids(acronym))
        return np.isin(self.annotation[:, :, ml_i], ids)

    @lru_cache(maxsize=32)
    def structure_profile(self, acronym: str) -> tuple[np.ndarray, np.ndarray]:
        """Voxel count per AP slice, and the per-slice centroid in (dv, ml).

        Cached, because it touches the whole volume once per structure.
        """
        ids = np.asarray(self._descendant_ids(acronym))
        counts = np.zeros(self.n_ap, dtype=np.int64)
        centroids = np.full((self.n_ap, 2), np.nan)
        for ap_i in range(self.n_ap):
            mask = np.isin(self.annotation[ap_i], ids)
            n = int(mask.sum())
            counts[ap_i] = n
            if n:
                dv_idx, ml_idx = np.nonzero(mask)
                centroids[ap_i] = (dv_idx.mean(), ml_idx.mean())
        return counts, centroids

    def best_slice(self, acronym: str) -> int | None:
        """AP index where the structure has its largest cross-section."""
        counts, _ = self.structure_profile(acronym)
        if not counts.any():
            return None
        return int(np.argmax(counts))

    def hemisphere_centroid(
        self, acronym: str, ap_i: int, prefer_ml_index_high: bool
    ) -> tuple[int, int] | None:
        """Centroid of one hemisphere's portion of a structure on a slice."""
        mask = self.slice_mask(acronym, ap_i)
        if not mask.any():
            return None
        dv_idx, ml_idx = np.nonzero(mask)
        mid = self.n_ml / 2.0
        keep = ml_idx >= mid if prefer_ml_index_high else ml_idx < mid
        if keep.any():
            dv_idx, ml_idx = dv_idx[keep], ml_idx[keep]
        return int(round(dv_idx.mean())), int(round(ml_idx.mean()))

    def ap_extent_um(self, acronym: str) -> tuple[float, float] | None:
        """First and last AP position (microns) the structure occupies."""
        counts, _ = self.structure_profile(acronym)
        hits = np.flatnonzero(counts)
        if hits.size == 0:
            return None
        return float(hits[0]) * self.res_ap, float(hits[-1]) * self.res_ap
