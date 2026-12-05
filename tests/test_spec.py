import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import e2bstick  # noqa: E402


def load():
    return json.loads((ROOT / "themes.json").read_text())


def test_themes_have_spec_colours():
    themes = {t["id"]: t for t in load()["themes"]}
    assert set(themes) == {"c1", "d", "e"}
    assert themes["c1"]["accent"] == "#2f6f6a"
    assert themes["d"]["accent"] == "#a87b22"
    assert themes["e"]["accent"] == "#a87b22"
    assert themes["d"]["hl_text"] == "#f3d38a"
    assert themes["e"]["hl_text"] == "#161616"


def test_layout_keeps_menu_off_art():
    layout = load()["layout"]
    # art panel edge x >= 536 at 800 (col 67) and >= 686 at 1024 (same SVG x1.28; col 85)
    assert layout["800"]["rstart"] == 3 and layout["800"]["menuw"] == 62  # owner: 62 columns at 800
    for key, max_col, lines in (("800", 67, 37), ("1024", 84, 48)):
        L = layout[key]
        assert L["rstart"] + L["menuw"] <= max_col
        assert L["tophelp"] >= L["topstart"] + L["noitems"]
        assert L["tophelp"] + 4 < lines


def test_find_partitions_missing_label(monkeypatch):
    out = json.dumps({"blockdevices": [
        {"label": "E2B", "mountpoint": "/media/x/E2B", "fstype": "ntfs"}]})
    monkeypatch.setattr(e2bstick, "_lsblk", lambda: out)
    with pytest.raises(e2bstick.StickNotFound, match="E2B_PTN2"):
        e2bstick.find_partitions()


def test_find_partitions_ok_and_unmounted(monkeypatch):
    devs = [{"label": "E2B", "mountpoint": "/m/E2B", "fstype": "ntfs"},
            {"label": "E2B_PTN2", "mountpoint": "/m/P2", "fstype": "vfat",
             "children": []}]
    monkeypatch.setattr(e2bstick, "_lsblk",
                        lambda: json.dumps({"blockdevices": devs}))
    assert e2bstick.find_partitions() == {"E2B": Path("/m/E2B"),
                                          "E2B_PTN2": Path("/m/P2")}
    devs[1]["mountpoint"] = None
    with pytest.raises(e2bstick.StickNotFound, match="not mounted"):
        e2bstick.find_partitions()
