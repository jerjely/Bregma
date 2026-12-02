"""Saved sites: persistence, export and the share link.

The link format is shared with the web viewer, so these mirror
bregma/tests/sites.test.js on the site side. If the two drift, a link
planned on the desktop stops opening on the right voxel on a phone.
"""

import json
import re
from pathlib import Path

import pytest

from bregma import store

SITE = {
    "label": "m14 left", "structure": "SUB",
    "ap": 400, "dv": 80, "ml": 280,
    "ap_bregma_mm": -3.4, "ap_lambda_mm": 0.8,
    "ml_mm": 2.0, "ml_side": "right",
    "dv_surface_mm": -1.75, "dv_bregma_mm": -2.03,
    "bregma_lambda_mm": 4.2, "saved": "2026-12-01 08:30",
}


def site(**over):
    return {**SITE, **over}


# ------------------------------------------------------------ storage -- #
def test_sites_round_trip(tmp_path):
    p = tmp_path / "sites.json"
    assert store.save_sites(p, [site(), site(label="second")])
    back = store.load_sites(p)
    assert len(back) == 2
    assert back[1]["label"] == "second"


def test_missing_file_gives_an_empty_list(tmp_path):
    assert store.load_sites(tmp_path / "nothing.json") == []


def test_corrupt_file_does_not_raise(tmp_path):
    p = tmp_path / "sites.json"
    p.write_text("{ not json")
    assert store.load_sites(p) == []
    p.write_text('{"a": 1}')
    assert store.load_sites(p) == []


def test_parent_directory_is_created(tmp_path):
    p = tmp_path / "deep" / "nested" / "sites.json"
    assert store.save_sites(p, [site()])
    assert json.loads(p.read_text())[0]["label"] == "m14 left"


def test_unwritable_location_is_reported_not_raised(tmp_path):
    clash = tmp_path / "file"
    clash.write_text("x")
    assert store.save_sites(clash / "sites.json", [site()]) is False


def test_default_path_is_absolute_and_named():
    p = store.sites_path()
    assert p.is_absolute()
    assert p.suffix == ".json"


# --------------------------------------------------------------- csv -- #
def test_csv_has_a_header_and_one_row_per_site():
    rows = store.to_csv([site(), site(label="b")]).strip().split("\n")
    assert rows[0] == ",".join(store.COLUMNS)
    assert len(rows) == 3


def test_csv_ignores_extra_keys_like_voxel_indices():
    csv_text = store.to_csv([site()])
    assert "400" not in csv_text.split("\n")[1].split(",")[0]
    assert "ap_bregma_mm" in csv_text


def test_csv_quotes_a_label_containing_a_comma():
    row = store.to_csv([site(label='m14, "left"')]).strip().split("\n")[1]
    assert row.startswith('"m14, ""left"""')


def test_text_export_is_one_line_per_site():
    line = store.to_text([site()])
    assert "m14 left: AP -3.40" in line
    assert "lambda +0.80" in line
    assert "ML 2.00 right" in line
    assert "DV -1.75 from dura" in line


def test_text_export_handles_a_missing_depth():
    assert "DV n/a" in store.to_text([site(dv_surface_mm=None)])


# ------------------------------------------------------------- links -- #
def test_link_round_trips_through_the_web_format():
    link = store.share_link(site())
    back = store.from_link(link)
    assert (back["ap"], back["dv"], back["ml"]) == (400, 80, 280)
    assert back["bregma_lambda_mm"] == pytest.approx(4.2)
    assert back["label"] == "m14 left"


def test_link_points_at_the_published_viewer():
    assert store.share_link(site()).startswith(store.WEB_BASE + "?")


def test_link_encodes_awkward_labels():
    link = store.share_link(site(label="m14, left & deep"))
    assert " " not in link
    assert store.from_link(link)["label"] == "m14, left & deep"


def test_existing_query_or_fragment_is_dropped_not_stacked():
    link = store.share_link(site(), base="https://x.io/bregma/?ap=1#frag")
    assert link.count("?") == 1
    assert "#" not in link
    assert link.count("ap=") == 1


