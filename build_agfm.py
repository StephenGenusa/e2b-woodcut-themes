#!/usr/bin/env python3
"""Generate the agFM (grub2) themes and startup menu for partition 2 of the E2B stick.

Writes, under build/stick/E2B_PTN2/boot/grubfm/ (text files with CRLF line endings):
  startup_menu.txt                 agFM uses it instead of startup_default.cfg. It is a verbatim copy
                                   of the stick's startup_default.cfg (read only, never modified) with
                                   only the 4-line sample_slack theme block replaced by a random pick.
  themes/e2b_<id>/fmefi64.txt, fmefi32.txt, fmmbr.txt, fm.txt
                                   the theme for the startup menu and the file manager (theme and
                                   theme_fm), for UEFI 64, UEFI 32 and agFM started from legacy.
  themes/e2b_<id>/*.png            generated highlight bar, scrollbar and terminal box slices.
  themes/e2b_<id>/dock/, icons/    copied from agFM's sample_slack theme (dock images the txt
                                   references; the whole icons/ dir, because grub2 looks up each menu
                                   entry's --class icon there).
background.png in each theme dir comes from build_images.py.

Random pick: grub2's random.mod only has 'hexdump_random', which prints to the screen and cannot
set a variable, so the pick uses datehook's ${SECOND} (0-59) with 'regexp': 20 values per theme.

Usage: build_agfm.py [--force-theme ID]   (--force-theme is for QEMU testing only)
"""
import argparse
import shutil
from pathlib import Path

from PIL import Image

import build_config
import build_images

ROOT = Path(__file__).resolve().parent
TEMPLATES = ROOT / "templates"
OUT = ROOT / "build" / "stick" / "E2B_PTN2" / "boot" / "grubfm"
VARIANTS = ("fmefi64.txt", "fmefi32.txt", "fmmbr.txt", "fm.txt")
TITLES = {"fmefi64.txt": "agFM Menu (UEFI 64-Bit)", "fmefi32.txt": "agFM Menu (UEFI 32-Bit)",
          "fmmbr.txt": "agFM Menu (Legacy BIOS)", "fm.txt": "agFM Menu"}

# The sample_slack theme block in startup_default.cfg (first and last of its 4 lines).
BLOCK_FIRST = "if $EFI64; then export theme=(${user})/boot/grubfm/themes/sample_slack/fmefi64.txt; fi"
BLOCK_LAST = "export theme_fm=$theme"

DOCK = ("help", "space", "fm", "boot", "settings", "net", "logout", "search")
SLICES9 = ("nw", "n", "ne", "w", "c", "e", "sw", "s", "se")


def find_source():
    """agFM's boot/grubfm directory on the stick (partition E2B_PTN2), located by label."""
    import e2bstick
    src = e2bstick.find_partitions()["E2B_PTN2"] / "boot" / "grubfm"
    if not (src / "startup_default.cfg").is_file():
        raise FileNotFoundError(f"{src}/startup_default.cfg not found")
    return src


def mix(a, b, f):
    """Blend colour a towards b by fraction f, as '#rrggbb'."""
    ra, rb = build_images.hex_rgb(a), build_images.hex_rgb(b)
    return "#" + "".join(f"{round(x + (y - x) * f):02x}" for x, y in zip(ra, rb))


def second_patterns(ids):
    """Per theme id: a regexp matching datehook's SECOND (with or without a leading zero) for the
    values 0-59 whose remainder mod len(ids) is that theme's index. The first theme is the default
    (None: no regexp; it is set first and the others override it)."""
    pats = {ids[0]: None}
    for i, tid in enumerate(ids[1:], start=1):
        vals = [s for s in range(60) if s % len(ids) == i]
        forms = sorted({f for s in vals for f in (str(s), f"{s:02d}")}, key=lambda f: (len(f), f))
        pats[tid] = "^(" + "|".join(forms) + ")$"
    return pats


