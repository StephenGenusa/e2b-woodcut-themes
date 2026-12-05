"""Tests for build_agfm.py: the agFM (grub2) themes and startup_menu.txt."""
import difflib
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import build_agfm  # noqa: E402
import build_images  # noqa: E402

SPEC = json.loads((ROOT / "themes.json").read_text())
IDS = [t["id"] for t in SPEC["themes"]]
OUT = build_agfm.OUT
VARIANTS = build_agfm.VARIANTS  # fmefi64.txt, fmefi32.txt, fmmbr.txt, fm.txt
ART_LEFT_PCT = 64  # the art panel starts at 67% (x 536/800); keep a margin


def _agfm_src():
    try:
        src = build_agfm.find_source()
    except Exception as e:  # stick not mounted
        pytest.skip(f"agFM source not available: {e}")
    return src


@pytest.fixture(scope="module")
def built():
    src = _agfm_src()
    for tid in IDS:
        if not (build_images.grubfm_dir(tid) / "background.png").exists():
            build_images.build(tid)
    build_agfm.build(source=src)
    return src


def txt(path):
    return path.read_bytes().decode("ascii").replace("\r\n", "\n")


def theme_files():
    for tid in IDS:
        for v in VARIANTS:
            yield tid, OUT / "themes" / f"e2b_{tid}" / v


def blocks(text, kind):
    """Bodies of each '+ kind { ... }' block (brace-matched)."""
    out = []
    for m in re.finditer(r"\+\s*" + kind + r"\s*\{", text):
        depth, i = 1, m.end()
        while depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        out.append(text[m.end():i - 1])
    return out


def pct(body, key):
    m = re.search(rf"^\s*{key}\s*=\s*([0-9.]+)%\s*$", body, re.M)
    assert m, f"{key} must be a plain percentage"
    return float(m.group(1))


# ----------------------------------------------------------------------------- startup_menu.txt

def test_startup_menu_only_theme_block_changed(built):
    orig = txt(built / "startup_default.cfg").splitlines()
    new = txt(OUT / "startup_menu.txt").splitlines()
    start = orig.index(build_agfm.BLOCK_FIRST)
    end = orig.index(build_agfm.BLOCK_LAST)
    assert end - start == 3
    sm = difflib.SequenceMatcher(a=orig, b=new, autojunk=False)
    changed = [op for op in sm.get_opcodes() if op[0] != "equal"]
    assert changed, "theme block was not replaced"
    for tag, i1, i2, j1, j2 in changed:
        assert start <= i1 and i2 <= end + 1, f"change outside theme block: {tag} {i1}-{i2}"
    code = [ln for ln in new if not ln.lstrip().startswith("#")]
    assert not any("themes/sample_slack/" in ln for ln in code)


def test_startup_menu_sets_theme_and_theme_fm(built):
    t = txt(OUT / "startup_menu.txt")
    for v, cond in (("fmefi64.txt", "$EFI64"), ("fmefi32.txt", "$EFI32"), ("fmmbr.txt", "$MBR")):
        assert re.search(r"if " + re.escape(cond) + r"; then export theme=\(\$\{user\}\)"
                         r"/boot/grubfm/themes/e2b_\$\{e2b_theme\}/" + re.escape(v) + "; fi", t), v
    assert "export theme_fm=$theme" in t


def test_random_pick_is_uniform_over_seconds():
    """The regexps applied to datehook's SECOND (padded or not) split 0-59 evenly over the themes."""
    pats = build_agfm.second_patterns(IDS)
    counts = {tid: 0 for tid in IDS}
    assert pats[IDS[0]] is None  # the default; the others override it
    for s in range(60):
        picks = []
        for form in (str(s), f"{s:02d}"):
            hits = [tid for tid, p in pats.items() if p is not None and re.search(p, form)]
            assert len(hits) <= 1
            picks.append(hits[0] if hits else IDS[0])
        assert picks[0] == picks[1], s
        counts[picks[0]] += 1
    assert set(counts.values()) == {20}


def test_force_theme(built):
    build_agfm.build(force_theme="e", source=built)
    t = txt(OUT / "startup_menu.txt")
    assert "set e2b_theme=e" in t and "regexp" not in t.split("set e2b_theme=e")[1].split("export theme_fm")[0]
    build_agfm.build(source=built)
    assert "datehook" in txt(OUT / "startup_menu.txt")
    with pytest.raises(ValueError):
        build_agfm.build(force_theme="zz", source=built)


# ----------------------------------------------------------------------------- theme txt files

def test_theme_txt_menu_left_of_art(built):
    for tid, p in theme_files():
        t = txt(p)
        menus = blocks(t, "boot_menu")
        assert len(menus) == 1
        assert pct(menus[0], "left") + pct(menus[0], "width") <= ART_LEFT_PCT, p
        for kind in ("hbox", "label", "progress_bar"):
            for b in blocks(t, kind):
                if re.search(r"^\s*left\s*=", b, re.M) and re.search(r"^\s*width\s*=", b, re.M):
                    assert pct(b, "left") + pct(b, "width") <= ART_LEFT_PCT, (p, kind)


def test_theme_txt_uses_palette(built):
    for t_spec in SPEC["themes"]:
        for v in VARIANTS:
            t = txt(OUT / "themes" / f"e2b_{t_spec['id']}" / v).lower()
            assert 'desktop-image: "background.png"' in t
            assert f'item_color = "{t_spec["ink"]}"' in t
            assert f'selected_item_color = "{t_spec["hl_text"]}"' in t
            assert 'id = "__timeout__"' in t
            assert "#ffffff" not in t and "#ff0000" not in t


def test_all_referenced_images_exist(built):
    for tid, p in theme_files():
        refs = re.findall(r'"([^"\s]+\.png)"', txt(p))
        assert refs
        for ref in refs:
            if "*" in ref:
                hits = list(p.parent.glob(ref))
                assert any(h.name == ref.replace("*", "c") for h in hits), (p, ref)
            else:
                assert (p.parent / ref).is_file(), (p, ref)


def test_selected_bar_is_hl_bar_colour(built):
    from PIL import Image
    for t_spec in SPEC["themes"]:
        im = Image.open(OUT / "themes" / f"e2b_{t_spec['id']}" / "select_bkg_c.png").convert("RGB")
        assert im.getpixel((0, 0)) == build_images.hex_rgb(t_spec["hl_bar"])


def test_crlf(built):
    files = [p for _, p in theme_files()] + [OUT / "startup_menu.txt"]
    for p in files:
        raw = p.read_bytes()
        assert b"\r\n" in raw and b"\n" not in raw.replace(b"\r\n", b""), p
