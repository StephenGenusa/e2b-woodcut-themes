import json
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageChops, ImageStat

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import build_images  # noqa: E402

SPEC = json.loads((ROOT / "themes.json").read_text())
THEMES = {t["id"]: t for t in SPEC["themes"]}
LAYOUT = SPEC["layout"]
IDS = sorted(THEMES)
SIZES = {"800": (800, 600), "1024": (1024, 768)}

STICK = ROOT / "build" / "stick"


def theme_dir(tid):
    return STICK / "E2B" / "_ISO" / "e2b_themes" / tid


def grubfm_bg(tid):
    return STICK / "E2B_PTN2" / "boot" / "grubfm" / "themes" / f"e2b_{tid}" / "background.png"


def jpegs(tid):
    d = theme_dir(tid)
    out = []
    for res in SIZES:
        out.append((res, d / f"menu_{res}.jpg"))
        for step in range(3):
            out.append((res, d / f"splash_{res}_{step}.jpg"))
    return out


@pytest.fixture(scope="module", autouse=True)
def built():
    for tid in IDS:
        build_images.build(tid)


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def lum8(rgb):
    """Pillow's 'L' conversion (ITU-R 601-2 luma), 0..255."""
    r, g, b = rgb
    return (r * 299 + g * 587 + b * 114) / 1000


def rel_lum(rgb):
    def ch(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (ch(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = sorted((rel_lum(a), rel_lum(b)))
    return (lb + 0.05) / (la + 0.05)


def zone(res):
    lay = LAYOUT[res]
    return (8 * lay["rstart"], 16 * lay["topstart"],
            8 * (lay["rstart"] + lay["menuw"]), 16 * (lay["tophelp"] + 4))


@pytest.mark.parametrize("tid", IDS)
def test_sizes(tid):
    for res, f in jpegs(tid):
        im = Image.open(f)
        assert im.mode == "RGB", f
        assert im.size == SIZES[res], f
    bg = Image.open(grubfm_bg(tid))
    assert bg.size == (1024, 768)


@pytest.mark.parametrize("tid", IDS)
def test_jpeg_baseline(tid):
    for _, f in jpegs(tid):
        im = Image.open(f)
        assert im.format == "JPEG", f
        assert im.info.get("progressive", 0) == 0, f
        assert im.info.get("progression", 0) == 0, f
        assert "exif" not in im.info, f


@pytest.mark.parametrize("res", list(SIZES))
@pytest.mark.parametrize("tid", IDS)
def test_menu_zone_clear(tid, res):
    paper_l = lum8(hex_rgb(THEMES[tid]["paper"]))
    im = Image.open(theme_dir(tid) / f"menu_{res}.jpg").convert("L")
    lo, _ = im.crop(zone(res)).getextrema()
    assert lo >= paper_l - 60, f"darkest pixel {lo} vs paper {paper_l:.0f}"


ART_EDGE = {"800": 536, "1024": 686}  # owner: the art panel starts at x >= 536 at 800 (x1.28 at 1024)


@pytest.mark.parametrize("res", list(SIZES))
@pytest.mark.parametrize("tid", IDS)
def test_no_art_left_of_panel_edge(tid, res):
    """Nothing but paper left of the panel edge, apart from the baked title block (top-left)."""
    paper_l = lum8(hex_rgb(THEMES[tid]["paper"]))
    s = build_images.SCALE[res]
    edge, title_bottom, title_right = ART_EDGE[res], round(80 * s), round(430 * s)
    im = Image.open(theme_dir(tid) / f"menu_{res}.jpg").convert("L")
    for box in ((0, title_bottom, edge, SIZES[res][1]), (title_right, 0, edge, title_bottom)):
        lo, _ = im.crop(box).getextrema()
        assert lo >= paper_l - 60, f"darkest pixel {lo} in {box} vs paper {paper_l:.0f}"
    sp = Image.open(theme_dir(tid) / f"splash_{res}_1.jpg").convert("L")
    lo, _ = sp.crop((round(460 * s), 0, edge, SIZES[res][1])).getextrema()  # splash text ends ~x 445
    assert lo >= paper_l - 60, f"splash: darkest pixel {lo} vs paper {paper_l:.0f}"
    # and the panel really starts there: dark ink within 30 px of the edge on most rows
    rows = [y for y in range(0, SIZES[res][1], 8)
            if im.crop((edge, y, edge + round(30 * s), y + 1)).getextrema()[0] < paper_l - 100]
    assert len(rows) > 0.9 * SIZES[res][1] / 8


@pytest.mark.parametrize("res", list(SIZES))
@pytest.mark.parametrize("tid", IDS)
def test_splash_text_centred_on_cream(tid, res):
    """The splash name/rule/bar block is centred in the cream area left of the panel."""
    s = build_images.SCALE[res]
    x0, _, x1, _ = build_images.bar_outline(res)
    assert abs((x0 + x1) / 2 - ART_EDGE[res] / 2) <= 6 * s


@pytest.mark.parametrize("res", list(SIZES))
@pytest.mark.parametrize("tid", IDS)
def test_text_contrast(tid, res):
    t = THEMES[tid]
    im = Image.open(theme_dir(tid) / f"menu_{res}.jpg").convert("RGB")
    mean = tuple(ImageStat.Stat(im.crop(zone(res))).mean)
    assert contrast(hex_rgb(t["ink"]), mean) >= 7.0


@pytest.mark.parametrize("tid", IDS)
def test_highlight_contrast(tid):
    t = THEMES[tid]
    assert contrast(hex_rgb(t["hl_text"]), hex_rgb(t["hl_bar"])) >= 4.5


@pytest.mark.parametrize("res", list(SIZES))
@pytest.mark.parametrize("tid", IDS)
def test_splash_steps_differ(tid, res):
    d = theme_dir(tid)
    ims = [Image.open(d / f"splash_{res}_{s}.jpg").convert("RGB") for s in range(3)]
    x0, y0, x1, y1 = build_images.bar_box(res)
    assert 0 <= x0 < x1 <= SIZES[res][0] and 0 <= y0 < y1 <= SIZES[res][1]
    for a, b in ((0, 1), (1, 2), (0, 2)):
        diff = ImageChops.difference(ims[a], ims[b])
        # the bar fill must change between steps
        assert diff.crop((x0, y0, x1, y1)).getbbox() is not None
        # everything outside the bar's outer box must be pixel-identical
        diff.paste((0, 0, 0), (x0, y0, x1, y1))
        assert diff.getbbox() is None, f"steps {a},{b} differ outside bar at {diff.getbbox()}"