def pick_lines(ids, force_theme=None):
    if force_theme is not None:
        if force_theme not in ids:
            raise ValueError(f"unknown theme {force_theme!r}; expected one of {', '.join(ids)}")
        return [f"# Forced theme (test build: build_agfm.py --force-theme {force_theme})",
                f"set e2b_theme={force_theme}"]
    lines = [
        f"# Random theme: datehook's SECOND (0-59) mod {len(ids)}, 20 values each. random.mod only has",
        "# 'hexdump_random', which prints and cannot set a variable.",
        "insmod datehook",
        "insmod regexp",
        f"set e2b_theme={ids[0]}",
    ]
    for tid, pat in second_patterns(ids).items():
        if pat is not None:
            lines.append(f"if regexp '{pat}' \"${{SECOND}}\"; then set e2b_theme={tid}; fi")
    return lines


def render_startup_menu(default_cfg_text, ids, force_theme=None):
    lines = default_cfg_text.replace("\r\n", "\n").split("\n")
    if lines.count(BLOCK_FIRST) != 1:
        raise ValueError("startup_default.cfg: sample_slack theme block not found exactly once")
    start = lines.index(BLOCK_FIRST)
    if lines[start + 3] != BLOCK_LAST:
        raise ValueError("startup_default.cfg: theme block is not the expected 4 lines")
    block = build_config.substitute((TEMPLATES / "startup_menu.txt.tmpl").read_text(),
                                    {"PICK": pick_lines(ids, force_theme)})
    return "\n".join(lines[:start] + block.rstrip("\n").split("\n") + lines[start + 4:])


def render_theme_txt(t, variant):
    paper_dark = mix(t["paper"], t["ink"], 0.12)
    values = {"ID": t["id"], "NAME": t["name"], "TITLE": TITLES[variant], "INK": t["ink"],
              "PAPER": t["paper"], "PAPER_DARK": paper_dark, "ACCENT": t["accent"],
              "HL_TEXT": t["hl_text"]}
    text = (TEMPLATES / "agfm_theme.txt.tmpl").read_text()
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", v)
    if "{{" in text:
        raise ValueError("unreplaced placeholder in agfm_theme.txt.tmpl")
    return text


def _solid(path, colour, size):
    Image.new("RGB", size, build_images.hex_rgb(colour)).save(path)


def write_slices(d, t):
    """Highlight bar (hl_bar), scrollbar (accent thumb on a darker-paper frame) and the terminal box
    (paper with an accent border)."""
    for s in SLICES9:
        _solid(d / f"select_bkg_{s}.png", t["hl_bar"], (4, 4))
        _solid(d / f"term_bkg_{s}.png", t["paper"] if s == "c" else t["accent"], (4, 4) if s == "c" else (2, 2))
    for s in ("n", "c", "s"):
        _solid(d / f"sb_frame_{s}.png", mix(t["paper"], t["ink"], 0.12), (16, 4))
        _solid(d / f"sb_thumb_{s}.png", t["accent"], (16, 4))


def copy_sample_images(src, d):
    sample = src / "themes" / "sample_slack"
    (d / "dock").mkdir(exist_ok=True)
    for name in DOCK:
        shutil.copyfile(sample / "dock" / f"{name}.png", d / "dock" / f"{name}.png")
    if (d / "icons").exists():
        shutil.rmtree(d / "icons")
    shutil.copytree(sample / "icons", d / "icons")


def build(force_theme=None, source=None):
    src = Path(source) if source else find_source()
    spec = build_config.load_spec()
    ids = [t["id"] for t in spec["themes"]]
    menu = render_startup_menu((src / "startup_default.cfg").read_bytes().decode("latin-1"), ids,
                               force_theme)
    for t in spec["themes"]:
        d = OUT / "themes" / f"e2b_{t['id']}"
        d.mkdir(parents=True, exist_ok=True)
        for v in VARIANTS:
            build_config.write_crlf(d / v, render_theme_txt(t, v))
        write_slices(d, t)
        copy_sample_images(src, d)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "startup_menu.txt").write_bytes(menu.replace("\n", "\r\n").encode("latin-1"))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--force-theme", metavar="ID", help="always use this theme (testing)")
    args = ap.parse_args(argv)
    build(args.force_theme)
    print(f"wrote startup_menu.txt and themes/e2b_* in {OUT}")


if __name__ == "__main__":
    main()