def test_a_link_without_a_voxel_is_rejected():
    assert store.from_link("https://x.io/bregma/?bl=4.2&label=stray") is None
    assert store.from_link("https://x.io/bregma/") is None
    assert store.from_link("not a url") is None


def test_a_link_without_a_skull_measurement_still_opens():
    back = store.from_link("https://x.io/bregma/?ap=400&dv=80&ml=280")
    assert back["bregma_lambda_mm"] is None
    assert back["ap"] == 400


def test_link_carries_the_structure_for_highlighting():
    back = store.from_link(store.share_link(site()))
    assert back["structure"] == "SUB"


def test_link_without_a_structure_still_opens():
    back = store.from_link("https://x.io/bregma/?ap=400&dv=80&ml=280&bl=4.2")
    assert back["structure"] == ""
    assert back["ap"] == 400


def test_structure_is_encoded_like_the_web_viewer():
    link = store.share_link(site(structure="SCs/g"))
    assert "s=SCs%2Fg" in link
    assert store.from_link(link)["structure"] == "SCs/g"


def test_frozen_entry_point_uses_an_absolute_import():
    """PyInstaller runs its entry script without a parent package.

    A relative import there fails at startup with 'attempted relative import
    with no known parent package', which only shows up in the built app.
    """
    source = (Path(__file__).resolve().parents[1] / "run_bregma.py").read_text()
    assert "from bregma.app import main" in source
    assert "from ." not in source


def test_the_workflow_builds_from_that_entry_point():
    workflow = (
        Path(__file__).resolve().parents[1] / ".github/workflows/build.yml"
    ).read_text()
    assert "run_bregma.py" in workflow
    assert "bregma/__main__.py" not in workflow


def test_version_is_consistent_across_the_packaging():
    """The window title, the wheel and Add/Remove Programs must agree."""
    import tomllib

    root = Path(__file__).resolve().parents[1]
    pyproject = tomllib.load(open(root / "pyproject.toml", "rb"))
    version = pyproject["project"]["version"]

    init = (root / "bregma" / "__init__.py").read_text()
    assert f'__version__ = "{version}"' in init

    iss = (root / "installers" / "bregma.iss").read_text()
    assert f'#define AppVersion "{version}"' in iss


# The site fills its download buttons by matching asset file names. These are
# the patterns in jerjely.github.io/assets/site.js; a build whose output does
# not match them still publishes, but the button silently loses its download.
SITE_PATTERNS = {
    "windows": r"windows.*\.exe$",
    "apple silicon": r"(arm64|applesilicon).*\.pkg$",
    "intel": r"(x86_64|intel).*\.pkg$",
}


def _artifact_names() -> list[str]:
    root = Path(__file__).resolve().parents[1]
    workflow = (root / ".github/workflows/build.yml").read_text()
    iss = (root / "installers" / "bregma.iss").read_text()

    names = re.findall(r"Bregma-macOS-\$\{\{ matrix\.arch \}\}\.pkg", workflow)
    expanded = [n.replace("${{ matrix.arch }}", arch)
                for n in names for arch in ("arm64", "x86_64")]

    base = re.search(r"OutputBaseFilename=(\S+)", iss).group(1)
    expanded.append(base + ".exe")
    return expanded


def test_release_assets_match_the_download_buttons_on_the_site():
    import re as _re

    names = _artifact_names()
    for label, pattern in SITE_PATTERNS.items():
        assert any(_re.search(pattern, n, _re.I) for n in names), (
            f"no built artifact matches the site's {label} pattern; "
            f"built names are {names}"
        )


def test_the_workflow_uploads_the_installer_it_builds():
    root = Path(__file__).resolve().parents[1]
    workflow = (root / ".github/workflows/build.yml").read_text()
    iss = (root / "installers" / "bregma.iss").read_text()
    base = re.search(r"OutputBaseFilename=(\S+)", iss).group(1)
    assert f"installers/{base}.exe" in workflow
