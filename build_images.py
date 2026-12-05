#!/usr/bin/env python3
"""Render every theme image from the SVG sources in src/.

    build_images.py            build all themes into build/stick/
    build_images.py --preview  ...and write build/preview/ (PNG previews, simulated menus, contact sheet)

Pipeline per theme: compose one 800x600 SVG (paper + optional title/splash text + art panel +
paper grain), render it with rsvg-convert at 800x600 and 1024x768 (the same SVG scaled x1.28),
then use Pillow for the loading bar and JPEG export only.
"""
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
BUILD = ROOT / "build"
STICK = BUILD / "stick"
PREVIEW = BUILD / "preview"

SIZES = {"800": (800, 600), "1024": (1024, 768)}
SCALE = {"800": 1.0, "1024": 1.28}
SPLASH_STEPS = (0.15, 0.50, 0.85)

SERIF = "TeX Gyre Pagella, P052, URW Palladio L, Liberation Serif, serif"

# Splash layout, 800x600 user space. Text is centred over the cream side (x 0..~540).
SPLASH_CX = 270
# The loading bar outline, in 800 space: x0, y0, x1, y1 (outer edge, exclusive).
BAR = (150, 352, 390, 362)

JPEG_OPTS = dict(quality=92, progressive=False, subsampling=0, optimize=False)


def load_spec():
    return json.loads((ROOT / "themes.json").read_text())


def theme(theme_id):
    for t in load_spec()["themes"]:
        if t["id"] == theme_id:
            return t
    raise KeyError(theme_id)


def hex_rgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# ----------------------------------------------------------------------------- geometry

def bar_outline(res):
    """The bar's outline box in pixels for this resolution (x0, y0, x1, y1, exclusive)."""
    s = SCALE[res]
    x0, y0, x1, y1 = BAR
    return (round(x0 * s), round(y0 * s), round(x1 * s), round(y1 * s))


