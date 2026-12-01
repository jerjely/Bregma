"""Saved injection sites: persistence, export and sharing.

Mirrors the web viewer's sites.js so the two halves of Bregma agree on the
file format and, more importantly, on the share link - a site planned on the
desktop opens on the right voxel on someone's phone.

A saved site is frozen at the moment it is saved, coordinates and
bregma-lambda together, because a list usually spans several animals and
yesterday's plan should not move when today's skull is measured. The voxel
indices ride along so the view can return to it.
"""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path
from urllib.parse import quote, unquote

WEB_BASE = "https://jerjely.github.io/bregma/"

COLUMNS = [
    "label", "structure", "ap_bregma_mm", "ap_lambda_mm", "ml_mm",
    "ml_side", "dv_surface_mm", "dv_bregma_mm", "bregma_lambda_mm", "saved",
]


def sites_path() -> Path:
    """Where the list lives, in the platform's per-user application folder."""
    try:
        from PySide6.QtCore import QStandardPaths

        base = QStandardPaths.writableLocation(
            QStandardPaths.AppDataLocation
        )
        if base:
            return Path(base) / "bregma_sites.json"
    except Exception:  # noqa: BLE001 - fall back when Qt is unavailable
        pass
    return Path.home() / ".bregma" / "sites.json"


def load_sites(path: Path) -> list[dict]:
    """Read the list, returning an empty one for anything unreadable."""
    try:
        data = json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def save_sites(path: Path, sites: list[dict]) -> bool:
    """Write the list. Returns False rather than raising if it cannot."""
    try:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(sites, indent=1))
        return True
    except OSError:
        return False


def to_csv(sites: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf, fieldnames=COLUMNS, extrasaction="ignore", lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(sites)
    return buf.getvalue()


def to_text(sites: list[dict]) -> str:
    """One readable line per site, for pasting into a surgery sheet."""
    lines = []
    for s in sites:
        dv = "n/a" if s.get("dv_surface_mm") is None else f"{s['dv_surface_mm']:.2f}"
        lines.append(
            f"{s['label']}: AP {s['ap_bregma_mm']:+.2f} "
            f"(lambda {s['ap_lambda_mm']:+.2f}), "
            f"ML {s['ml_mm']:.2f} {s['ml_side']}, DV {dv} from dura  "
            f"[B-L {s['bregma_lambda_mm']}]"
        )
    return "\n".join(lines)


def share_link(site: dict, base: str = WEB_BASE) -> str:
    """A URL that reopens the web viewer on exactly this voxel."""
    base = base.split("?")[0].split("#")[0]
    parts = [
        f"ap={site['ap']}",
        f"dv={site['dv']}",
        f"ml={site['ml']}",
        f"bl={site['bregma_lambda_mm']}",
    ]
    if site.get("structure"):
        parts.append("s=" + quote(str(site["structure"]), safe=""))
    if site.get("label"):
        parts.append("label=" + quote(str(site["label"]), safe=""))
    return base + "?" + "&".join(parts)


def from_link(url: str) -> dict | None:
    """Read a shared link back. None unless the voxel is complete."""
    if "?" not in url:
        return None
    params: dict[str, str] = {}
    for chunk in url.split("?", 1)[1].split("#")[0].split("&"):
        if "=" in chunk:
            k, v = chunk.split("=", 1)
            params[k] = unquote(v)
    try:
        out = {
            "ap": int(params["ap"]),
            "dv": int(params["dv"]),
            "ml": int(params["ml"]),
        }
    except (KeyError, ValueError):
        return None
    try:
        out["bregma_lambda_mm"] = float(params["bl"])
    except (KeyError, ValueError):
        out["bregma_lambda_mm"] = None
    out["structure"] = params.get("s", "")
    out["label"] = params.get("label", "")
    return out