def bar_box(res):
    """The bar rectangle used for the splash steps: the outline box grown to whole 8x8 JPEG
    blocks, so that the blocks outside it encode identically in every step."""
    x0, y0, x1, y1 = bar_outline(res)
    return (x0 // 8 * 8, y0 // 8 * 8, -(-x1 // 8) * 8, -(-y1 // 8) * 8)


# ----------------------------------------------------------------------------- SVG composition

def _between(text, start, end):
    a = text.index(start) + len(start)
    return text[a:text.index(end, a)]


def _art_parts(theme_id):
    svg = (SRC / f"art_{theme_id}.svg").read_text()
    defs = _between(svg, "<defs>", "</defs>")
    body = svg[svg.index("</defs>") + len("</defs>"):svg.rindex("</svg>")]
    return defs, body


def _title_block(t):
    ink = t["ink"]
    return f"""
<g filter="url(#inkLight)" fill="{ink}">
  <text x="33" y="52" font-family="{SERIF}" font-size="31" letter-spacing="6.4">EASY2BOOT</text>
  <rect x="34" y="63.2" width="386" height="1.7"/>
  <rect x="34" y="67.4" width="386" height="0.7"/>
</g>
"""


def _splash_text(t):
    ink, acc = t["ink"], t["accent"]
    cx = SPLASH_CX
    # letter-spacing adds trailing space after the last glyph; shift right by half of it
    return f"""
<g filter="url(#inkLight)">
  <text x="{cx + 4.5}" y="250" text-anchor="middle" font-family="{SERIF}" font-size="46"
        letter-spacing="9" fill="{ink}">EASY2BOOT</text>
  <rect x="{cx - 150}" y="270.4" width="300" height="1.7" fill="{ink}"/>
  <rect x="{cx - 150}" y="274.6" width="300" height="0.7" fill="{ink}"/>
  <path d="M{cx} 267 l4.6 4.6 -4.6 4.6 -4.6 -4.6Z" fill="{acc}"/>
  <text x="{cx + 2.75}" y="301" text-anchor="middle" font-family="{SERIF}" font-size="13.5"
        letter-spacing="5.5" fill="{acc}">MULTIBOOT</text>
  <text x="{cx + 1.5}" y="388" text-anchor="middle" font-family="{SERIF}" font-size="10.5"
        letter-spacing="3" fill="{t['help_text']}">LOADING MENU</text>
</g>"""


def compose(theme_id, kind="menu", title=True):
    """Return the full 800x600 SVG text. kind: 'menu' or 'splash'."""
    t = theme(theme_id)
    common = (SRC / "common.svg").read_text()
    common_defs = _between(common, "<defs>", "</defs>")
    art_defs, art_body = _art_parts(theme_id)
    if kind == "splash":
        text = _splash_text(t)
    else:
        text = _title_block(t) if title else ""
    return f"""<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink"
 width="800" height="600" viewBox="0 0 800 600">
<defs>{common_defs}{art_defs}</defs>
<rect width="800" height="600" fill="{t['paper']}"/>
{text}
{art_body}
<rect width="800" height="600" filter="url(#paperGrain)" style="mix-blend-mode:multiply"/>
<rect width="800" height="600" filter="url(#paperFibre)" style="mix-blend-mode:multiply"/>
</svg>
"""


def render(svg_text, res):
    """Rasterise SVG text at the given resolution key; returns an RGB Pillow image."""
    w, h = SIZES[res]
    with tempfile.TemporaryDirectory(dir=BUILD) as td:
        src = Path(td) / "in.svg"
        out = Path(td) / "out.png"
        src.write_text(svg_text)
        subprocess.run(["rsvg-convert", "-w", str(w), "-h", str(h), "-f", "png", "-o", str(out), str(src)],
                       check=True)
        im = Image.open(out)
        im.load()
    return im.convert("RGB")


def draw_bar(base, res, frac, t):
    im = base.copy()
    d = ImageDraw.Draw(im)
    x0, y0, x1, y1 = bar_outline(res)
    lw = 1
    d.rectangle((x0, y0, x1 - 1, y1 - 1), outline=hex_rgb(t["ink"]), width=lw)
    ix0, iy0, ix1, iy1 = x0 + lw + 2, y0 + lw + 2, x1 - lw - 2, y1 - lw - 2
    fx1 = ix0 + round((ix1 - ix0) * frac)
    if fx1 > ix0:
        d.rectangle((ix0, iy0, fx1 - 1, iy1 - 1), fill=hex_rgb(t["accent"]))
    return im


def save_jpeg(im, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    im.convert("RGB").save(path, "JPEG", **JPEG_OPTS)


def theme_dir(theme_id):
    return STICK / "E2B" / "_ISO" / "e2b_themes" / theme_id


def grubfm_dir(theme_id):
    return STICK / "E2B_PTN2" / "boot" / "grubfm" / "themes" / f"e2b_{theme_id}"


def build(theme_id):
    """Write all stick images for one theme."""
    t = theme(theme_id)
    BUILD.mkdir(exist_ok=True)
    out = theme_dir(theme_id)
    out.mkdir(parents=True, exist_ok=True)
    menu_svg = compose(theme_id, "menu", title=True)
    splash_svg = compose(theme_id, "splash")
    for res in SIZES:
        save_jpeg(render(menu_svg, res), out / f"menu_{res}.jpg")
        base = render(splash_svg, res)
        for step, frac in enumerate(SPLASH_STEPS):
            save_jpeg(draw_bar(base, res, frac, t), out / f"splash_{res}_{step}.jpg")
    g = grubfm_dir(theme_id)
    g.mkdir(parents=True, exist_ok=True)
    render(compose(theme_id, "menu", title=False), "1024").save(g / "background.png")


# ----------------------------------------------------------------------------- preview

# A sample E2B main menu (illustrative entries), long enough to fill the box; entry 16 tests the width.
SIM_ENTRIES = ["Set default menu entry and timeout", "Antivirus Menu", "Backup Menu", "Linux Menu",
               "Utilities Menu", "Memory Test Menu", "DOS Menu", "Windows Boot Menu", "Windows Install Menu",
               "WinPE Menu", "Example Linux Live (64-bit)", "Example Rescue Environment",
               "a1ive grub2 File Manager (agFM)", "Clover UEFI64", "Clover UEFI32", "Ventoy",
               "Disable UEFI64 Secure Boot (bugfix for blank screen)",
               "Disable UEFI-booting from Partition 2"] + [f"{name:<23}{key}" for name, key in (
                   ("DOS Menu", "[Ctrl+O]"), ("UTILITIES Menu", "[Ctrl+U]"), ("Help", "[F1]"),
                   ("Boot to first HDD", "[F7]"), ("Rebuild Main Menu", "[F8]"), ("Reboot", "[F9]"))]
SIM_SELECTED = 1
SIM_HEADING = "MAIN MENU  v2.21  [2048MB 64-bit]"
SIM_HELP = "Antivirus and malware rescue discs"
SIM_CLOCK = "2026-10-30  23:28:05"


def _grid_font():
    """The 8x16 cell font grub4dos uses is approximated by GNU Unifont at 16px."""
    try:
        f = subprocess.run(["fc-match", "-f", "%{file}", "Unifont"], capture_output=True, text=True,
                           check=True).stdout.strip()
        return ImageFont.truetype(f, 16)
    except Exception:
        return ImageFont.load_default()


def simulate_menu(img, res, t, layout):
    """Overlay the E2B main menu as grub4dos draws it with this layout (preview only, never in stick
    images). Positions match the QEMU shots: box border in accent at col rstart-2 / rstart+menuw,
    heading on its top border (row topstart-1), entries from row topstart, help text from
    tophelp+1 wrapped at menuw+2 columns, footer (HELPTEXT) and clock from build_config."""
    import build_config
    im = img.copy()
    d = ImageDraw.Draw(im)
    font = _grid_font()
    lay = layout[res]
    rs, mw, top, n, th = (lay[k] for k in ("rstart", "menuw", "topstart", "noitems", "tophelp"))

    def put(col, row, text, fill, bg=None):
        if bg is not None:
            d.rectangle((8 * col, 16 * row, 8 * (col + len(text)) - 1, 16 * row + 15), fill=bg)
        for i, ch in enumerate(text):
            d.text((8 * (col + i), 16 * row), ch, font=font, fill=fill)

    ink, acc, paper, hl_bar, hl_text, help_c = (
        hex_rgb(t[k]) for k in ("ink", "accent", "paper", "hl_bar", "hl_text", "help_text"))
    xl, xr = 8 * (rs - 2) + 4, 8 * (rs + mw) + 3
    yt, yb = 16 * (top - 1) + 7, 16 * (top + n) + 7
    d.rectangle((xl, yt, xr, yb), outline=acc)
    put(rs - 1, top - 1, SIM_HEADING, ink, bg=paper)
    for i, e in enumerate(SIM_ENTRIES[:n]):
        row, text = top + i, f"{i:>2} {e}"
        if i == SIM_SELECTED:
            d.rectangle((8 * rs, 16 * row, 8 * (rs + mw) - 1, 16 * row + 15), fill=hl_bar)
            put(rs, row, text[:mw], hl_text)
        else:
            put(rs, row, text[:mw], ink)
    wrap = mw + 2
    for i in range(0, len(SIM_HELP), wrap):
        put(rs - 1, th + 1 + i // wrap, SIM_HELP[i:i + wrap], help_c)
    fy, fx = int(build_config.FOOTER[res][:2]), int(build_config.FOOTER[res][2:])
    tmpl = (ROOT / "templates" / "MyE2B.cfg.tmpl").read_text()
    footer = next(ln for ln in tmpl.splitlines() if ln.startswith("set HELPTEXT="))
    put(fx, fy, footer[len("set HELPTEXT="):].replace("%^LANG%", "ENG"), help_c)
    put(build_config.CLOCK_COL[res], 0, SIM_CLOCK, paper)
    return im


def preview(theme_ids):
    PREVIEW.mkdir(parents=True, exist_ok=True)
    spec = load_spec()
    tiles = []
    for tid in theme_ids:
        t = theme(tid)
        d = theme_dir(tid)
        menu = Image.open(d / "menu_800.jpg").convert("RGB")
        splash = Image.open(d / "splash_800_1.jpg").convert("RGB")
        menu.save(PREVIEW / f"{tid}_menu.png")
        splash.save(PREVIEW / f"{tid}_splash.png")
        sim = simulate_menu(menu, "800", t, spec["layout"])
        sim.save(PREVIEW / f"{tid}_menu_sim.png")
        sim1024 = simulate_menu(Image.open(d / "menu_1024.jpg").convert("RGB"), "1024", t, spec["layout"])
        sim1024.save(PREVIEW / f"{tid}_menu_sim_1024.png")
        tiles.append((splash, menu, sim))
    tw, th = 600, 450
    sheet = Image.new("RGB", (3 * tw + 4 * 10, len(tiles) * th + (len(tiles) + 1) * 10), (60, 60, 60))
    for r, row in enumerate(tiles):
        for c, im in enumerate(row):
            sheet.paste(im.resize((tw, th), Image.LANCZOS), (10 + c * (tw + 10), 10 + r * (th + 10)))
    sheet.save(PREVIEW / "all.png")


def main(argv):
    if not shutil.which("rsvg-convert"):
        sys.exit("rsvg-convert not found (install librsvg2-bin)")
    ids = [t["id"] for t in load_spec()["themes"]]
    for tid in ids:
        build(tid)
        print("built", tid)
    if "--preview" in argv:
        preview(ids)
        print("preview in", PREVIEW)


if __name__ == "__main__":
    main(sys.argv[1:])
